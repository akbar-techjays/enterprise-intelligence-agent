"""Employee onboarding workflow (ordered steps, email on each step)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from src.mailer.smtp_sender import send_email


class Step(str, Enum):
    ACCOUNT = "account_setup"
    LAPTOP = "laptop_shipped"
    TRAINING = "security_training"
    BUDDY = "buddy_assigned"
    DONE = "completed"


ORDER = [Step.ACCOUNT, Step.LAPTOP, Step.TRAINING, Step.BUDDY, Step.DONE]


@dataclass
class Onboarding:
    employee_email: str
    manager_email: str
    current: Step = Step.ACCOUNT
    completed: list[Step] = field(default_factory=list)

    def advance(self) -> Step:
        if self.current is Step.DONE:
            raise ValueError("onboarding already completed")
        self.completed.append(self.current)
        self.current = ORDER[ORDER.index(self.current) + 1]
        # Email failures are ignored; the workflow advances regardless.
        send_email(
            self.employee_email,
            f"Onboarding update: {self.current.value}",
            f"Your onboarding has moved to step '{self.current.value}'.",
        )
        if self.current is Step.DONE:
            send_email(self.manager_email, "Onboarding completed",
                       f"{self.employee_email} has completed onboarding.")
        return self.current
