---
title: Customer Notification Platform — Product Requirements
doc_id: PRJA-PRD-001
project_id: project-a
version: 1.2
effective_date: 2025-04-10
owner: Priya Raman (Product, Customer Platform)
classification: internal
status: current
supersedes: PRJA-PRD-000
---

# Customer Notification Platform — PRD

> Fictional project (Northwind Labs, Customer Platform domain). Synthetic data.

## 1. Overview
The Customer Notification Platform (CNP) sends transactional notifications
(account alerts, password resets, billing reminders) to customers of the
Northwind customer portal by **email** and **SMS**.

Repository: `notification-service`
(https://github.com/northwind-labs-synthetic/notification-service)

## 2. Goals
- One internal API for all customer-facing transactional messages.
- Reliable delivery with automatic retries.
- Centrally managed, versioned message templates.
- Delivery status visible to support agents.

## 3. Functional Requirements

| ID | Requirement |
|----|-------------|
| CNP-FR-01 | Authenticate internal callers using service API keys (HMAC-signed). |
| CNP-FR-02 | Send email through the MailPost provider API. |
| CNP-FR-03 | Send SMS through the TextRelay provider API. |
| CNP-FR-04 | Failed sends are retried automatically. **Maximum retry attempts: 3**, with exponential backoff. |
| CNP-FR-05 | Templates are stored with versions and rendered with Jinja-style variables. |
| CNP-FR-06 | Track delivery status per message: `queued`, `sent`, `delivered`, `failed`, `bounced`. |
| CNP-FR-07 | Expose `GET /v1/notifications/{id}` for status lookup. |

## 4. Non-Functional Requirements
- Throughput: 5,000 messages/minute peak.
- p95 enqueue latency < 100 ms.
- Single-tenant: serves only the Northwind customer portal.

## 5. Out of Scope
- Push notifications (mobile/web).
- Multi-tenant configuration (per-brand senders or templates).
- Marketing / bulk campaigns.

## 6. Known Limitations
- SMS delivery tracking records `sent`/`failed` only; TextRelay delivery
  receipts are not yet consumed, so SMS never reaches `delivered`.
