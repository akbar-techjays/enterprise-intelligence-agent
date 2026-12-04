"""Delivery tracking: status transitions per message."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class Status(str, Enum):
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"   # email only (MailPost webhook); SMS never reaches this
    FAILED = "failed"
    BOUNCED = "bounced"


ALLOWED = {
    Status.QUEUED: {Status.SENT, Status.FAILED},
    Status.SENT: {Status.DELIVERED, Status.BOUNCED, Status.FAILED},
    Status.DELIVERED: set(),
    Status.FAILED: set(),
    Status.BOUNCED: set(),
}


class IllegalTransition(ValueError):
    """The requested status change is not allowed from the current status."""


class UnknownMessage(LookupError):
    """No message with this id has been recorded."""


@dataclass
class Event:
    status: Status
    at: datetime
    detail: str = ""


@dataclass
class DeliveryTracker:
    """In-memory tracker; production persists to PostgreSQL `notification_events`."""
    _events: dict[str, list[Event]] = field(default_factory=dict)
    # The API and the queue worker update the tracker from different threads.
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, message_id: str, status: Status, detail: str = "") -> None:
        with self._lock:
            history = self._events.setdefault(message_id, [])
            if history:
                current = history[-1].status
                if status not in ALLOWED[current]:
                    raise IllegalTransition(f"illegal transition {current.value} -> {status.value}")
            history.append(Event(status, datetime.now(timezone.utc), detail))

    def status(self, message_id: str) -> Status | None:
        history = self._events.get(message_id)
        return history[-1].status if history else None

    def history(self, message_id: str) -> list[Event]:
        return list(self._events.get(message_id, []))

    def apply_mailpost_webhook(self, payload: dict) -> Status | None:
        """Apply a MailPost delivery event. Returns the new status, or None if ignored.

        Raises UnknownMessage for an id this service never queued (instead of
        silently creating a record), IllegalTransition for an event that does
        not fit the message's current status, and ValueError for a payload
        without ``metadata.message_id``.
        """
        mapping = {"delivered": Status.DELIVERED, "bounced": Status.BOUNCED,
                   "dropped": Status.FAILED}
        status = mapping.get(payload.get("event", ""))
        if status is None:
            return None
        message_id = (payload.get("metadata") or {}).get("message_id")
        if not message_id:
            raise ValueError("webhook payload has no metadata.message_id")
        if message_id not in self._events:
            raise UnknownMessage(message_id)
        if self.status(message_id) is status:
            return status  # provider re-sent the same event; nothing to do
        self.record(message_id, status, payload.get("reason", ""))
        return status
