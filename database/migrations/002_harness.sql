-- Week 2 harness: every run is logged with its cost and guardrail events, and users can rate answers.
-- Idempotent: the API applies it at start-up (app/services/runs.py, ensure_schema), and a fresh database gets
-- the same columns from schema.sql.

ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS conversation_id TEXT;
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS llm_calls INT;
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS guardrails JSONB NOT NULL DEFAULT '[]';
CREATE INDEX IF NOT EXISTS agent_runs_user_created ON agent_runs (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS answer_feedback (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id      UUID NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
    user_id     UUID NOT NULL REFERENCES users(id),
    rating      TEXT NOT NULL CHECK (rating IN ('up', 'down')),
    tags        TEXT[] NOT NULL DEFAULT '{}',   -- wrong, missing_source, not_relevant, outdated, too_slow
    reason      TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, user_id)
);
