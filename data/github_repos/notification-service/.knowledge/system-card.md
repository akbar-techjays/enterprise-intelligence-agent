# Customer Notification Platform: system card

Repository `notification-service` · project `project-a` · owner Notification Platform Lead
Commit `7aa3bfb5e251` · generated 2026-12-04 by hand-written reference example (Phase A); the capture-system skill produces this in Phase B · status **draft**

> Every line says where it comes from: **code**, **doc**, **developer**, or **not recorded**. This card has 41 code-backed, 20 doc-backed, 0 developer and 12 not-recorded statements.

## What it does
One internal HTTP API that sends transactional email (MailPost) and SMS (TextRelay) for other services, retries failed sends with exponential backoff through Redis, and tracks each message's delivery status. <sub>[code: `src/notifications/api.py:89-101`, `src/notifications/worker.py:1-5`, `src/notifications/retry.py:1-6`]</sub>

**Used by**
- customer-portal web app: password reset and account alerts <sub>[doc: `project_documents/project_a/architecture.md:67`]</sub>
- billing-alerts nightly job: payment reminders <sub>[doc: `project_documents/project_a/architecture.md:68`]</sub>

## Diagrams

### Architecture

```mermaid
flowchart LR
  caller["Internal callers<br/>customer-portal, billing-alerts"] -- "HMAC-signed request" --> api["api.py (FastAPI)"]
  api -- render --> tpl["templates.py<br/>in-memory, versioned"]
  api -- "record queued" --> trk["tracking.py<br/>in-memory status history"]
  api -- RPUSH --> pending[("Redis list<br/>notifications:pending")]
  pending -- LPOP --> worker["worker.py<br/>thread inside the API process"]
  worker -- email --> mailpost["MailPost API"]
  worker -- sms --> textrelay["TextRelay API"]
  worker -- "transient failure" --> retry[("Redis sorted set<br/>notifications:retry")]
  retry -- "due" --> pending
  worker -- "retries used up" --> dead[("Redis list<br/>notifications:dead")]
  worker -- "sent / failed" --> trk
  mailpost -- "webhook" --> api
```
<sub>Drawn from `src/notifications/api.py:96-100`, `src/notifications/worker.py:57`, `src/notifications/retry.py:3-5`</sub>

### Message status

```mermaid
stateDiagram-v2
  [*] --> queued: POST /v1/notifications
  queued --> sent: provider accepted
  queued --> failed: permanent error or retries used up
  sent --> delivered: MailPost webhook (email only)
  sent --> bounced: MailPost webhook
  sent --> failed: MailPost dropped
  delivered --> [*]
  bounced --> [*]
  failed --> [*]
```
<sub>Drawn from `src/notifications/tracking.py:18-24`, `src/notifications/tracking.py:73-74`</sub>

### Sending one email

```mermaid
sequenceDiagram
  participant C as Caller
  participant A as api.py
  participant R as Redis
  participant W as worker.py
  participant M as MailPost
  C->>A: POST /v1/notifications (X-API-Key-Id, X-Signature)
  A->>A: verify HMAC, render template
  A->>A: tracker: queued
  A->>R: RPUSH notifications:pending
  A-->>C: 202 message_id
  W->>R: LPOP notifications:pending
  W->>M: POST /messages (Idempotency-Key = message_id)
  alt accepted
    W->>W: tracker: sent
  else 429 / 5xx / timeout
    W->>R: ZADD notifications:retry (backoff)
  else other 4xx
    W->>W: tracker: failed
  end
  M->>A: webhook delivered / bounced
  A->>A: tracker: delivered / bounced
```
<sub>Drawn from `src/notifications/email.py:42-43`, `src/notifications/worker.py:62-71`</sub>

## Components

| Component | Responsibility |
|---|---|
| API (api.py) | FastAPI app: send a notification, look up its status, receive MailPost webhooks. Also starts the queue worker as a thread in the same process. <sub>[code: `src/notifications/api.py:58-62`]</sub> |
| Caller authentication (auth.py) | Checks X-API-Key-Id and X-Signature, an HMAC-SHA256 of the request body, against keys from API_KEYS_JSON. <sub>[code: `src/notifications/auth.py:33-41`]</sub> |
| Templates (templates.py) | Versioned Jinja2 templates per channel; publishing a template adds a new version, rendering uses the latest unless a version is given. <sub>[code: `src/notifications/templates.py:25-32`]</sub> |
| Queue worker (worker.py) | Moves due retries back to pending, takes jobs off the pending list, sends each through the channel's provider and records sent or failed. <sub>[code: `src/notifications/worker.py:54-72`]</sub> |
| Retry scheduling (retry.py) | Exponential backoff with jitter on a Redis sorted set; a job that has used all its retries goes to the dead-letter list. <sub>[code: `src/notifications/retry.py:33-42`]</sub> |
| Email client (email.py) | Calls the MailPost API and splits failures into transient (429, 5xx, timeout: retried) and permanent (other 4xx: not retried). <sub>[code: `src/notifications/email.py:56-59`]</sub> |
| SMS client (sms.py) | Calls the TextRelay API after checking the number is E.164 and the text fits 459 characters (three GSM-7 segments). <sub>[code: `src/notifications/sms.py:17-18`]</sub> |
| Delivery tracker (tracking.py) | Keeps each message's status history and allows only valid transitions; maps MailPost webhook events to statuses. <sub>[code: `src/notifications/tracking.py:18-24`]</sub> |

