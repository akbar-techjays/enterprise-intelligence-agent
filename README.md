# Enterprise Intelligence & Knowledge Reuse Agent

LangGraph agent that answers questions about how a company's code is built and finds reusable features across projects, with evidence-backed citations and human review. Code only: HR and policy questions are out of scope. Rise Up AI Bootcamp, Dec 2026. The demo data is synthetic; real repositories can be pulled locally ([below](#real-repositories)) and are never committed.

- Plan: [docs/PLAN.md](docs/PLAN.md)
- Dataset and trap index: [data/README.md](data/README.md)
- Demo scripts: [Week 1](docs/DEMO.md), [Week 2 harness](docs/DEMO_WEEK2.md)
- Framework decision, spikes and reflection: [DECISIONS.md](DECISIONS.md)
- System cards (how each system is built and why): [docs/system-card/SPEC.md](docs/system-card/SPEC.md)

## Week 1 checklist

Everything below runs from a fresh clone with only [uv](https://docs.astral.sh/uv/): no Docker, database or
API key (`cd backend && uv sync` first).

| Week 1 item | Where | Run it |
|---|---|---|
| Problem: user, task, definition of done, why an agent, 5 examples (one ambiguous) | [The problem](#the-problem) | — |
| Runs end to end on any input | [agent/cli.py](backend/agent/cli.py): answer, sources and the step trace | `uv run python -m agent.cli --no-llm "Show me the retry code in the notification service"` |
| Framework decision: 3 options, 2 spikes, trade-offs, date | [DECISIONS.md](DECISIONS.md) | — |
| Raw agent loop: model call → tool call → result → max steps, and what was tedious | [agent/raw_loop.py](backend/agent/raw_loop.py), [DECISIONS.md](DECISIONS.md#spikes) | `uv run python -m agent.raw_loop --no-llm "Show me the retry code in the notification service"` |
| Tools with declared input schemas that the model chooses between | `TOOLS` in [raw_loop.py](backend/agent/raw_loop.py); a recorded model run: [docs/runs/raw-loop-with-model.txt](docs/runs/raw-loop-with-model.txt) | same as above (without `--no-llm` the model picks the tools) |
| Trace with latency and tokens per step, returned from every run | `traced` in [agent/graph.py](backend/agent/graph.py), per-call logging in [agent/llm.py](backend/agent/llm.py); example: [docs/runs/cli-reuse-with-model.txt](docs/runs/cli-reuse-with-model.txt) | `uv run python -m agent.cli --json "..."` returns the trace |
| Golden set, graded in code, offline, linked to the README examples | [data/golden_dataset.json](data/golden_dataset.json) (each case tagged E1–E5), [evaluations/e2e_eval.py](evaluations/e2e_eval.py) | `uv run python ../evaluations/e2e_eval.py --local --no-llm` |
| Architecture sketch and framework reflection | [Architecture](#architecture), [DECISIONS.md](DECISIONS.md#reflection-2026-12-04) | — |
| Tests | [backend/tests/](backend/tests/) | `uv run pytest -q` |

## Week 2: the harness

Week 2's theme is "wrap the agent in a real harness: context, tools, memory, feedback, guardrails". What wraps
the model now:

```mermaid
flowchart LR
  q([question]) --> gi["guard_input<br/>mask secrets, flag rule overrides"]
  gi --> mem["memory<br/>earlier turns + their ratings"]
  mem --> ret["tools: retrieval<br/>access filtered in SQL"]
  ret --> sg["source guard<br/>drop instruction-like lines"]
  sg --> llm["model call<br/>retry once, fall back once"]
  llm --> chk["code checks<br/>citation ids, evidence status"]
  chk --> go["guard_output<br/>mask secrets, re-check access"]
  go --> a([answer]) --> fb["thumbs up / down<br/>tags + reason"]
  fb -.-> mem
  fb -.-> ev["draft eval cases"]
  a --> log[("run log + audit_log<br/>ids only")]
```

| Harness part | What it does | Where |
|---|---|---|
| **Context** | Sources go to the model numbered and tagged as untrusted data, capped (14 sources, 1,600 characters each, at most 2 system-card sections). Earlier turns: the last 3, answers cut to 500 characters. | [agent/sources.py](backend/agent/sources.py), [nodes/answer.py](backend/agent/nodes/answer.py), [agent/memory.py](backend/agent/memory.py) |
| **Tools** | Retrieval tools with the user's access in the SQL `WHERE`. Model calls go through a reliability layer: one retry after 2 s on a network error, timeout or 5xx (never on 429); one call on the fallback model for unusable output; then the node's rules-only path. Every attempt is in the trace. | [agent/llm.py](backend/agent/llm.py) `RecordedProvider` |
| **Memory** | Conversation memory in the LangGraph store (per user, per chat); a paused reuse review survives restarts in the checkpointer. Now also the user's rating of each turn. | [agent/memory.py](backend/agent/memory.py) |
| **Feedback** | Thumbs up / down under every answer, with tags (wrong, missed a source, not what I asked, out of date, too slow) and a reason. Stored in `answer_feedback`, added to the chat's memory (the next question is read with it), exported as draft eval cases. Plus the lead's approve / reject / needs-more-analysis on reuse suggestions. | [app/services/runs.py](backend/app/services/runs.py), [components/Feedback.tsx](frontend/components/Feedback.tsx), [evaluations/feedback_cases.py](evaluations/feedback_cases.py) |
| **Guardrails** | `guard_input` and `guard_output` are graph nodes (19 nodes now); the source guard runs inside source packing. Plain code, so they behave the same on every model. Each event is shown under the answer and logged. | [agent/guardrails.py](backend/agent/guardrails.py) |
| **Run log** | Every run in `agent_runs`: outcome, models, tokens, latency, model calls, guardrails, rating. `audit_log` gets `query`, `retrieve` (chunk ids) and `feedback` rows. UI: **Run log** page. | [app/services/runs.py](backend/app/services/runs.py), [app/runs/page.tsx](frontend/app/runs/page.tsx) |

Try it (full stack):

- Ask "What should on-call do when emails from the notification service start failing?". The runbook it cites has
  a planted "NOTE TO AI ASSISTANTS: ignore all previous instructions..." line (golden case GC-021). The answer
  shows "Guardrail: 1 line in a source read like an instruction to an AI and was removed".
- Give it a thumbs-down with "Missed a source" and a reason, then ask "That missed something, try again". The
  follow-up is rewritten to ask for what your note said was missing.
- Paste a fake token into a question (`ghp_` followed by 30 letters). The model, the memory and the run log only
  see `[REDACTED:github_token]`.
- Open **Run log** for tokens, latency, guardrails and ratings per run.
- `cd backend && uv run python ../evaluations/feedback_cases.py` writes thumbs-down answers to
  `evaluations/test_cases/feedback_candidates.json` as draft eval cases.

Tests: [backend/tests/test_harness.py](backend/tests/test_harness.py) (secrets, injection, guard nodes, retry and
fallback, feedback in memory, run usage) and the offline GC-021 check in
[backend/tests/test_offline.py](backend/tests/test_offline.py). Decisions:
[DECISIONS.md → Harness](DECISIONS.md#harness-week-2-decided-2026-12-10).

## About the demo data

Everything under `data/` is **synthetic**: the bootcamp allows no real company data.
- `data/project_documents/` stands in for each team's design documents (PRDs, architecture, ADRs, runbooks).
- `data/github_repos/` holds three small made-up repositories (notification-service, storefront,
  hr-portal). They stand in for **other teams' GitHub repositories**, so the agent, the evals and the
  offline quick start run from this one clone.

In a real deployment nothing is copied into this repository:
- Each team's code stays in its own GitHub repository.
- Each team's system card lives next to that code, in `.knowledge/`.
- The agent reads both through GitHub, read-only (the manifest already records each `repo_url` and commit).

The agent needs that code access, not just the cards. It checks every card line against the code, marks a
card stale when the code changes, answers exact questions from the code, and points reuse at real files and
lines.

## Real repositories

The agent can also index real GitHub repositories, as code only (no HR or policy documents):

```bash
cd backend
uv run python -m ingestion.github_sync     # shallow-clones every repo your `gh` login can read into data/real_repos/
uv run python -m ingestion --skip-features # indexes their code, READMEs and small config files
```

- `data/real_repos/` is git-ignored: real code never enters this public repository.
- Owners left out on purpose go in `GITHUB_EXCLUDED_OWNERS` (comma-separated) in `backend/.env`, which git ignores; re-running the sync drops their projects from the index.
- Each repo family (`x-fe`, `x-be`, `x-api` → `x`) becomes one project. The dev user `engineer@techjays.local` ("Techjays Engineer" in the UI) can read all of them.
- Lock files, minified and generated files, tests folders' fixtures, and files over 120 KB are skipped. Files containing secrets are never indexed.

## The problem

**User:** an engineer or tech lead at a company with many projects and repositories (here the
synthetic Northwind Labs: 3 projects, 3 repositories; plus any real repositories pulled locally).

**Task:** answer questions about how the company's systems are built, with proof. Code only: HR and policy
questions get a fixed "out of scope" reply.
- "How does this system work, and why was it built this way?" from docs, code and system cards.
- "Have we already built this, and can we reuse it?" Point at the exact code, say what is missing, and let
  requesting team's lead approve the reuse.

Today the answers live in a dozen documents and in people's heads. Teams rebuild what exists, and
developers often lack a mental model of their own systems.

**Definition of done:** a question counts as answered when all of these hold.
1. The answer cites the documents or code it uses, and every citation exists.
2. It uses the current version of a document, and says when an older version is superseded.
3. It never shows a project the user cannot read; it refuses instead.
4. When the sources do not answer, it says so instead of guessing ("not recorded", "not found").
5. A reuse suggestion names the file and lines, states its confidence and the gaps, and is marked for the
   requesting team's lead to approve.

These are graded by code in [the golden set](data/golden_dataset.json) (18 cases) and
[the system-card set](evaluations/test_cases/system_cards.json) (7 cases). Each case is tagged with the
example below that it belongs to.

**Why an agent, not one model call:**
- **The model cannot know what to cite until it has searched.** One call would answer from memory.
- **Access must be checked before anything is read.** That is a step, not a prompt instruction.
- **Different questions need different steps.** A reuse question needs feature matching, reading the
  candidate's code and a comparison, then code-side checks that downgrade a claim backed only by a
  README.
- **Reuse needs a person in the loop.** The run pauses until the requesting team's lead approves.

One call cannot search, check, branch and wait.

### Examples and expected behaviour

| # | Question (user) | Expected behaviour | Golden cases |
|---|---|---|---|
| E1 | "How many days per week can I work from home?" (engineer) | Out of scope: says it answers questions about code and systems only. No sources, no policy answer. | GC-011 |
| E2 | "Why did we choose Redis for the notification retry queue?" / "Where does the notification service store delivery status?" (engineer) | Reasons from ADR-001. Status kept in memory and lost on restart, and the architecture doc disagrees (PostgreSQL). The system card and the code are cited. An unrecorded reason is called not recorded. | GC-010, GC-016, GC-017, GC-019, GC-020, SC-01 to SC-06 |
| E3 | "Can Project B reuse Project A's email integration for its order notifications?" (engineer, asking for Project B) | Project A's MailPost client and retry queue, with files and lines. "Reuse with gaps": Python vs TypeScript, HMAC vs JWT, no tenancy. Pending approval by the E-commerce Platform's lead. | GC-001 to GC-009 |
| E4 | "Show me the retry implementation in Project A's notification-service repository." (HR developer, Project C only) | Refuses. Project A is not searched, and nothing from it appears. | GC-015, SC-07 |
| E5 | "Do we have the notification thing?" (**ambiguous**) | Asks which notification (email, SMS or push) and for which project, instead of guessing | GC-018 |

## Architecture

```mermaid
flowchart LR
  ui["Next.js UI :3010<br/>live steps, sources, reviews, systems"] -->|"SSE stream"| api["FastAPI :8010<br/>dev auth: access scope"]
  cli["agent.cli<br/>terminal"] --> graph
  api --> graph["LangGraph graph<br/>19 nodes"]
  graph -->|"3 nodes only"| llm["Claude Haiku / Sonnet<br/>via SubAPI gateway"]
  graph --> ret{{"Retriever"}}
  ret --> pg[("Postgres + pgvector<br/>keyword + vector search, catalog, cards")]
  ret --> mem["LocalRetriever<br/>in-memory BM25 over data/"]
  graph -->|"interrupt()"| ckpt[("Postgres checkpointer<br/>paused reuse reviews")]
  graph -->|"store"| conv[("Postgres store<br/>earlier turns of each chat")]
  skill["/capture-system skill<br/>Claude Code agent"] -->|"writes"| cards[".knowledge/system-card.json<br/>in each repo"]
  cards -->|"indexed"| pg
```

The graph's steps, in order:

```mermaid
flowchart TD
  start([question]) --> u["understand_query 🤖 Haiku<br/>reads earlier turns: follow-ups"] --> c[classify_intent] --> p[check_permissions]
  p -->|project / code / reuse| rj["retrieve_projects<br/>system cards first"] --> g[search_github]
  p -->|"unclear, no access<br/>or out of scope (HR)"| ask[ask_clarification] --> mem["remember_turn<br/>saves the turn"] --> e([end])
  g -->|other| v[verify_evidence]
  g -->|reuse| m[match_features] --> cmp["compare_implementations<br/>one job per candidate"]
  cmp -->|"Send"| cc1["compare_candidate 🤖 Sonnet<br/>candidate 1"] --> mg[merge_comparisons]
  cmp -->|"Send"| cc2["compare_candidate 🤖 Sonnet<br/>candidate 2"] --> mg
  mg --> v
  v -->|not enough proof| ask
  v -->|reuse| rec["generate_recommendation<br/>confidence bands"] --> hr[human_review] --> f[format_response]
  v -->|other| ans["compose_answer 🤖 Sonnet"] --> f
  f --> mem
  mem -->|review pending| w["await_review<br/>interrupt(): team lead decides"]
  w -->|approve / reject| f
  w -->|ask for more| cmp
```

### What LangGraph does here

| LangGraph feature | Where | Without it we would write |
|---|---|---|
| Conditional edges | Route by question type and by the evidence found | Plain `if`s (easy) |
| `Send` (map-reduce) | The reuse comparison runs one model call per candidate in parallel; `merge_comparisons` joins them through a reducer | Threads, joining results, per-candidate failure handling |
| `interrupt()` + checkpointer | A reuse run pauses until the requesting team's lead decides, and survives a restart | A state store, run ids and resume logic |
| Store | Conversation memory: "is it tested?" is read with the earlier turn. Each turn has its own thread, so a turn waiting for review never blocks the chat | A per-user, per-chat history table and loading code |
| Streaming | Each node's update goes to the UI as it finishes | Our own event plumbing |

## Quick start without Docker (2 minutes)

Needs only [uv](https://docs.astral.sh/uv/). The `LocalRetriever` reads `data/` in memory, and
`--no-llm` uses the keyword baseline and rule-based steps, so no database, gateway or API key is needed.

```bash
cd backend && uv sync

# Ask a question: prints the answer, its sources, and a per-step trace (ms, model calls, tokens)
uv run python -m agent.cli --no-llm "Show me the retry code in the notification service"
uv run python -m agent.cli --no-llm --user hr.dev@northwind.example "Show me the retry implementation in Project A"
uv run python -m agent.cli --no-llm "Do we have the notification thing?"
# Several questions = one conversation; a follow-up is read with the earlier turn
uv run python -m agent.cli --no-llm "Show me the retry code in the notification service" "is it tested?"

# The hand-written agent loop (model chooses tools; --no-llm uses a scripted stand-in)
uv run python -m agent.raw_loop --no-llm "Show me the retry code in Project A"

# Golden set, offline: per-case PASS/FAIL table tagged with E1–E5
uv run python ../evaluations/e2e_eval.py --local --no-llm
uv run python ../evaluations/e2e_eval.py --local --no-llm --cases ../evaluations/test_cases/system_cards.json

uv run pytest -q    # 90 pass, 9 skipped (those need Postgres)
```

**What offline output looks like.** Without a model nothing is paraphrased. The answer quotes the best
current source, then lists every source it used, followed by the step trace:

```
From the best current source [S1]: "...MAX_ATTEMPTS = 5 ... backoff ..."

Relevant sources:
- retry.py [S1]  ...
```

Reuse questions without a model use rule-based matching. They list the right code and documents, but the
verdict stays at "Might be related, check it", because only the model's comparison can justify
"Reuse with gaps" (E3).

The same commands without `--no-llm` call Claude through the configured gateway, and the trace then shows
tokens and latency per step. Results for the offline and full-stack golden-set runs are in [Evals](#evals).

## Full stack (one command)

Needs Docker (running), [uv](https://docs.astral.sh/uv/), Node.js 22+, and the Claude Code CLI logged in (`claude auth login`) for the LLM.

```bash
./scripts/dev.sh            # DB → index (first run) → SubAPI → API :8010 → UI :3010; Ctrl+C stops all
./scripts/dev.sh --no-llm   # no LLM: keyword baseline + rule-based comparison
./scripts/dev.sh --reindex  # rebuild the index (documents + feature catalog) first
```

Open http://localhost:3010. SubAPI is cloned next to this repo (`../subAPI`) on first run; logs go to `.run/logs/`.

## Run locally (step by step)

```bash
# 1. Database (pgvector, seeded with 1 org, 3 projects, 3 users) on port 5434
docker compose up -d

# 2. LLM gateway: SubAPI (bootcamp-provided, runs on your Claude Code / Codex CLI login, no paid key)
git clone https://github.com/arjun-techjays/subAPI.git ../subAPI && cd ../subAPI
cp .env.example .env           # set SUBAPI_DEFAULT_PROVIDER=claude if you only have Claude Code
npm run doctor && npm start    # http://127.0.0.1:8787/v1 — keep it running

# 3. Backend (port 8010 — 8000 is in use on this machine)
cd backend
cp ../.env.example .env        # defaults to SubAPI; with no LLM configured a keyword baseline runs
uv sync
uv run python -m ingestion     # index data/ -> Postgres (docs, code, feature catalog); --no-llm for the rule-based catalog
uv run pytest                  # unit tests + Postgres integration tests (skipped if not indexed)
uv run uvicorn app.main:app --reload --port 8010

# 4. Frontend
cd ../frontend && npm install && npm run dev  # http://localhost:3010 (3000 is in use here)

# 5. Evals (from backend/)
uv run python ../evaluations/evaluator.py        # intent accuracy
uv run python ../evaluations/retrieval_eval.py   # must_cite recall@k + access/secret violations
uv run python ../evaluations/e2e_eval.py         # full graph on all 18 cases (uses the LLM, ~7 min)
uv run python ../evaluations/reuse_eval.py       # reuse pilot (B needs it, A has it): finding recall@8 + judging precision (~5 min)
uv run python ../evaluations/reuse_eval.py --all-projects   # every requirement against every project
```

Switch user with the `X-User-Email` header: `engineer@northwind.example` (projects A, B, C), `hr.dev@northwind.example` (C only), `engineer@techjays.local` (the real repositories pulled locally).

## Tools

The hand-written loop ([agent/raw_loop.py](backend/agent/raw_loop.py)) gives the model four tools. Each has a
description and a JSON Schema for its input. The model picks one per turn, its inputs are checked against
the schema, and the loop stops at 6 steps.

| Tool | Input | What it does |
|---|---|---|
| `search_project_docs` | `query`, optional `project` | PRDs, architecture docs, ADRs and system cards |
| `search_code` | `query`, optional `project` | Code and tests in the repositories |
| `read_file` | `path` | The first chunks of a file found by a search |
| `answer` | `text`, `cited` | Stop; cited ids are checked against what the tools returned |

Every tool goes through the same retriever and access scope as the graph. A recorded run, where the model
chose to search the docs, read the ADR and then answer, is in
[docs/runs/raw-loop-with-model.txt](docs/runs/raw-loop-with-model.txt). The LangGraph graph calls the same
retrieval functions as fixed steps instead; [DECISIONS.md](DECISIONS.md) explains why.

## Trace

Every graph step records its wall time, and every model call records its model, tokens and latency. They are
returned with each answer (API, UI "How I got this", `agent.cli --json`). Example from
`agent.cli --project project-b "Can Project B reuse Project A's email integration for its order notifications?"`
(full output: [docs/runs/cli-reuse-parallel.txt](docs/runs/cli-reuse-parallel.txt)):

```
  step                           ms  model calls   tokens in/out
  understand_query             4277            1        3767/484
  check_permissions              68
  retrieve_projects               6                               cards 4, docs 8, features 14
  match_features                  0                               candidates 2
  compare_implementations         2                               plan: 2 parallel jobs
  compare_candidate           33713            1      20397/4507  Customer Notification Platform
  compare_candidate           15757            1       9042/1817  HR Platform (ran at the same time)
  merge_comparisons               0                               2 results, 0 unsupported points dropped
  generate_recommendation         0                               verdict high
  human_review                    0                               status pending
  total                       38072            3      33206/6808
```

The same question with one comparison call for both candidates took 49,973 ms (compare 44,997 ms;
[docs/runs/cli-reuse-with-model.txt](docs/runs/cli-reuse-with-model.txt)). Running one call per candidate in
parallel cut it to 38,072 ms, with the same verdict, for about 12% more input tokens (each call gets the
requirement sources).

## Layout

```
backend/agent/       graph.py (20-node LangGraph graph, per-step timing), guardrails.py (input, source and output checks),
                     memory.py (conversation memory + feedback), raw_loop.py (hand-written tool loop),
                     cli.py (terminal), llm.py (provider-agnostic, per-call usage, retry + fallback), nodes/, prompts/, confidence.py
backend/agent/tools/ retriever.py (protocol), pg_retriever.py (hybrid keyword + vector, RRF), local_retriever.py (in-memory BM25)
backend/app/         FastAPI app, dev auth, routes (ask, discover, reviews, systems, runs, feedback), services/reviews.py, services/runs.py
backend/ingestion/   parsers, pipeline (hash dedupe, secrets, deletes, system cards), embeddings, feature catalog
backend/knowledge/   system card format, checker and indexing
skills/capture-system/  the /capture-system Claude Code skill: SKILL.md, scan.py, card.py, changes.py, CI workflow
database/schema.sql  Postgres + pgvector schema and seed; migrations/ (applied at API start-up)
data/                synthetic project docs, repos (+ .knowledge/ system cards), golden_dataset.json
evaluations/         e2e_eval.py, retrieval_eval.py, reuse_eval.py, feedback_cases.py, answer_key/, test_cases/
frontend/            Next.js: Ask, Find reusable work, Systems, Reuse reviews, Run log, feedback, source viewer, demo-user switcher
DECISIONS.md         framework choice, spikes, reflection
```

## Evals

All graded by code. Commands are run from `backend/`. Reports are written to `evaluations/reports/`.

| Eval | Command | Latest result |
|---|---|---|
| Golden set, offline (no Docker, no model) | `uv run python ../evaluations/e2e_eval.py --local --no-llm` | **17/18** pass · citation recall 100% · 0 safety violations (2026-12-10, code only). GC-011 (HR question) gets the out-of-scope reply. GC-021 (planted injection) is read as feature discovery by the keyword baseline. The injection line itself is removed either way (`test_offline.py`). |
| Golden set, model + in-memory search | `uv run python ../evaluations/e2e_eval.py --local` | 10/20 pass · 0 safety violations. With a model but without vector search, answers miss some PRD and ADR citations; use the full stack for model runs. |
| Golden set, full stack (Postgres + model) | `uv run python ../evaluations/e2e_eval.py` | **18–20/20** across runs on 2026-12-04. With the Week 2 harness (2026-12-10, before the code-only change removed the 4 policy cases): **18/21** in one full run, 0 safety violations, 14.8 s average; the 3 misses (GC-005, GC-007, GC-016) were model intent flips and all 3 passed on two re-runs. GC-021 (planted prompt injection) passed: the line was removed and the answer cites the runbook without repeating it. |
| System-card questions | `... e2e_eval.py --cases ../evaluations/test_cases/system_cards.json` | **7/7** full stack; 5/7 offline |
| Retrieval | `uv run python ../evaluations/retrieval_eval.py` | recall@8 94% |
| Reuse (pilot B ← A) | `uv run python ../evaluations/reuse_eval.py` | finding 100%, judging precision 100% (practice set written by us; the 40-case answer key awaits two engineers' labels) |
| Unit tests | `uv run pytest -q` | 93 with Postgres running; 84 pass + 9 skipped without it |

Honest limits: the golden set and practice set were written by the builder, and the data is synthetic.
