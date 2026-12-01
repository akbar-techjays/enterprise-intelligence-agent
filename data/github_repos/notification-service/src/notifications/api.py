"""FastAPI application for the Customer Notification Platform."""
from __future__ import annotations

import json
import uuid
from typing import Literal

import redis
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from notifications.auth import require_api_key
from notifications.retry import PENDING_KEY
from notifications.templates import TemplateStore
from notifications.tracking import DeliveryTracker, Status

app = FastAPI(title="notification-service", version="2.1.0")
store = TemplateStore()
tracker = DeliveryTracker()
queue = redis.Redis.from_url("redis://localhost:6379/0")


class SendRequest(BaseModel):
    channel: Literal["email", "sms"]
    to: str
    template: str
    variables: dict = {}


class SendResponse(BaseModel):
    message_id: str
    status: Status


@app.post("/v1/notifications", response_model=SendResponse, status_code=202)
def send_notification(req: SendRequest, caller: str = Depends(require_api_key)) -> SendResponse:
    message_id = str(uuid.uuid4())
    subject, body = store.render(req.template, req.variables)
    job = {"message_id": message_id, "channel": req.channel, "to": req.to,
           "subject": subject, "body": body, "attempt": 0, "caller": caller}
    queue.rpush(PENDING_KEY, json.dumps(job))
    tracker.record(message_id, Status.QUEUED)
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
    tracker.apply_mailpost_webhook(payload)
