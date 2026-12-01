---
title: "ADR-001: Why Redis for the retry queue"
doc_id: PRJA-ADR-001
project_id: project-a
version: 1.0
effective_date: 2025-03-18
owner: Marcus Oyelaran (Tech Lead, Customer Platform)
classification: internal
status: current
supersedes: none
---

# ADR-001: Use Redis for the notification retry queue

## Status
Accepted (2025-03-18)

## Context
Failed provider calls must be retried with exponential backoff. We needed a
delayed-job mechanism that the small Customer Platform team could operate.
Options considered:

1. **Redis** (list for pending jobs + sorted set keyed by next-attempt time)
2. **RabbitMQ** with delayed-message plugin
3. **PostgreSQL** table polling (`SELECT ... FOR UPDATE SKIP LOCKED`)

## Decision
Use **Redis 7**. Pending jobs go to the list `notifications:pending`; retries
go to the sorted set `notifications:retry` with score = next attempt epoch
time. A scheduler loop moves due items back to the pending list every second.

## Rationale
- Redis was already operated by the platform team for session caching — no new
  infrastructure.
- Sorted sets give simple, efficient delayed scheduling.
- Throughput need (5,000 msg/min) is well within a single Redis primary.
- RabbitMQ would add a new cluster to operate; the delayed plugin was judged
  less mature for our needs.
- Postgres polling added load to the tracking database.

## Consequences
- Jobs are at-least-once; senders must be idempotent (message id used as
  provider idempotency key).
- Redis persistence (AOF, every second) is required to avoid losing retries
  on restart; up to ~1 s of retry scheduling may be lost on crash.
- Not suitable for multi-region fan-out without re-evaluation.
