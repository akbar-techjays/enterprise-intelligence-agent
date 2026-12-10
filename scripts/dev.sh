#!/usr/bin/env bash
# One command to run everything locally:
#   Postgres (Docker) -> index (first run) -> SubAPI LLM gateway -> API (8010) -> UI (3010)
# Ctrl+C stops what this script started. Services already running on their port are reused.
#
#   ./scripts/dev.sh              # start everything
#   ./scripts/dev.sh --reindex    # rebuild the index first (documents + feature catalog)
#   ./scripts/dev.sh --no-llm     # skip SubAPI; the agent runs on the keyword/rule baseline
#   SUBAPI_DIR=/path/to/subAPI ./scripts/dev.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SUBAPI_DIR="${SUBAPI_DIR:-$(cd "$ROOT/.." && pwd)/subAPI}"
SUBAPI_REPO="https://github.com/arjun-techjays/subAPI.git"
API_PORT=8010 UI_PORT=3010 LLM_PORT=8787
LOG_DIR="$ROOT/.run/logs"
REINDEX=0 NO_LLM=0
for arg in "$@"; do
  case "$arg" in
    --reindex) REINDEX=1 ;;
    --no-llm) NO_LLM=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
port_busy() { lsof -iTCP:"$1" -sTCP:LISTEN -n -P >/dev/null 2>&1; }
wait_for() { # url seconds name
  for _ in $(seq 1 "$2"); do curl -sf -o /dev/null "$1" && return 0; sleep 1; done
  die "$3 did not come up at $1 (see $LOG_DIR)"
}

