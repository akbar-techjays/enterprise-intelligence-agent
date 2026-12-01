---
title: "ADR-001: Send HR emails synchronously via SMTP"
doc_id: PRJC-ADR-001
project_id: project-c
version: 1.0
effective_date: 2025-11-18
owner: Daniel Achterberg (Engineer, People Systems)
classification: internal
status: current
supersedes: none
---

# ADR-001: Send HR emails synchronously via the corporate SMTP relay

## Status
Accepted (2025-11-18)

## Context
HR Portal sends fewer than 200 internal emails per day. The team wanted to
avoid running extra infrastructure.

## Decision
Send email synchronously with Python `smtplib` through the corporate relay.
No message queue, no retry, no provider webhooks.

## Consequences
- Simple to operate; no Redis or worker processes.
- Transient SMTP failures result in lost emails (logged only).
- **Not suitable** for customer-facing or high-volume notifications.
