"""HMAC API-key authentication for internal callers.

Callers send ``X-API-Key-Id`` and ``X-Signature`` = hex(HMAC-SHA256(secret, body)).
There is no OAuth2/JWT support in this service.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os

from fastapi import Header, HTTPException, Request


def _load_keys() -> dict[str, str]:
    raw = os.environ.get("API_KEYS_JSON", "{}")
    return json.loads(raw)


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(key_id: str, signature: str, body: bytes, keys: dict[str, str] | None = None) -> bool:
    keys = keys if keys is not None else _load_keys()
    secret = keys.get(key_id)
    if secret is None:
        return False
    return hmac.compare_digest(sign(secret, body), signature)


async def require_api_key(
    request: Request,
    x_api_key_id: str = Header(...),
    x_signature: str = Header(...),
) -> str:
    body = await request.body()
    if not verify_signature(x_api_key_id, x_signature, body):
        raise HTTPException(status_code=401, detail="invalid API key signature")
    return x_api_key_id
