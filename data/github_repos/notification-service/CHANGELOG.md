# Changelog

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
