---
title: E-commerce Platform — Notification Service Requirement
doc_id: PRJB-REQ-004
project_id: project-b
version: 0.9
effective_date: 2026-10-20
owner: Elena Vasquez (Product, Commerce)
classification: internal
status: current
supersedes: none
---

# Notification Service Requirement (Project B)

> Fictional project. Synthetic data.

## 1. Requirement
**Build a notification service supporting email, SMS, retry handling, and
delivery tracking.**

Shoppers must be notified of order events (`order.paid`, `order.shipped`,
`order.delivered`, `order.cancelled`).

## 2. Capabilities Requested

| ID | Capability |
|----|-----------|
| NR-01 | Email notifications |
| NR-02 | SMS notifications |
| NR-03 | **Mobile push notifications** (iOS/Android via PushBeam, fictional) |
| NR-04 | Automatic retry handling with backoff for transient failures |
| NR-05 | Delivery tracking for **all channels**, including SMS delivery receipts |
| NR-06 | Per-tenant (merchant) templates, branding, and sender identity |
| NR-07 | Consume order events from EventStream |

## 3. Constraints
- **Stack:** must run in the Commerce TypeScript / Node.js 20 runtime, or be
  deployable as an independent service behind the Commerce API gateway.
- **Authentication:** callers authenticate with **OAuth2 client credentials
  issued by AuthHarbor**; RS256 JWT access tokens. Internal HMAC API keys are
  not accepted by the Commerce gateway.
- **Multi-tenancy:** every notification, template, and tracking record must be
  scoped by `tenant_id`; tenants must never see each other's data.
- **Scale:** 20,000 notifications/minute peak during sales events.
- **Data residency:** EU merchants' notification records stored in the EU
  region.

## 4. Open Questions
- Can an existing Northwind notification capability be reused, or must this be
  built new?
- Which SMS provider supports delivery receipts in all target countries?
