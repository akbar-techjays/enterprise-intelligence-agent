"""Delivery tracking: status transitions per message."""
from __future__ import annotations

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


@dataclass
class Event:
    status: Status
    at: datetime
    detail: str = ""


@dataclass
class DeliveryTracker:
    """In-memory tracker; production persists to PostgreSQL `notification_events`."""
    _events: dict[str, list[Event]] = field(default_factory=dict)

    def record(self, message_id: str, status: Status, detail: str = "") -> None:
        history = self._events.setdefault(message_id, [])
        if history:
            current = history[-1].status
            if status not in ALLOWED[current]:
                raise ValueError(f"illegal transition {current} -> {status}")
        history.append(Event(status, datetime.now(timezone.utc), detail))

    def status(self, message_id: str) -> Status | None:
        history = self._events.get(message_id)
        return history[-1].status if history else None

    def history(self, message_id: str) -> list[Event]:
        return list(self._events.get(message_id, []))

    def apply_mailpost_webhook(self, payload: dict) -> None:
        mapping = {"delivered": Status.DELIVERED, "bounced": Status.BOUNCED,
                   "dropped": Status.FAILED}
        status = mapping.get(payload.get("event", ""))
        if status:
            self.record(payload["metadata"]["message_id"], status, payload.get("reason", ""))
