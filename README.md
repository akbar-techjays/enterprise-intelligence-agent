# Enterprise Intelligence & Knowledge Reuse Agent

LangGraph agent that answers policy questions and finds reusable features across projects, with evidence-backed citations and human review. Rise Up AI Bootcamp, Dec 2026. All data is synthetic.

- Plan: [docs/PLAN.md](docs/PLAN.md)
- Dataset and trap index: [data/README.md](data/README.md)
- Demo script: [docs/DEMO.md](docs/DEMO.md)

## Quick start (one command)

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
backend/agent/      graph.py, state.py, llm.py (provider-agnostic), nodes/, prompts/, tools/retriever.py + pg_retriever.py (hybrid FTS + vector, RRF)
backend/app/        FastAPI app, dev auth, routes
backend/ingestion/  parsers (md/pdf/docx/code), pipeline (hash dedupe, secrets, deletes), embeddings, feature catalog
database/schema.sql Postgres + pgvector schema and seed
data/               synthetic policies, project docs, repos, golden_dataset.json
evaluations/        evaluator.py, reports/
frontend/           Next.js + TypeScript + Tailwind: Ask (/, chat with live progress), Find reusable work (/discover), source viewer, demo-user switcher
```