PIDS=() PORTS=()
cleanup() {
  trap - EXIT INT TERM
  set +e
  if ((${#PIDS[@]})); then
    echo; bold "Stopping services started by this script…"
    for pid in "${PIDS[@]}"; do pkill -TERM -P "$pid" 2>/dev/null || true; kill "$pid" 2>/dev/null || true; done
    # dev servers spawn workers of their own; free the ports we opened
    for port in ${PORTS[@]+"${PORTS[@]}"}; do lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null | xargs kill 2>/dev/null || true; done
  fi
  exit 0
}
trap cleanup EXIT INT TERM
start() { # name port dir command...
  local name=$1 port=$2 dir=$3; shift 3
  PORTS+=("$port")
  (cd "$dir" && exec "$@") >"$LOG_DIR/$name.log" 2>&1 &
  PIDS+=($!)
}

mkdir -p "$LOG_DIR"

bold "1/6 Prerequisites"
command -v docker >/dev/null || die "Docker is required (Docker Desktop or colima)"
docker info >/dev/null 2>&1 || die "Docker is installed but not running — start Docker Desktop / colima"
command -v uv >/dev/null || die "uv is required: https://docs.astral.sh/uv/ (brew install uv)"
command -v node >/dev/null || die "Node.js 22+ is required"
node_major=$(node -p 'process.versions.node.split(".")[0]')
((node_major >= 22)) || die "Node.js 22+ is required (found $(node -v))"
ok "docker, uv, node $(node -v)"

bold "2/6 Database (Postgres + pgvector on :5434)"
(cd "$ROOT" && docker compose up -d --wait >/dev/null 2>&1) || (cd "$ROOT" && docker compose up -d >/dev/null)
for _ in $(seq 1 30); do docker exec eia-postgres pg_isready -U eia -d enterprise_intel >/dev/null 2>&1 && break; sleep 1; done
docker exec eia-postgres pg_isready -U eia -d enterprise_intel >/dev/null 2>&1 || die "Postgres is not ready"
# Columns added after the first schema version (no-op on a fresh database).
docker exec -e PGOPTIONS="-c client_min_messages=warning" eia-postgres psql -q -U eia -d enterprise_intel -c \
  "ALTER TABLE documents ADD COLUMN IF NOT EXISTS external_id TEXT; ALTER TABLE documents ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'; \
   ALTER TABLE features ADD COLUMN IF NOT EXISTS reuse_type TEXT CHECK (reuse_type IN ('import','copy','call_endpoint','call_service')); \
   ALTER TABLE features ADD COLUMN IF NOT EXISTS usage TEXT; \
   ALTER TABLE features ADD COLUMN IF NOT EXISTS dependencies TEXT[] NOT NULL DEFAULT '{}'; \
   ALTER TABLE features ADD COLUMN IF NOT EXISTS owner TEXT; \
   ALTER TABLE features ADD COLUMN IF NOT EXISTS location JSONB; \
   ALTER TABLE features ADD COLUMN IF NOT EXISTS unit TEXT CHECK (unit IN ('module','endpoint')); \
   ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS requested_project TEXT; \
   ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS review_project TEXT; \
   ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS review_status TEXT; \
   INSERT INTO users (id, organization_id, email, display_name, role) VALUES \
     ('00000000-0000-0000-0000-00000000e0a1', '00000000-0000-0000-0000-000000000001', 'notifications.lead@northwind.example', 'Notification Platform Lead', 'tech_lead'), \
     ('00000000-0000-0000-0000-00000000e0b1', '00000000-0000-0000-0000-000000000001', 'storefront.lead@northwind.example', 'Storefront Lead', 'tech_lead'), \
     ('00000000-0000-0000-0000-00000000e0c1', '00000000-0000-0000-0000-000000000001', 'hr.lead@northwind.example', 'HR Platform Lead', 'tech_lead') \
     ON CONFLICT (email) DO NOTHING; \
   INSERT INTO project_members (project_id, user_id, access) VALUES \
     ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-00000000e0a1', 'admin'), \
     ('00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-00000000e0b1', 'admin'), \
     ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-00000000e0c1', 'admin') \
     ON CONFLICT DO NOTHING;" >/dev/null
ok "Postgres ready"

bold "3/6 LLM gateway (SubAPI on :$LLM_PORT)"
LLM_ENV=()
if ((NO_LLM)); then
  LLM_ENV=(OPENAI_BASE_URL= LLM_PROVIDER=subapi)
  warn "--no-llm: keyword baseline + rule-based comparison"
elif curl -sf -o /dev/null "http://127.0.0.1:$LLM_PORT/health"; then
  ok "already running"
else
  if [[ ! -d "$SUBAPI_DIR" ]]; then
    git clone -q "$SUBAPI_REPO" "$SUBAPI_DIR" || die "Could not clone $SUBAPI_REPO"
    ok "cloned SubAPI to $SUBAPI_DIR"
  fi
  if [[ ! -f "$SUBAPI_DIR/.env" ]]; then
    cp "$SUBAPI_DIR/.env.example" "$SUBAPI_DIR/.env"
    command -v codex >/dev/null || sed -i.bak 's/^SUBAPI_DEFAULT_PROVIDER=codex/SUBAPI_DEFAULT_PROVIDER=claude/' "$SUBAPI_DIR/.env"
  fi
  # doctor exits non-zero when one of the two CLIs is missing; only the Claude login matters here
  doctor=$(cd "$SUBAPI_DIR" && node --env-file-if-exists=.env scripts/doctor.js 2>&1 || true)
  if command -v claude >/dev/null && grep -q "Authentication: claude" <<<"$doctor"; then
    start subapi "$LLM_PORT" "$SUBAPI_DIR" node --env-file-if-exists=.env src/index.js
    wait_for "http://127.0.0.1:$LLM_PORT/health" 20 "SubAPI"
    ok "started (logs: .run/logs/subapi.log)"
  else
    LLM_ENV=(OPENAI_BASE_URL= LLM_PROVIDER=subapi)
    warn "Claude Code CLI not installed or not logged in (run: claude auth login)."
    warn "Continuing without an LLM: keyword baseline + rule-based comparison."
  fi
fi

bold "4/6 Backend setup"
[[ -f "$ROOT/backend/.env" ]] || { cp "$ROOT/.env.example" "$ROOT/backend/.env"; ok "created backend/.env from .env.example"; }
(cd "$ROOT/backend" && uv sync -q) || die "uv sync failed"
ok "Python dependencies installed"
chunks=$(docker exec eia-postgres psql -tAq -U eia -d enterprise_intel -c "SELECT count(*) FROM document_chunks" 2>/dev/null || echo 0)
if ((REINDEX)) || [[ "$chunks" == "0" ]]; then
  echo "  indexing data/ (first run downloads the embedding model, ~1 min)…"
  (cd "$ROOT/backend" && env ${LLM_ENV[@]+"${LLM_ENV[@]}"} uv run python -m ingestion 2>&1 | grep -E "^(documents|feature catalog|  not indexed)" | sed 's/^/    /') \
    || die "Indexing failed — run: cd backend && uv run python -m ingestion"
  ok "index built"
else
  # Incremental: only new or changed files (and system cards) are re-indexed; unchanged ones are skipped.
  refresh=$(cd "$ROOT/backend" && uv run python -m ingestion --skip-features 2>&1 | grep -E "^documents" | sed 's/  (.*//') \
    || die "Refreshing the index failed — run: cd backend && uv run python -m ingestion"
  ok "index present ($chunks chunks), refreshed: ${refresh#documents: } — use --reindex to rebuild"
fi

bold "5/6 API (:$API_PORT)"
if port_busy "$API_PORT"; then
  curl -sf "http://localhost:$API_PORT/health" >/dev/null && ok "already running" || die "Port $API_PORT is used by something else"
else
  start api "$API_PORT" "$ROOT/backend" env ${LLM_ENV[@]+"${LLM_ENV[@]}"} uv run uvicorn app.main:app --port "$API_PORT" --reload
  wait_for "http://localhost:$API_PORT/health" 60 "API"
  ok "started (logs: .run/logs/api.log)"
fi

bold "6/6 UI (:$UI_PORT)"
if port_busy "$UI_PORT"; then
  ok "already running"
else
  # Install when node_modules is missing or older than the lockfile (e.g. after a pull that adds a package).
  if [[ ! -f "$ROOT/frontend/node_modules/.package-lock.json" || "$ROOT/frontend/package-lock.json" -nt "$ROOT/frontend/node_modules/.package-lock.json" ]]; then
    (cd "$ROOT/frontend" && npm install --silent) || die "npm install failed"
  fi
  start ui "$UI_PORT" "$ROOT/frontend" npm run dev
  wait_for "http://localhost:$UI_PORT" 90 "UI"
  ok "started (logs: .run/logs/ui.log)"
fi

health=$(curl -s "http://localhost:$API_PORT/health")
echo
bold "Ready → http://localhost:$UI_PORT"
echo "  API health: $health"
echo "  Try: Ask → 'Show me the retry code in the notification service'"
echo "       Find reusable work → example 'Order notifications (Project B)' → Find reusable work"
echo "       Switch user to 'HR Developer' and ask for Project A's retry code"
echo "  Tests: (cd backend && uv run pytest)   Evals: see README"
if ((${#PIDS[@]})); then
  echo "  Ctrl+C to stop."
  wait
fi
