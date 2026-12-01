---
title: E-commerce Platform — Architecture
doc_id: PRJB-ARCH-001
project_id: project-b
version: 1.0
effective_date: 2026-07-01
owner: Tomasz Lindqvist (Tech Lead, Commerce)
classification: internal
status: current
supersedes: none
---

# E-commerce Platform — Architecture

> Fictional project. Synthetic data.

## 1. Stack
- Node.js 20, TypeScript 5, Fastify
- PostgreSQL 16 (row-level `tenant_id` on all tables)
- AWS-style managed message bus "EventStream" (fictional) for order events
- Identity: AuthHarbor (OAuth2 / OIDC), RS256 JWTs validated via JWKS

## 2. Components

| Module | Responsibility |
|--------|----------------|
| `src/auth/jwt.ts` | Verify AuthHarbor JWTs (RS256, JWKS), extract `sub`, `tenant_id`, scopes |
| `src/checkout/checkout.ts` | Cart pricing, tax, payment authorization, order creation |
| (planned) notifications | Consume order events and notify shoppers — not implemented |

## 3. Events
Checkout publishes `order.created` and `order.paid` to EventStream. Fulfilment
publishes `order.shipped` and `order.delivered`. A future notification
service is expected to consume these events.

## 4. Tenancy
All APIs require a `tenant_id` claim. Each merchant has its own branding,
sender email domain, and SMS sender ID.
