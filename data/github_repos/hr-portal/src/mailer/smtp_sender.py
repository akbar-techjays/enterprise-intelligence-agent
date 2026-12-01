"""Synchronous SMTP sender via the corporate relay (see project_c ADR-001).

One attempt per email. No queue, no retry, no delivery tracking.
"""
from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

log = logging.getLogger(__name__)

SMTP_HOST = os.environ.get("SMTP_HOST", "smtp-relay.corp.northwind-labs.example")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "25"))
FROM_ADDRESS = "hr-portal@northwind-labs.example"


def send_email(to: str, subject: str, body: str) -> bool:
    """Send a plain-text email. Returns False on failure (error is only logged)."""
    msg = EmailMessage()
    msg["From"] = FROM_ADDRESS
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as smtp:
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        # TODO(HRP-118): add retry. For now the email is dropped.
        log.error("failed to send email to %s: %s", to, exc)
        return False
