---
title: HR Platform — Product Requirements
doc_id: PRJC-PRD-001
project_id: project-c
version: 1.1
effective_date: 2025-11-05
owner: Hannah Okafor (Product, People Systems)
classification: internal
status: current
supersedes: PRJC-PRD-000
---

# HR Platform ("HR Portal") — PRD

> Fictional project (Northwind Labs, HR domain). Synthetic data.

## 1. Overview
Internal portal that runs employee onboarding, sends onboarding and approval
emails to employees and managers, and routes approval requests (equipment,
access, leave).

Repository: `hr-portal`
(https://github.com/northwind-labs-synthetic/hr-portal)

## 2. Functional Requirements

| ID | Requirement |
|----|-------------|
| HR-FR-01 | Employee onboarding workflow with ordered steps (account, laptop, training, buddy). |
| HR-FR-02 | Email notifications to new hires and managers at each onboarding step. |
| HR-FR-03 | Multi-step approval workflow (manager → HR) for equipment and access requests. |
| HR-FR-04 | Employee sign-in via the corporate SSO session. |

## 3. Non-Functional Requirements
- Low volume: < 200 emails/day.
- Internal users only.

## 4. Notes
Email is sent directly through the corporate SMTP relay. Delivery tracking and
SMS are not required for this internal tool.
