# Changelog

## 2.1.1 — unreleased
- Fix: the MailPost webhook returned 500 for an event that did not fit the
  message's status (e.g. `delivered` while still `queued`). It now returns 409;
  an unknown message id returns 404 instead of creating a record; a payload
  without `metadata.message_id` returns 400; a repeated event is a no-op.
- Add the queue worker (`worker.py`) that sends pending jobs and records
  `sent` / `failed`, run inside the API process.
- Unknown template returns 404 instead of 500. `REDIS_URL` and provider are
  now configurable; `memory://` and `console` for local development.

## 2.1.0 — 2025-09-02
- Raise `MAX_RETRIES` from 3 to 5 and add ±20% jitter (`retry.py`).
- Add dead-letter list `notifications:dead`.

## 2.0.0 — 2025-06-12
- **Removed** experimental push notification module `src/notifications/push.py`
  and its PushBeam client. Push was never enabled in production.
- MailPost webhook signature verification.

## 1.3.0 — 2025-04-10
- Versioned templates.
- SMS via TextRelay.

## 1.0.0 — 2025-03-01
- Initial release: email via MailPost, Redis retry queue (max 3 retries).
