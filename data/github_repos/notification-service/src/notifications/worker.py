"""Queue worker: takes jobs off ``notifications:pending`` and sends them.

Each job is sent through the channel's provider. Success records ``sent``;
a transient failure schedules a retry (``retry.py``); a permanent failure, or
a job that has used up its retries, records ``failed``.
"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from typing import Protocol

import redis

from notifications.email import EmailMessage, MailPostClient, PermanentSendError, TransientSendError
from notifications.retry import PENDING_KEY, promote_due_retries, schedule_retry
from notifications.sms import SmsMessage, TextRelayClient
from notifications.tracking import DeliveryTracker, Status

log = logging.getLogger(__name__)


class Sender(Protocol):
    def send(self, msg) -> str: ...


class ConsoleSender:
    """Local-development sender: logs the message instead of calling a provider."""

    def __init__(self, channel: str):
        self.channel = channel

    def send(self, msg) -> str:
        log.warning("[console %s] to=%s %s", self.channel, msg.to,
                    getattr(msg, "subject", "") or getattr(msg, "body", ""))
        return f"console-{uuid.uuid4()}"


def build_message(job: dict):
    if job["channel"] == "email":
        return EmailMessage(message_id=job["message_id"], to=job["to"],
                            subject=job.get("subject") or "", html_body=job["body"])
    return SmsMessage(message_id=job["message_id"], to=job["to"], body=job["body"])


def default_senders(provider: str) -> dict[str, Sender]:
    if provider == "console":
        return {"email": ConsoleSender("email"), "sms": ConsoleSender("sms")}
    return {"email": MailPostClient(), "sms": TextRelayClient()}


def process_one(r: redis.Redis, tracker: DeliveryTracker, senders: dict[str, Sender],
                now: float | None = None) -> bool:
    """Send the next pending job. Returns False when the queue is empty."""
    raw = r.lpop(PENDING_KEY)
    if raw is None:
        return False
    job = json.loads(raw)
    mid = job["message_id"]
    try:
        provider_id = senders[job["channel"]].send(build_message(job))
    except TransientSendError as exc:
        if not schedule_retry(r, job, now=now):
            tracker.record(mid, Status.FAILED, f"retries exhausted: {exc}")
        return True
    except PermanentSendError as exc:
        tracker.record(mid, Status.FAILED, str(exc))
        return True
    tracker.record(mid, Status.SENT, provider_id)
    return True


def drain(r: redis.Redis, tracker: DeliveryTracker, senders: dict[str, Sender],
          now: float | None = None) -> int:
    """Promote due retries, then send everything pending. Returns jobs handled."""
    promote_due_retries(r, now=now)
    handled = 0
    while process_one(r, tracker, senders, now=now):
        handled += 1
    return handled


def run_forever(r: redis.Redis, tracker: DeliveryTracker, senders: dict[str, Sender],
                stop: threading.Event, poll_seconds: float = 0.5) -> None:
    while not stop.is_set():
        try:
            drain(r, tracker, senders)
        except Exception:  # keep the worker alive; one bad job must not stop delivery
            log.exception("worker iteration failed")
        stop.wait(poll_seconds)
