"""Local demo: send one signed notification, then follow its status to `delivered`.

Usage (server started as in the README's "Run locally (no Redis, no providers)"):
    python scripts/send_demo.py [base_url]
"""
import json
import sys
import time

import httpx

from notifications.auth import sign

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8100"
KEY_ID, SECRET = "portal", "dev-secret"


def headers(body: bytes) -> dict:
    return {"X-API-Key-Id": KEY_ID, "X-Signature": sign(SECRET, body),
            "content-type": "application/json"}


def status(mid: str) -> str:
    return httpx.get(f"{BASE}/v1/notifications/{mid}", headers=headers(b"")).json()["status"]


body = json.dumps({"channel": "email", "to": "customer@example.test",
                   "template": "order_shipped", "variables": {"order_id": "42"}}).encode()
r = httpx.post(f"{BASE}/v1/notifications", content=body, headers=headers(body))
r.raise_for_status()
mid = r.json()["message_id"]
print("queued    ", mid)

for _ in range(20):
    if status(mid) == "sent":
        break
    time.sleep(0.25)
print("worker   ->", status(mid))

w = httpx.post(f"{BASE}/v1/webhooks/mailpost",
               json={"event": "delivered", "metadata": {"message_id": mid}})
print("webhook  ->", w.status_code, "| status:", status(mid))
