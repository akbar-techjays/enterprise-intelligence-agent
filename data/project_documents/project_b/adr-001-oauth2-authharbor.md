---
title: "ADR-001: OAuth2 / OIDC with AuthHarbor for Storefront authentication"
doc_id: PRJB-ADR-001
project_id: project-b
version: 1.0
effective_date: 2026-06-30
owner: Tomasz Lindqvist (Tech Lead, Commerce)
classification: internal
status: current
supersedes: none
---

# ADR-001: Use AuthHarbor (OAuth2 / OIDC) for authentication

## Status
Accepted (2026-06-30)

## Context
Storefront serves shoppers, merchant admins, and machine clients across many
tenants. We need standards-based tokens with tenant claims.

## Decision
Use **AuthHarbor** (fictional OIDC provider). APIs accept RS256 JWT access
tokens validated against the AuthHarbor JWKS endpoint. Required claims:
`sub`, `tenant_id`, `scope`, `aud = storefront-api`.

## Consequences
- Services joining the Commerce gateway must accept AuthHarbor JWTs.
- Components using other auth schemes (e.g. HMAC API keys) need an adapter or
  gateway translation before they can be called from Storefront.
