"""MailPost email client (MailPost is a fictional provider)."""
from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

MAILPOST_BASE_URL = "https://api.mailpost.example/v3"
DEFAULT_SENDER = "no-reply@notify.northwind-labs.example"


class TransientSendError(Exception):
    """Retryable failure (429, 5xx, timeout)."""


class PermanentSendError(Exception):
    """Non-retryable failure (4xx other than 429)."""


@dataclass
class EmailMessage:
    message_id: str
    to: str
    subject: str
    html_body: str
    sender: str = DEFAULT_SENDER


class MailPostClient:
    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None):
        self.api_key = api_key or os.environ.get("MAILPOST_API_KEY", "")
        self._client = client or httpx.Client(base_url=MAILPOST_BASE_URL, timeout=10.0)

    def send(self, msg: EmailMessage) -> str:
        """Send one email. Returns the provider message id."""
        try:
            resp = self._client.post(
                "/messages",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    # message_id doubles as idempotency key (at-least-once queue)
                    "Idempotency-Key": msg.message_id,
                },
                json={
                    "from": msg.sender,
                    "to": [msg.to],
                    "subject": msg.subject,
                    "html": msg.html_body,
                    "metadata": {"message_id": msg.message_id},
                },
            )
        except httpx.TimeoutException as exc:
            raise TransientSendError("mailpost timeout") from exc

        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientSendError(f"mailpost {resp.status_code}")
        if resp.status_code >= 400:
            raise PermanentSendError(f"mailpost {resp.status_code}: {resp.text}")
        return resp.json()["id"]