## How it works

### Sending a message
1. The caller sends POST /v1/notifications with channel, recipient, template name and variables, signed with its API key. <sub>[code: `src/notifications/api.py:89-90`]</sub>
2. The API renders the template; an unknown template returns 404. Missing variables fail because the renderer uses StrictUndefined. <sub>[code: `src/notifications/api.py:91-94`, `src/notifications/templates.py:8`]</sub>
3. It records the message as queued first, then pushes the job onto the Redis list notifications:pending, and answers 202 with the message id. <sub>[code: `src/notifications/api.py:98-101`]</sub>
4. The worker thread polls every 0.5 s: it first moves retries that are due back to pending, then sends every pending job. <sub>[code: `src/notifications/worker.py:75-92`]</sub>
5. Success records sent with the provider's id. A permanent error records failed. A transient error schedules a retry. <sub>[code: `src/notifications/worker.py:62-71`]</sub>
6. A retry waits 2 s x 2^attempt, capped at 300 s, plus or minus 20%. After 5 retries the job is written to notifications:dead and the message is recorded as failed. <sub>[code: `src/notifications/retry.py:15-18`, `src/notifications/retry.py:37-39`]</sub>

### Tracking delivery
1. MailPost calls POST /v1/webhooks/mailpost with delivered, bounced or dropped events. <sub>[code: `src/notifications/tracking.py:73-74`]</sub>
2. An event that does not fit the current status returns 409, an unknown message id returns 404, a payload without a message id returns 400, and a repeated event changes nothing. <sub>[code: `src/notifications/api.py:115-122`, `src/notifications/tracking.py:83-84`]</sub>
3. Callers read the latest status with GET /v1/notifications/{message_id}. <sub>[code: `src/notifications/api.py:104-109`]</sub>

## Technology and why

| Technology | Used for | Why |
|---|---|---|
| Python 3.11, FastAPI, Pydantic v2 | The HTTP API and request validation <sub>[code: `pyproject.toml:5-9`]</sub> | _Not recorded._ Why FastAPI was chosen is not written down. |
| Redis 7 | Pending list, retry sorted set and dead-letter list <sub>[code: `src/notifications/retry.py:20-22`]</sub> | The platform team already ran Redis for session caching, so no new infrastructure; sorted sets make delayed retries simple; 5,000 messages a minute fits one Redis primary. <sub>[doc: `project_documents/project_a/adr-001-redis-retry-queue.md:33-36`]</sub> |
| MailPost (email provider) | Sending email over its HTTP API, with the message id as idempotency key <sub>[code: `src/notifications/email.py:30-43`]</sub> | The team needed an HTTP API, delivery and bounce webhooks, and idempotency keys. <sub>[doc: `project_documents/project_a/adr-002-email-provider.md:19-20`]</sub> |
| TextRelay (SMS provider) | Sending SMS <sub>[code: `src/notifications/sms.py:28-33`]</sub> | _Not recorded._ Why TextRelay was chosen is not written down. |
| Jinja2 | Rendering templates; HTML is auto-escaped and missing variables raise an error <sub>[code: `src/notifications/templates.py:6-8`]</sub> | _Not recorded._ Why Jinja2 was chosen is not written down. |
| httpx | HTTP client for both providers, with 10 s (MailPost) and 5 s (TextRelay) timeouts <sub>[code: `src/notifications/email.py:33`, `src/notifications/sms.py:33`]</sub> | _Not recorded._ |

## Key decisions

