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
