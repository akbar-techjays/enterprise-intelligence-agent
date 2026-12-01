"""Manager -> HR approval workflow for equipment and access requests."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from src.mailer.smtp_sender import send_email


class Decision(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass
class ApprovalRequest:
    request_id: str
    requester: str
    kind: str                       # "equipment" | "access" | "leave"
    approvers: list[str]            # ordered: manager first, then HR
    decisions: dict[str, Decision] = field(default_factory=dict)

    @property
    def status(self) -> Decision:
        if any(d is Decision.REJECTED for d in self.decisions.values()):
            return Decision.REJECTED
        if all(self.decisions.get(a) is Decision.APPROVED for a in self.approvers):
            return Decision.APPROVED
        return Decision.PENDING

    def next_approver(self) -> str | None:
        for a in self.approvers:
            if a not in self.decisions:
                return a
        return None

    def decide(self, approver: str, approve: bool) -> Decision:
        if approver != self.next_approver():
            raise PermissionError(f"{approver} is not the current approver")
        self.decisions[approver] = Decision.APPROVED if approve else Decision.REJECTED
        nxt = self.next_approver()
        if self.status is Decision.PENDING and nxt:
            send_email(nxt, f"Approval needed: {self.kind}", f"Request {self.request_id} awaits you.")
        else:
            send_email(self.requester, f"Request {self.status.value}",
                       f"Your {self.kind} request {self.request_id} was {self.status.value}.")
        return self.status
