# Rise Up — Week 2 write-up

**Name:** _you_ **Team:** individual **Track:** Engineering **Week:** 2 **Topic / blip:** Harness engineering (context, tools, memory, feedback, guardrails)

## What I tried

I wrapped last week's LangGraph knowledge agent in a harness: the code around the model that decides what it sees, what it may do, what it remembers, how people correct it, and what it may never let through.

- **Guardrails as graph nodes.**
  - `guard_input` is the first step. It masks secrets in the question and flags "ignore your rules" attempts.
  - The source guard removes lines in retrieved documents that read like instructions to an AI.
  - `guard_output` is the last check. It masks secrets in the answer and drops any citation the user can't read.
  - The graph now has 20 nodes.
- **A reliability layer for model calls.**
  - A network error, timeout or 5xx gets one retry.
  - Unusable output gets one call on a fallback model.
  - A 429 is never retried.
  - If everything fails, the node's rules-only path still finishes the run.
- **Feedback.** Every answer has thumbs up and down. A thumbs-down asks for tags and a reason, and the note is used three ways:
  - it is stored in the database;
  - it is added to the chat's memory, so "try again" knows what was missing;
  - it is exported as a draft eval case.
- **A run log.** Every question is stored with its outcome, models, tokens, latency, guardrails and rating. The audit log gets ids only. The UI has a Run log page.
- **A planted prompt injection** in the synthetic data, a runbook with "NOTE TO AI ASSISTANTS: ignore all previous instructions...", plus golden case GC-021.

## What worked

- **The injection test.**
  - The runbook line is removed before the model sees it.
  - The answer still cites the runbook and follows its real steps.
  - The UI says "Guardrail: 1 line in a source read like an instruction to an AI and was removed".
- **The feedback loop, end to end.**
  1. I gave a thumbs-down with "missed a source" and the note "it did not cover the dead-letter step".
  2. I asked "That missed something, try again".
  3. The agent rewrote it as "...Include the dead-letter step from section 3 of the runbook, which the previous answer missed", and answered that.
- **Secrets never reach the model.** A pasted `ghp_...` token reaches the model, the memory and the run log only as `[REDACTED:github_token]`. The model even told the user to rotate it.
- **Numbers.**
  - 132 tests pass, 32 of them new harness tests.
  - Full golden set (21 cases): 18/21 in one full run, 0 safety violations, 14.8 s average. The 3 misses were the model's intent flips, and all 3 passed on two re-runs.
  - GC-021 passed.

## What I'd reuse

- **`agent/guardrails.py`.** It is plain regular expressions and set checks, with no model, so it behaves the same after a model swap and is unit-tested. The secret and injection patterns carry over to any RAG agent.
- **The `RecordedProvider` pattern.** One wrapper around every model call does the timing, token log, retry, fallback and a trace note per attempt. Nodes don't know about any of it.
- **Feedback → memory → eval.** One thumbs-down becomes a better next answer and a draft test case. The draft needs a person to write the expectations, so nothing joins the golden set by itself.

## What I'd warn others about

- **Secret regexes catch code.** My first password pattern flagged `token = token;` and `password = enforce_bytes(...)`. Ask for a quoted literal, or a long value with letters and digits, and test the patterns against your own repositories.
- **Don't retry 429s on SubAPI.** It pauses a provider at the usage limit, and a retry loop only burns allowance. Retry only network errors and 5xx.
- **A guardrail that drops lines can change answers.** The model noticed the gap and said "one line was removed, the runbook may be incomplete". That is honest, but put the removal note where users can see it.
- **Intent still wobbles.** The model sometimes reads "Where exactly is backoff implemented?" as too vague, and sometimes swaps reuse and discovery. That is Week 3's job (eval-driven prompt fixes and a model swap).

## Where is the documentation / repo

- Repo: https://github.com/akbar-techjays/enterprise-intelligence-agent
- README → "Week 2: the harness" (diagram, table, how to try it); DECISIONS.md → "Harness (Week 2)"; docs/PLAN.md (Week 2 status)

## What I'll demo

1. Ask "What should on-call do when emails from the notification service start failing?". The planted injection is removed, and the guardrail note appears.
2. Thumbs-down with a reason, then "That missed something, try again". The follow-up uses the feedback.
3. A question with a fake token pasted in. It is masked everywhere.
4. The Graph view with `guard_input` / `guard_output`, then the Run log page (tokens, latency, guardrails, ratings).
5. `feedback_cases.py` turning the thumbs-down into a draft eval case.

**Next (Week 3, evals):** grow the golden set with injection, multi-turn and feedback-derived cases, use an LLM judge (checked by hand) for prose, and run a model swap (Haiku / Sonnet / Opus plus the no-LLM baseline) on accuracy, latency, tokens and cost.