### Redis for the retry queue (ADR-001)
- **Problem:** Failed provider calls must be retried with backoff, using something the small team could operate. <sub>[doc: `project_documents/project_a/adr-001-redis-retry-queue.md:19-21`]</sub>
- **Options considered:** Redis list + sorted set; RabbitMQ with the delayed-message plugin; PostgreSQL table polling (SELECT ... FOR UPDATE SKIP LOCKED)
- **Chosen:** Redis: a pending list plus a sorted set scored by the next attempt time. <sub>[code: `src/notifications/retry.py:41`]</sub>
- **Why:** No new infrastructure; RabbitMQ meant a new cluster and its delayed plugin was judged less mature; Postgres polling added load to the tracking database. <sub>[doc: `project_documents/project_a/adr-001-redis-retry-queue.md:37-39`]</sub>
- **Consequence:** Jobs are delivered at least once, so sends must be idempotent; email uses the message id as MailPost's idempotency key. <sub>[doc: `project_documents/project_a/adr-001-redis-retry-queue.md:42-43`, `src/notifications/email.py:42-43`]</sub>
- **Consequence:** Redis needs AOF persistence or retries are lost on restart; up to about 1 s of scheduling can be lost in a crash. <sub>[doc: `project_documents/project_a/adr-001-redis-retry-queue.md:44-45`]</sub>
- **Consequence:** Not suitable for multi-region fan-out without re-evaluation. <sub>[doc: `project_documents/project_a/adr-001-redis-retry-queue.md:46`]</sub>

### MailPost as the email provider (ADR-002)
- **Problem:** Transactional email needs an HTTP API, delivery and bounce webhooks, and idempotency keys. <sub>[doc: `project_documents/project_a/adr-002-email-provider.md:19-20`]</sub>
- **Chosen:** MailPost through its REST API, with delivery events received on POST /v1/webhooks/mailpost. <sub>[doc: `project_documents/project_a/adr-002-email-provider.md:23-24`]</sub>
- **Why:** _Not recorded._ The ADR names the requirements but not which other providers were compared or why MailPost won.
- **Consequence:** Switching providers needs a new client module and a new webhook adapter. <sub>[doc: `project_documents/project_a/adr-002-email-provider.md:30`]</sub>

### Raise retries from 3 to 5 and add jitter (v2.1.0)
- **Problem:** _Not recorded._
- **Chosen:** MAX_RETRIES raised from 3 to 5 with plus or minus 20% jitter, and a dead-letter list added. <sub>[doc: `CHANGELOG.md:14-15`]</sub>
- **Why:** _Not recorded._ The changelog says what changed, not why.

### Remove the push notification module (v2.0.0) (reverted)
- **Problem:** _Not recorded._
- **Chosen:** The experimental push module and its PushBeam client were removed. Push was never enabled in production. <sub>[doc: `CHANGELOG.md:18-19`]</sub>
- **Why:** _Not recorded._ Why it was dropped instead of finished is not written down.

### HMAC service keys, no OAuth2/JWT
- **Problem:** Only internal services call the API. <sub>[doc: `project_documents/project_a/architecture.md:59-60`]</sub>
- **Chosen:** Each caller has a key id and secret; the request body is signed with HMAC-SHA256. There is no OAuth2 or JWT support. <sub>[code: `src/notifications/auth.py:1-4`]</sub>
- **Why:** _Not recorded._ The architecture doc says the service is internal-only; whether HMAC was a deliberate long-term choice or a first version is not recorded.

### Run the queue worker inside the API process (v2.1.1)
- **Problem:** _Not recorded._
- **Chosen:** The API starts the worker as a daemon thread unless NOTIFY_RUN_WORKER=0. <sub>[code: `src/notifications/api.py:58-62`, `CHANGELOG.md:8-9`]</sub>
- **Why:** _Not recorded._

## Configuration

| Setting | Value | Meaning |
|---|---|---|
| `REDIS_URL` | `redis://localhost:6379/0` | Redis for the queues; memory:// uses an in-process fake for local development <sub>[code: `src/notifications/api.py:39-43`]</sub> |
| `NOTIFY_PROVIDER` | `mailpost` | mailpost sends for real; console only logs messages <sub>[code: `src/notifications/worker.py:48-51`]</sub> |
| `NOTIFY_RUN_WORKER` | `1` | 1 runs the worker thread inside the API process <sub>[code: `src/notifications/api.py:58`]</sub> |
| `API_KEYS_JSON` |  | Caller key ids and secrets as JSON, read on every request <sub>[code: `src/notifications/auth.py:16-18`]</sub> |
| `MAX_RETRIES` | `5` | Retries before a job is dead-lettered; set in code, not configurable <sub>[code: `src/notifications/retry.py:15`]</sub> |

