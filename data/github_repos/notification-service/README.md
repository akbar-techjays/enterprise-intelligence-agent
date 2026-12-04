# notification-service

Customer Notification Platform (Project A) — Northwind Labs (fictional).
Synthetic demo repository.

Sends transactional **email** (MailPost) and **SMS** (TextRelay) for the
Northwind customer portal, with Redis-backed retries, versioned templates, and
delivery tracking.

## Features
- HMAC API-key authentication for internal callers (`auth.py`)
- Email via MailPost (`email.py`), delivery/bounce webhooks
- SMS via TextRelay (`sms.py`) — status `sent`/`failed` only (no delivery receipts)
- Exponential-backoff retry, max 5 retries, dead-letter list (`retry.py`)
- Versioned templates (`templates.py`)
- Delivery tracking (`tracking.py`)

## Not supported
- Push notifications (the experimental push module was removed in v2.0.0 —
  see CHANGELOG.md)
- Multi-tenancy
- OAuth2 / JWT authentication

## Run locally
```bash
cp .env.example .env   # fill in local values
pip install -e ".[dev]"
uvicorn notifications.api:app --reload
pytest
```

The API process also runs the queue worker (`worker.py`), which sends queued
jobs and records `sent` / `failed`. Set `NOTIFY_RUN_WORKER=0` to turn it off.

### Run locally (no Redis, no providers)
```bash
REDIS_URL=memory:// NOTIFY_PROVIDER=console NOTIFY_SEED_TEMPLATES=1 \
API_KEYS_JSON='{"portal":"dev-secret"}' \
uvicorn notifications.api:app --port 8100
python scripts/send_demo.py   # queued -> sent -> delivered
```
API docs: http://127.0.0.1:8100/docs
