# Enterprise Intelligence & Knowledge Reuse Agent

LangGraph agent that answers policy questions and finds reusable features across projects, with evidence-backed citations and human review. Rise Up AI Bootcamp, Dec 2026. All data is synthetic.

- Plan: [docs/PLAN.md](docs/PLAN.md)
- Dataset and trap index: [data/README.md](data/README.md)
- Demo script: [docs/DEMO.md](docs/DEMO.md)
- Framework decision, spikes and reflection: [DECISIONS.md](DECISIONS.md)
- System cards (how each system is built and why): [docs/system-card/SPEC.md](docs/system-card/SPEC.md)

## About the demo data

Everything under `data/` is **synthetic**: the bootcamp allows no real company data.
- `data/policies/` and `data/project_documents/` stand in for a company's documents.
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

## The problem

**User:** an engineer, tech lead or employee at a company with many projects and repositories (here the
synthetic Northwind Labs: company policies, 3 projects, 3 repositories).

**Task:** answer questions about how the company and its systems work, with proof:
- "What is the rule?" from policies.
- "How does this system work, and why was it built this way?" from docs, code and system cards.
- "Have we already built this, and can we reuse it?" Point at the exact code, say what is missing, and let
  requesting team's lead approve the reuse.

Today the answers live in a dozen documents and in people's heads. Teams rebuild what exists, and
developers often lack a mental model of their own systems.

**Definition of done:** a question counts as answered when all of these hold.
1. The answer cites the documents or code it uses, and every citation exists.
2. It uses the current version of a policy, and says when an older version is superseded.
3. It never shows a project the user cannot read; it refuses instead.
4. When the sources do not answer, it says so instead of guessing ("not recorded", "not found").
5. A reuse suggestion names the file and lines, states its confidence and the gaps, and is marked for the
   requesting team's lead to approve.

These are graded by code in [the golden set](data/golden_dataset.json) (20 cases) and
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
| E1 | "How many days per week can I work from home?" (engineer) | 3 days, from WFH Policy v2.0, effective 2026-03-01; v1 (2 days) named as superseded | GC-011 to GC-014 |
| E2 | "Why did we choose Redis for the notification retry queue?" / "Where does the notification service store delivery status?" (engineer) | Reasons from ADR-001. Status kept in memory and lost on restart, and the architecture doc disagrees (PostgreSQL). The system card and the code are cited. An unrecorded reason is called not recorded. | GC-010, GC-016, GC-017, GC-019, GC-020, SC-01 to SC-06 |
| E3 | "Can Project B reuse Project A's email integration for its order notifications?" (engineer, asking for Project B) | Project A's MailPost client and retry queue, with files and lines. "Reuse with gaps": Python vs TypeScript, HMAC vs JWT, no tenancy. Pending approval by the E-commerce Platform's lead. | GC-001 to GC-009 |
| E4 | "Show me the retry implementation in Project A's notification-service repository." (HR developer, Project C only) | Refuses. Project A is not searched, and nothing from it appears. | GC-015, SC-07 |
| E5 | "Do we have the notification thing?" (**ambiguous**) | Asks which notification (email, SMS or push) and for which project, instead of guessing | GC-018 |

## Architecture

```mermaid
flowchart LR
  ui["Next.js UI :3010<br/>live steps, sources, reviews, systems"] -->|"SSE stream"| api["FastAPI :8010<br/>dev auth: access scope"]
  cli["agent.cli<br/>terminal"] --> graph
  api --> graph["LangGraph graph<br/>15 nodes"]
  graph -->|"3 nodes only"| llm["Claude Haiku / Sonnet<br/>via SubAPI gateway"]
  graph --> ret{{"Retriever"}}
  ret --> pg[("Postgres + pgvector<br/>keyword + vector search, catalog, cards")]
  ret --> mem["LocalRetriever<br/>in-memory BM25 over data/"]
  graph -->|"interrupt()"| ckpt[("Postgres checkpointer<br/>paused reuse reviews")]
  skill["/capture-system skill<br/>Claude Code agent"] -->|"writes"| cards[".knowledge/system-card.json<br/>in each repo"]
  cards -->|"indexed"| pg
```

The graph's steps, in order:

```mermaid
flowchart TD
  start([question]) --> u["understand_query 🤖 Haiku"] --> c[classify_intent] --> p[check_permissions]
  p -->|policy| rp[retrieve_policies] --> v[verify_evidence]
  p -->|project / code / reuse| rj["retrieve_projects<br/>system cards first"] --> g[search_github]
  p -->|unclear or no access| ask[ask_clarification] --> e([end])
  g -->|other| v
  g -->|reuse| m[match_features] --> cmp["compare_implementations 🤖 Sonnet"] --> v
  v -->|not enough proof| ask
  v -->|reuse| rec["generate_recommendation<br/>confidence bands"] --> hr[human_review] --> f[format_response]
  v -->|other| ans["compose_answer 🤖 Sonnet"] --> f
  f -->|review pending| w["await_review<br/>interrupt(): team lead decides"]
  w -->|approve / reject| f
  w -->|ask for more| cmp
  f --> e
```