## Limits and gotchas
- Statuses and templates live in memory: restarting the API loses every message's status and every published template. <sub>[code: `src/notifications/tracking.py:44`, `src/notifications/templates.py:22`]</sub>
- Derived from the code: with 5 retries at 2, 4, 8, 16 and 32 s (plus or minus 20%), a provider outage longer than about one minute sends messages to the dead-letter list. <sub>[code: `src/notifications/retry.py:25-30`, `src/notifications/retry.py:15-17`]</sub>
- SMS never reaches delivered: TextRelay delivery receipts are not consumed. <sub>[code: `src/notifications/sms.py:3-4`]</sub>
- MailPost webhooks are not signature-checked, so anyone who can reach the endpoint can change a message's status. <sub>[code: `src/notifications/api.py:114`]</sub>
- Single-tenant: one sender domain and one SMS sender id. <sub>[doc: `project_documents/project_a/architecture.md:63-64`]</sub>
- psycopg is a declared dependency, but no code uses it. <sub>[code: `pyproject.toml:13`]</sub>

## Where the docs and the code disagree

The code is what runs today. Fix the doc or the code, then update this card.

### Maximum retries
- **Docs say:** The PRD says at most 3 retry attempts. <sub>[doc: `project_documents/project_a/prd.md:38`]</sub>
- **Code says:** MAX_RETRIES is 5, raised in v2.1.0. <sub>[code: `src/notifications/retry.py:15`]</sub>
- **Impact:** The PRD is out of date. Anyone sizing from the PRD underestimates how long a failing message stays in the queue.

### Where delivery status is stored
- **Docs say:** The architecture doc says tracking.py writes to the PostgreSQL table notification_events. <sub>[doc: `project_documents/project_a/architecture.md:35`]</sub>
- **Code says:** The tracker is an in-memory dictionary; nothing is written to PostgreSQL. <sub>[code: `src/notifications/tracking.py:44-45`]</sub>
- **Impact:** Status history is lost on every restart, and support agents cannot rely on it.

### MailPost webhook signature
- **Docs say:** The v2.0.0 changelog and ADR-002 say webhooks are verified with the MailPost signing secret. <sub>[doc: `CHANGELOG.md:20`, `project_documents/project_a/adr-002-email-provider.md:28`]</sub>
- **Code says:** The webhook handler does not check a signature. <sub>[code: `src/notifications/api.py:114`]</sub>
- **Impact:** A security control the docs promise is missing.

### How often retries are picked up
- **Docs say:** ADR-001 says a scheduler moves due retries back every second. <sub>[doc: `project_documents/project_a/adr-001-redis-retry-queue.md:30`]</sub>
- **Code says:** The worker loop runs every 0.5 s and promotes due retries on each pass. <sub>[code: `src/notifications/worker.py:86`]</sub>
- **Impact:** Minor: retries run slightly sooner than documented.

## Reusable pieces

| Piece | Unit | How to reuse | Where |
|---|---|---|---|
| Send Notification API | endpoint | call_endpoint: `POST /v1/notifications with X-API-Key-Id and X-Signature` | `src/notifications/api.py:89-101` |
| Notification Status API | endpoint | call_endpoint: `GET /v1/notifications/{message_id}` | `src/notifications/api.py:104-109` |
| MailPost Webhook API | endpoint | call_endpoint: `POST /v1/webhooks/mailpost` | `src/notifications/api.py:112-122` |
| Redis Retry Queue | module | import: `schedule_retry(r, job)` | `src/notifications/retry.py:33-42` |
| HMAC API Key Authentication | module | import: `Depends(require_api_key)` | `src/notifications/auth.py:33-41` |
| Delivery Tracker | module | import: `DeliveryTracker().record(message_id, Status.SENT)` | `src/notifications/tracking.py:42-86` |
| MailPost Email Client | module | import: `MailPostClient().send(EmailMessage(...))` | `src/notifications/email.py:30-60` |
| TextRelay SMS Client | module | import: `TextRelayClient().send(SmsMessage(...))` | `src/notifications/sms.py:28-53` |
| Versioned Template Store | module | import: `TemplateStore().render(name, variables)` | `src/notifications/templates.py:20-43` |
| Notification Queue Worker | module | import: `run_forever(r, tracker, senders, stop)` | `src/notifications/worker.py:85-92` |

## Open questions for the team
- [ ] Why FastAPI, Jinja2 and TextRelay? Were alternatives compared?
- [ ] Why were retries raised from 3 to 5 in v2.1.0? Was there an incident?
- [ ] Why was push removed instead of finished, and is it expected to come back?
- [ ] Is HMAC the long-term auth for callers, or is OAuth2 planned?
- [ ] Why does the worker run inside the API process? Is the service deployed as a single replica? With several replicas, each one has its own in-memory tracker, so a status lookup can miss messages another replica sent.
- [ ] When will statuses and templates move to PostgreSQL, as the architecture doc describes?
- [ ] Does TextRelay de-duplicate on client_ref? At-least-once delivery means an SMS can be sent twice otherwise.
- [ ] Who owns fixing the missing webhook signature check?
