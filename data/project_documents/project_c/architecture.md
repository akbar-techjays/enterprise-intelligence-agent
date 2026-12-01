---
title: HR Platform — Architecture
doc_id: PRJC-ARCH-001
project_id: project-c
version: 1.0
effective_date: 2025-11-20
owner: Daniel Achterberg (Engineer, People Systems)
classification: internal
status: current
supersedes: none
---

# HR Platform — Architecture

> Fictional project. Synthetic data.

## 1. Stack
- Python 3.10, Flask
- SQLite (dev) / PostgreSQL (prod)
- Python standard library `smtplib` for email via the corporate SMTP relay

## 2. Components

| Module | Responsibility |
|--------|----------------|
| `src/onboarding/workflow.py` | Onboarding step state machine; calls mailer on each step |
| `src/mailer/smtp_sender.py` | Synchronous SMTP send (one attempt, no queue) |
| `src/approvals/approval.py` | Manager → HR approval chain |

## 3. Email
Emails are sent **synchronously** inside the web request. There is **no queue,
no retry, and no delivery tracking**. If the SMTP relay is unavailable the
error is logged and the onboarding step still advances.

## 4. Testing
No automated test suite exists yet (tracked as tech debt HRP-112).
