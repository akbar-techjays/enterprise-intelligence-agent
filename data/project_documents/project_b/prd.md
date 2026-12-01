---
title: E-commerce Platform — Product Requirements
doc_id: PRJB-PRD-001
project_id: project-b
version: 1.0
effective_date: 2026-06-15
owner: Elena Vasquez (Product, Commerce)
classification: internal
status: current
supersedes: none
---

# E-commerce Platform ("Storefront") — PRD

> Fictional project (Northwind Labs, E-commerce domain). Synthetic data.

## 1. Overview
A multi-tenant storefront that lets merchant brands hosted by Northwind Labs
sell to shoppers on web and mobile.

Repository: `storefront`
(https://github.com/northwind-labs-synthetic/storefront)

## 2. Functional Requirements

| ID | Requirement |
|----|-------------|
| SF-FR-01 | Shopper and merchant-admin authentication via OAuth2 / OIDC with the AuthHarbor identity provider; APIs accept RS256 JWT access tokens. |
| SF-FR-02 | Cart and checkout with tax calculation and payment authorization through the PayLane gateway (fictional). |
| SF-FR-03 | Order lifecycle: `created` → `paid` → `shipped` → `delivered` / `cancelled`. |
| SF-FR-04 | Multi-tenancy: every request is scoped to a `tenant_id` (merchant). |
| SF-FR-05 | Customer notifications for order events — see `notification_requirement.md` (**not yet built**). |

## 3. Non-Functional Requirements
- Node.js 20, TypeScript 5.
- p95 checkout API latency < 400 ms.
- Tenant data isolation enforced at the service layer.

## 4. Status
Authentication and checkout are implemented. Notifications are planned for
Q1 2027 and have **no implementation** yet.