## Quick start without Docker (2 minutes)

Needs only [uv](https://docs.astral.sh/uv/). The `LocalRetriever` reads `data/` in memory, and
`--no-llm` uses the keyword baseline and rule-based steps, so no database, gateway or API key is needed.

```bash
cd backend && uv sync

# Ask a question: prints the answer, its sources, and a per-step trace (ms, model calls, tokens)
uv run python -m agent.cli --no-llm "How many days per week can I work from home?"
uv run python -m agent.cli --no-llm --user hr.dev@northwind.example "Show me the retry implementation in Project A"
uv run python -m agent.cli --no-llm "Do we have the notification thing?"

# The hand-written agent loop (model chooses tools; --no-llm uses a scripted stand-in)
uv run python -m agent.raw_loop --no-llm "Show me the retry code in Project A"

# Golden set, offline: per-case PASS/FAIL table tagged with E1–E5
uv run python ../evaluations/e2e_eval.py --local --no-llm
uv run python ../evaluations/e2e_eval.py --local --no-llm --cases ../evaluations/test_cases/system_cards.json

uv run pytest -q    # 84 unit tests, no services needed
```

The same commands without `--no-llm` call Claude through the configured gateway, and the trace then shows
tokens and latency per step. The offline mode is a floor, not the product. The no-model keyword baseline
passes 10 of 20 golden cases (intent accuracy 95%, 0 safety violations); the full stack with the model and
Postgres vector search passes 19–20 of 20. Details are in [Evals](#evals).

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
uv run python ../evaluations/e2e_eval.py         # full graph on all 20 cases (uses the LLM, ~7 min)
uv run python ../evaluations/reuse_eval.py       # reuse pilot (B needs it, A has it): finding recall@8 + judging precision (~5 min)
uv run python ../evaluations/reuse_eval.py --all-projects   # every requirement against every project
```

Switch user with the `X-User-Email` header: `engineer@northwind.example` (projects A, B, C), `hr.dev@northwind.example` (C only), `employee@northwind.example` (policies only).

## Layout

```
backend/agent/       graph.py (15-node LangGraph graph, per-step timing), raw_loop.py (hand-written tool loop),
                     cli.py (terminal), llm.py (provider-agnostic, per-call usage), nodes/, prompts/, confidence.py
backend/agent/tools/ retriever.py (protocol), pg_retriever.py (hybrid keyword + vector, RRF), local_retriever.py (in-memory BM25)
backend/app/         FastAPI app, dev auth, routes (ask, discover, reviews, systems), services/reviews.py
backend/ingestion/   parsers, pipeline (hash dedupe, secrets, deletes, system cards), embeddings, feature catalog
backend/knowledge/   system card format, checker and indexing
skills/capture-system/  the /capture-system Claude Code skill: SKILL.md, scan.py, card.py, changes.py, CI workflow
database/schema.sql  Postgres + pgvector schema and seed
data/                synthetic policies, project docs, repos (+ .knowledge/ system cards), golden_dataset.json
evaluations/         e2e_eval.py, retrieval_eval.py, reuse_eval.py, answer_key/, test_cases/
frontend/            Next.js: Ask, Find reusable work, Systems, Reuse reviews, source viewer, demo-user switcher
DECISIONS.md         framework choice, spikes, reflection
```

## Evals

All graded by code. Commands are run from `backend/`. Reports are written to `evaluations/reports/`.

| Eval | Command | Latest result |
|---|---|---|
| Golden set, offline (no Docker, no model) | `uv run python ../evaluations/e2e_eval.py --local --no-llm` | 10/20 pass · intent 95% · citation recall 64% · 0 safety violations |
| Golden set, model + in-memory search | `uv run python ../evaluations/e2e_eval.py --local` | 10/20 pass · intent 95% · citation recall 74% · 0 safety violations. Keyword search alone misses some PRD and ADR citations that vector search finds. |
| Golden set, full stack (Postgres + model) | `uv run python ../evaluations/e2e_eval.py` | 19–20/20 pass across runs. GC-007's intent flips between reuse and discovery; gateway timeouts are retried. |
| System-card questions | `... e2e_eval.py --cases ../evaluations/test_cases/system_cards.json` | 7/7 (full stack); 5/7 offline |
| Retrieval | `uv run python ../evaluations/retrieval_eval.py` | recall@8 94% |
| Reuse (pilot B ← A) | `uv run python ../evaluations/reuse_eval.py` | finding 100%, judging precision 100% (practice set written by us; the 40-case answer key awaits two engineers' labels) |
| Unit tests | `uv run pytest -q` | 84 pass |

Honest limits: the golden set and practice set were written by the builder, and the data is synthetic.
