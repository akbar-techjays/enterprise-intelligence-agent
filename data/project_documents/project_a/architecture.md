---
title: Customer Notification Platform — Architecture
doc_id: PRJA-ARCH-001
project_id: project-a
version: 1.4
effective_date: 2025-09-02
owner: Marcus Oyelaran (Tech Lead, Customer Platform)
classification: internal
status: current
supersedes: PRJA-ARCH-000
---

# Customer Notification Platform — Architecture

> Fictional project. Synthetic data.

## 1. Stack
- Python 3.11, FastAPI, Pydantic v2
- Redis 7 (job queue + delayed retry sorted set)
- PostgreSQL 15 (delivery tracking table `notification_events`)
- Providers: MailPost (email, HTTP API + delivery webhooks), TextRelay (SMS)

## 2. Components

```
caller --HMAC API key--> api.py (FastAPI)
                            |
                            v
                     Redis queue "notifications:pending"
                            |
                     worker (email.py / sms.py)
                       |            \
                 success           failure -> retry.py -> Redis ZSET "notifications:retry"
                       |
                 tracking.py -> PostgreSQL notification_events
MailPost webhook --> api.py /v1/webhooks/mailpost -> tracking.py
```

| Module | Responsibility |
|--------|----------------|
| `src/notifications/api.py` | REST API: send, status lookup, MailPost webhook |
| `src/notifications/auth.py` | HMAC API-key verification for internal callers |
| `src/notifications/email.py` | MailPost client |
| `src/notifications/sms.py` | TextRelay client |
| `src/notifications/retry.py` | Exponential backoff + retry scheduling |
| `src/notifications/templates.py` | Versioned template store and rendering |
| `src/notifications/tracking.py` | Status transitions and persistence |

## 3. Retry Policy
- Exponential backoff: `delay = base * 2^attempt`, base = 2 s, capped at 300 s,
  with ±20% jitter.
- **Maximum retries: 5.** After the 5th failed retry, the message moves to
  `failed` and is written to the dead-letter list `notifications:dead`.
- Only transient errors (HTTP 429, 5xx, timeouts) are retried; 4xx errors fail
  immediately.

## 4. Authentication
Internal callers present `X-API-Key-Id` and `X-Signature` (HMAC-SHA256 of the
request body). There is **no end-user OAuth/JWT** support; the service is not
exposed outside the internal network.

## 5. Tenancy
Single-tenant. One MailPost sender domain (`notify.northwind-labs.example`)
and one TextRelay sender ID.

## 6. Consumers (dependencies on this service)
- `customer-portal` web app (password reset, account alerts)
- `billing-alerts` nightly job (payment reminders)

## 7. Decisions
- ADR-001: Use Redis for the retry queue (see `adr-001-redis-retry-queue.md`).
- ADR-002: Use MailPost as the email provider (see `adr-002-email-provider.md`).
