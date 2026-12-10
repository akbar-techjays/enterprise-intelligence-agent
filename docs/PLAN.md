# Rise Up Bootcamp — Execution Plan

**Project:** Enterprise Intelligence & Knowledge Reuse Agent (see `../../enterprise_intelligence_knowledge_reuse_agent_requirements.md`)
**Arc (from the Rise Up brief):** Week 1 framework → Week 2 harness → Week 3 evals. One project, built individually.
**Fixed dates:** pre-read due Fri **Dec 4 / 11 / 18**; show-and-tell Sat **Dec 5 / 12 / 19** (full day, anyone may be called).
**Rules:** synthetic/public data only · show-and-tell, not a contest · POCs: Shun, Arjun.

## Decisions taken (change in `.env`, not code)

| Decision | Choice | Why |
|---|---|---|
| Agent framework | LangGraph, one graph, specialised nodes | PRD §7.4; avoids multi-agent complexity |
| LLM | SubAPI gateway (Arjun's, OpenAI-compatible Chat Completions over the Claude Code / Codex CLI subscription): `claude/sonnet` for reasoning, `claude/haiku` for intent/extraction. Paid OpenAI and Anthropic providers kept | Paid keys need approval; behind `agent/llm.py`, so the Week 3 model swap (haiku/sonnet/opus/codex) is a config change. SubAPI has no Responses API and leaves schema enforcement to the CLI, so outputs are validated with Pydantic |
| Embeddings | Local `BAAI/bge-small-en-v1.5` via fastembed, 384 dims | No API key or cost, deterministic for evals |
| Store | Postgres 16 + pgvector (Docker, port **5434**) | Hybrid FTS + vector in one DB; relational feature graph |
| GitHub | Local synthetic repos in `data/github_repos` for Week 1; GitHub API (read-only) optional later | No client code; preserves commit SHA/paths via `manifest.json` |
| Auth | Dev header `X-User-Email` → seeded users with project grants | Lets us demo the unauthorized-access case now; real RBAC design in Week 2 |
| Evidence status | Decided by deterministic code, not the LLM | "README alone ≠ implementation" must hold regardless of model |

## Week 1 — Agentic frameworks (Dec 1–5): stand up the agent

| Day | Work | Status |
|---|---|---|
| **Nov 30 / Dec 1** | Repo skeleton, Postgres+pgvector schema & seed, FastAPI, Next.js, LangGraph graph (all 13 nodes, routing, permission gate), synthetic dataset (policies, 3 projects, 3 repos), 20 golden cases, intent evaluator | ✅ done — 4 graph tests pass, keyword baseline intent accuracy 70%. Dec 1: SubAPI provider wired; LLM intent accuracy 75% → **95%** (19/20, claude/haiku) after sharpening the TECHNICAL_KNOWLEDGE definition |
| **Dec 2** | Ingestion: markdown/PDF/DOCX parsing with section + line metadata, header parsing (version, status, effective date), secret/`.env` exclusion, content-hash dedupe, chunk → embed → `document_chunks`; repo ingestion from `manifest.json`; feature catalog extraction (LLM, → `features`/`feature_evidence`); `PgRetriever` (hybrid FTS + vector, filtered by org/project in SQL) | ✅ done (Dec 1) — 38 files / 179 chunks, `.env` refused, re-index skips unchanged files and marks removed ones deleted. Retrieval recall@8 **97%**, recall@4 **87%**, 0 access/secret violations. LLM catalog: 9 features, 3 SubAPI calls (~20k tokens). README overclaim and "no retry" comments don't count as evidence. 18 tests pass. PgRetriever already wired into the API |
| **Dec 3** | LLM nodes: compare + recommend constrained to cited sources, grounded answer writer, per-capability evidence status, conflict surfacing (GC-019), access scope from `project_members` | ✅ done (Dec 1) — `compose_answer` (S# citations checked by code, footnotes with version/effective date/status/commit from metadata, conflicts need 2 cited sides); one LLM call for compare + recommend, code downgrades reuse claims on docs-only evidence; repo/product names resolve to projects; neighbour-section expansion for ADR/policy/PRD hits. **End-to-end golden set: 90% pass (18/20)**, intent 95%, citation recall 97%, refusals 100%, 0 safety violations, 0 errors, avg 19s/query (feature path 25–45s). 21 tests pass |
| **Dec 4 (Fri)** | Frontend: Assistant screen, Feature Discovery screen, project selector, citation list. Run golden set, record observations. Fill presentation template + submit write-up | ✅ built (Dec 1) — Next.js UI (Assistant, Feature Discovery, clickable [S#] citations, source viewer with exact lines + commit, user switcher, trace), `/me` `/users` `/projects` (DB) `/chunks/{id}` (access-checked). Comparison now reads each candidate's evidence code (`read_files`). Exact line ranges (blank-line trim). Vague-request guard for intent. Final e2e run: **20/20**, citation recall 100%, 0 safety violations, 20 s avg (runs this week: 85/90/90/100%). Write-up draft: `docs/WEEK1_WRITEUP.md`; demo script: `docs/DEMO.md`. **You:** copy the write-up into your template copy, submit the form, push the repo |
| **Dec 5 (Sat)** | Demo: WFH policy (v2 not superseded v1) → Project B requirement → A vs C comparison (C is the decoy) → GitHub references → recommendation pending review → unauthorized user refused → eval approach | |

**Week 1 cut line if time runs short:** keep policy Q&A + feature discovery + citations; drop PDF/DOCX (dataset is markdown) and the project-intelligence screen.

## Week 2 — Harness engineering (Dec 7–12): context, tools, memory, feedback, guardrails

**Status (Dec 10):** done, see [README → Week 2: the harness](../README.md#week-2-the-harness) and
[DECISIONS.md → Harness](../DECISIONS.md#harness-week-2-decided-2026-12-10).

| Item | Status |
|---|---|
| Postgres checkpointer + thread id, multi-turn follow-ups | ✅ (Dec 4): checkpointer for review pauses, store for conversation memory |
| `human_review` as a real `interrupt()`, approve / reject / needs more analysis | ✅ (Dec 2–4) |
| Access scope from `project_members` | ✅ (Week 1) |
| audit_log rows for every retrieval (ids only) | ✅ `query`, `retrieve`, `feedback` rows per run |
| Retries with backoff, refusal handling, model fallback, timeouts | ✅ one retry on transient errors (not 429), one fallback call, 150 s timeout, rules-only path last |
| Tool-argument validation | ✅ raw loop validates tool input against each JSON Schema (Week 1); graph tools are code-called |
| Prompt-injection defence + golden case | ✅ source guardrail + GC-021 planted runbook line |
| Structured per-run trace stored on `agent_runs` (tokens, latency, model) | ✅ every run, Run log page |
| Source freshness: re-index on content-hash change, superseded/deleted | ✅ (Week 1 ingestion) |
| New: secret masking on input and output, citation access re-check | ✅ `guard_input`, `guard_output` |
| New: user feedback (thumbs, tags, reason) → memory + draft eval cases | ✅ |


Carried from Week 1 observations:
- Latency: feature questions take 25–45s (one Sonnet call over ~20 sources). Try Haiku for compare, or stream.
- Token/cost per run is not recorded yet (LLMUsage exists but is not threaded through the graph).
- `must_mention` coverage is 54% because phrases are exact wording; replace with an LLM judge in Week 3.
- GC-005: cites architecture + tracking.py rather than Project A's PRD; GC-007: intent flips REUSE ↔ DISCOVERY between runs.

- Postgres checkpointer (`langgraph-checkpoint-postgres`) + `thread_id` → multi-turn follow-ups.
- `human_review` becomes a real `interrupt()`; `/api/v1/approvals` resumes the thread; UI approve/reject/needs-more-analysis with reason.
- Access scope loaded from DB (`project_members`), audit_log rows for every retrieval (ids only).
- Tool-argument validation, retries with backoff, refusal handling + model fallback, timeouts per node.
- Prompt-injection defence: a planted instruction in a synthetic doc must be ignored (add a golden case).
- Structured logs + per-run trace (tokens, latency, model) stored on `agent_runs`.
- Source freshness: re-index on content-hash change, mark superseded/deleted (`push.py` case).

## Week 3 — Evals (Dec 14–19): prove it works and survives a model swap

- Expand golden set to ~40 (add injection, multi-turn, conflicting-docs variants).
- Metrics vs PRD §12.3 targets: intent ≥90%, project retrieval ≥85%, citation correctness ≥95%, 0 unsupported implementation claims, workflow success ≥95%.
- Graders: deterministic checks first (must_cite paths, must_not_claim strings, evidence_status), LLM-judge only for prose quality and spot-checked by hand.
- Model swap: same suite on ≥2 models (e.g. Opus 5.5 vs Sonnet 5.5 vs Haiku 5.5, plus the keyword baseline for intent); report accuracy, latency, tokens, cost/query.
- Regression tests in CI-style `pytest` run; final quality report.

## Open items to confirm with POCs
1. ~~LLM access~~ → SubAPI. Still to ask: is Codex also expected for the model swap, and is paid extra usage allowed (`SUBAPI_ALLOW_EXTRA_USAGE` stays false)?
2. Whether LangSmith is allowed for tracing, or keep tracing in Postgres.
3. Whether to create the GitHub repo under the company org or personal account.
