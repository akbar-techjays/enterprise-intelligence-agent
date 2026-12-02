"""Convenience helper for manager notifications."""
from src.mailer.smtp_sender import send_email


def notify_manager(manager_email: str, text: str) -> bool:
    return send_email(manager_email, "HR portal update", text)
