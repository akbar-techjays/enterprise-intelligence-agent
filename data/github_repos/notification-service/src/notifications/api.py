"""FastAPI application for the Customer Notification Platform.

Configuration (environment):
  REDIS_URL           Redis for the queue. ``memory://`` uses an in-process fake
                      (local development only). Default redis://localhost:6379/0.
  NOTIFY_PROVIDER     ``mailpost`` (default: MailPost email + TextRelay SMS) or
                      ``console`` (log messages instead of sending them).
  NOTIFY_RUN_WORKER   ``1`` (default) runs the queue worker inside this process.
  NOTIFY_SEED_TEMPLATES  ``1`` publishes the launch templates at startup.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Literal

import redis
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from notifications.auth import require_api_key
from notifications.retry import PENDING_KEY
from notifications.templates import TemplateStore
from notifications.tracking import DeliveryTracker, IllegalTransition, Status, UnknownMessage
from notifications.worker import default_senders, run_forever

log = logging.getLogger(__name__)

LAUNCH_TEMPLATES = [
    ("order_shipped", "email", "Your order {{ order_id }} has shipped.", "Order shipped"),
    ("password_reset", "sms", "Your reset code is {{ code }}.", None),
]


def make_redis(url: str) -> redis.Redis:
    if url == "memory://":
        import fakeredis  # dev dependency
        return fakeredis.FakeRedis()
    return redis.Redis.from_url(url)


store = TemplateStore()
tracker = DeliveryTracker()
queue = make_redis(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.environ.get("NOTIFY_SEED_TEMPLATES") == "1":
        for name, channel, body, subject in LAUNCH_TEMPLATES:
            store.publish(name, channel, body, subject)
    stop = threading.Event()
    worker = None
    if os.environ.get("NOTIFY_RUN_WORKER", "1") == "1":
        senders = default_senders(os.environ.get("NOTIFY_PROVIDER", "mailpost"))
        worker = threading.Thread(target=run_forever, args=(queue, tracker, senders, stop),
                                  name="notification-worker", daemon=True)
        worker.start()
    yield
    stop.set()
    if worker:
        worker.join(timeout=5)


app = FastAPI(title="notification-service", version="2.1.1", lifespan=lifespan)


class SendRequest(BaseModel):
    channel: Literal["email", "sms"]
    to: str
    template: str
    variables: dict = {}


class SendResponse(BaseModel):
    message_id: str
    status: Status


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/v1/notifications", response_model=SendResponse, status_code=202)
def send_notification(req: SendRequest, caller: str = Depends(require_api_key)) -> SendResponse:
    try:
        subject, body = store.render(req.template, req.variables)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"unknown template: {req.template}")
    message_id = str(uuid.uuid4())
    job = {"message_id": message_id, "channel": req.channel, "to": req.to,
           "subject": subject, "body": body, "attempt": 0, "caller": caller}
    # Record before enqueueing so the worker never sees a job with no history.
    tracker.record(message_id, Status.QUEUED)
    queue.rpush(PENDING_KEY, json.dumps(job))
    return SendResponse(message_id=message_id, status=Status.QUEUED)


@app.get("/v1/notifications/{message_id}", response_model=SendResponse)
def get_status(message_id: str, caller: str = Depends(require_api_key)) -> SendResponse:
    status = tracker.status(message_id)
    if status is None:
        raise HTTPException(status_code=404, detail="unknown message id")
    return SendResponse(message_id=message_id, status=status)


@app.post("/v1/webhooks/mailpost", status_code=204)
def mailpost_webhook(payload: dict) -> None:
    # Signature verification with MAILPOST_WEBHOOK_SECRET omitted in demo code.
    try:
        tracker.apply_mailpost_webhook(payload)
    except ValueError as exc:
        if isinstance(exc, IllegalTransition):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))
    except UnknownMessage:
        raise HTTPException(status_code=404, detail="unknown message id")
