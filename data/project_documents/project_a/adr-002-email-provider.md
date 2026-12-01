---
title: "ADR-002: Use MailPost as the email provider"
doc_id: PRJA-ADR-002
project_id: project-a
version: 1.0
effective_date: 2025-03-25
owner: Marcus Oyelaran (Tech Lead, Customer Platform)
classification: internal
status: current
supersedes: none
---

# ADR-002: Use MailPost as the email provider

## Status
Accepted (2025-03-25)

## Context
We need a transactional email provider with an HTTP API, delivery/bounce
webhooks, and idempotency keys. (MailPost is a fictional provider.)

## Decision
Use **MailPost** via its REST API. Delivery and bounce events are received on
`POST /v1/webhooks/mailpost` and translated into tracking status updates.

## Consequences
- Email delivery tracking reaches `delivered` / `bounced` via webhooks.
- Webhook signature verification uses the MailPost signing secret
  (stored in the secret manager, never in the repository).
- Switching providers requires a new client module and webhook adapter.
