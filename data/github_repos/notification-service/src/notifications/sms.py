"""TextRelay SMS client (TextRelay is a fictional provider).

Note: delivery receipts (DLRs) are NOT consumed. Tracking only records
``sent`` or ``failed`` for SMS.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

import httpx

from notifications.email import PermanentSendError, TransientSendError

TEXTRELAY_BASE_URL = "https://api.textrelay.example/v1"
E164 = re.compile(r"^\+[1-9]\d{6,14}$")
MAX_SMS_LENGTH = 459  # 3 concatenated GSM-7 segments


@dataclass
class SmsMessage:
    message_id: str
    to: str
    body: str


class TextRelayClient:
    def __init__(self, api_key: str | None = None, sender_id: str | None = None,
                 client: httpx.Client | None = None):
        self.api_key = api_key or os.environ.get("TEXTRELAY_API_KEY", "")
        self.sender_id = sender_id or os.environ.get("TEXTRELAY_SENDER_ID", "NORTHWIND")
        self._client = client or httpx.Client(base_url=TEXTRELAY_BASE_URL, timeout=5.0)

    def send(self, msg: SmsMessage) -> str:
        if not E164.match(msg.to):
            raise PermanentSendError(f"invalid E.164 number: {msg.to}")
        if len(msg.body) > MAX_SMS_LENGTH:
            raise PermanentSendError("sms body too long")
        try:
            resp = self._client.post(
                "/sms",
                headers={"X-Api-Key": self.api_key},
                json={"from": self.sender_id, "to": msg.to, "text": msg.body,
                      "client_ref": msg.message_id},
            )
        except httpx.TimeoutException as exc:
            raise TransientSendError("textrelay timeout") from exc
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientSendError(f"textrelay {resp.status_code}")
        if resp.status_code >= 400:
            raise PermanentSendError(f"textrelay {resp.status_code}")
        return resp.json()["sms_id"]
