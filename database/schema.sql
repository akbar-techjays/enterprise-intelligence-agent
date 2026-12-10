-- Enterprise Intelligence & Knowledge Reuse Agent — Week 1 schema
-- Every content-bearing row carries organization_id so retrieval can be
-- filtered by tenant + project BEFORE anything reaches the LLM.
-- Embedding dimension (384) matches BAAI/bge-small-en-v1.5; change both together.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------- Tenancy & identity ----------
CREATE TABLE organizations (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        TEXT NOT NULL UNIQUE,
    settings    JSONB NOT NULL DEFAULT '{}',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE users (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL REFERENCES organizations(id),
    email            TEXT NOT NULL UNIQUE,
    display_name     TEXT,
    role             TEXT NOT NULL CHECK (role IN
                     ('employee','engineer','tech_lead','project_manager','knowledge_admin','org_admin')),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE projects (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL REFERENCES organizations(id),
    slug             TEXT NOT NULL,                 -- e.g. 'project-a'
    name             TEXT NOT NULL,
    domain           TEXT,
    description      TEXT,
    status           TEXT NOT NULL DEFAULT 'active',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (organization_id, slug)
);

-- Project-level authorization (explicit grants; policies are org-wide)
CREATE TABLE project_members (
    project_id  UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    access      TEXT NOT NULL DEFAULT 'read' CHECK (access IN ('read','write','admin')),
    PRIMARY KEY (project_id, user_id)
);

-- ---------- Sources ----------
CREATE TABLE knowledge_sources (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL REFERENCES organizations(id),
    type             TEXT NOT NULL CHECK (type IN ('policy','project_document','github')),
    name             TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending','indexing','indexed','failed','stale')),
    last_indexed_at  TIMESTAMPTZ,
    error            TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE repositories (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL REFERENCES organizations(id),
    project_id       UUID REFERENCES projects(id),
    source_id        UUID REFERENCES knowledge_sources(id),
    name             TEXT NOT NULL,
    repo_url         TEXT NOT NULL,
    default_branch   TEXT NOT NULL DEFAULT 'main',
    indexed_commit   TEXT,
    language         TEXT,
    last_indexed_at  TIMESTAMPTZ,
    UNIQUE (organization_id, repo_url)
);

CREATE TABLE documents (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL REFERENCES organizations(id),
    project_id       UUID REFERENCES projects(id),          -- NULL = org-wide (policies)
    source_id        UUID REFERENCES knowledge_sources(id),
    repository_id    UUID REFERENCES repositories(id),      -- set for code/README files
    doc_type         TEXT NOT NULL,   -- policy|prd|architecture|adr|requirement|readme|code|test|api_spec|release_notes
    title            TEXT NOT NULL,
    path             TEXT NOT NULL,   -- storage path or repo file path
    version          TEXT,
    effective_date   DATE,
    owner            TEXT,
    classification   TEXT NOT NULL DEFAULT 'internal',
    status           TEXT NOT NULL DEFAULT 'current' CHECK (status IN ('current','superseded','draft','deleted')),
    supersedes_id    UUID REFERENCES documents(id),
    commit_sha       TEXT,
    content_hash     TEXT NOT NULL,
    external_id      TEXT,            -- doc_id from front matter, e.g. POL-WFH-002
    metadata         JSONB NOT NULL DEFAULT '{}',
    indexed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (organization_id, path, content_hash)
);

CREATE TABLE document_chunks (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL REFERENCES organizations(id),
    project_id       UUID REFERENCES projects(id),
    document_id      UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index      INT NOT NULL,
    section          TEXT,            -- heading path, e.g. "Leave Policy > Annual leave"
    start_line       INT,
    end_line         INT,
    page             INT,
    content          TEXT NOT NULL,
    embedding        VECTOR(384),
    tsv              TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    metadata         JSONB NOT NULL DEFAULT '{}',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_chunks_scope ON document_chunks (organization_id, project_id);
CREATE INDEX idx_chunks_tsv   ON document_chunks USING GIN (tsv);
CREATE INDEX idx_chunks_vec   ON document_chunks USING hnsw (embedding vector_cosine_ops);

-- ---------- Feature catalog & graph ----------
CREATE TABLE features (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id        UUID NOT NULL REFERENCES organizations(id),
    project_id             UUID NOT NULL REFERENCES projects(id),
    name                   TEXT NOT NULL,
    description            TEXT,
    category               TEXT,       -- notification, auth, checkout, workflow...
    capabilities           TEXT[] NOT NULL DEFAULT '{}',   -- email, sms, retry, tracking...
    tech_stack             TEXT[] NOT NULL DEFAULT '{}',
    -- Feature record (week-1 decision 2): how to reuse it and exactly where it lives
    unit                   TEXT CHECK (unit IN ('module','endpoint')),
                                       -- decision 1, from the verified location; NULL = no location
    reuse_type             TEXT CHECK (reuse_type IN ('import','copy','call_endpoint','call_service')),
                                       -- NULL = the proposed type did not match the code; call_service is phase 2
    usage                  TEXT,       -- e.g. "schedule_retry(r, job)" or "POST /v1/notifications"
    dependencies           TEXT[] NOT NULL DEFAULT '{}',   -- only names found in the project's code/config
    owner                  TEXT,       -- owning project/team
    location               JSONB,      -- {document_id, path, symbol, start_line, end_line, commit_sha, repository_id};
                                       -- NULL unless the entry point resolved to real lines
    implementation_status  TEXT NOT NULL DEFAULT 'candidate' CHECK (implementation_status IN
                           ('candidate','documented_only','implementation_found','tests_found','production_verified')),
    embedding              VECTOR(384),
    created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (project_id, name)
);

CREATE TABLE feature_evidence (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    feature_id           UUID NOT NULL REFERENCES features(id) ON DELETE CASCADE,
    document_id          UUID REFERENCES documents(id),
    repository_id        UUID REFERENCES repositories(id),
    path                 TEXT NOT NULL,
    commit_sha           TEXT,
    branch               TEXT,
    start_line           INT,
    end_line             INT,
    evidence_type        TEXT NOT NULL CHECK (evidence_type IN
                         ('documentation','implementation','test','dependency','decision')),
    verification_status  TEXT NOT NULL DEFAULT 'pending' CHECK (verification_status IN ('pending','verified','stale','rejected')),
    retrieved_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE feature_relationships (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_feature_id  UUID NOT NULL REFERENCES features(id) ON DELETE CASCADE,
    target_feature_id  UUID NOT NULL REFERENCES features(id) ON DELETE CASCADE,
    relationship_type  TEXT NOT NULL CHECK (relationship_type IN
                       ('SIMILAR_TO','IMPLEMENTED_IN','DEPENDS_ON','REUSES','SUPERSEDES','CONFLICTS_WITH')),
    confidence         FLOAT,
    evidence           JSONB NOT NULL DEFAULT '{}',
    UNIQUE (source_feature_id, target_feature_id, relationship_type)
);

-- ---------- Agent runs, review, audit ----------
CREATE TABLE agent_threads (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id),
    thread_id   TEXT NOT NULL UNIQUE,        -- LangGraph checkpoint thread id (Week 2)
    title       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE agent_runs (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id      UUID REFERENCES agent_threads(id),
    user_id        UUID NOT NULL REFERENCES users(id),
    query          TEXT NOT NULL,
    intent         TEXT,
    status         TEXT NOT NULL DEFAULT 'running'
                   CHECK (status IN ('running','completed','needs_clarification','awaiting_review','failed')),
    model          TEXT,
    input_tokens   INT,
    output_tokens  INT,
    latency_ms     INT,
    result         JSONB,
    requested_project TEXT,                -- project the requester works on
    review_project TEXT,                   -- project whose code would be reused; its owners review
    review_status  TEXT,                   -- pending | approved | rejected | not_required
    conversation_id TEXT,                  -- the chat the run belongs to (memory store namespace)
    llm_calls      INT,
    guardrails     JSONB NOT NULL DEFAULT '[]',  -- guardrail events of the run (agent/guardrails.py)
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX agent_runs_user_created ON agent_runs (user_id, created_at DESC);

-- A user's rating of an answer (thumbs up / down, tags, reason). Down-votes feed the chat's memory and
-- become draft eval cases (evaluations/feedback_cases.py).
CREATE TABLE answer_feedback (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id      UUID NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
    user_id     UUID NOT NULL REFERENCES users(id),
    rating      TEXT NOT NULL CHECK (rating IN ('up', 'down')),
    tags        TEXT[] NOT NULL DEFAULT '{}',
    reason      TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, user_id)
);

CREATE TABLE approvals (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id       UUID NOT NULL REFERENCES agent_runs(id),
    reviewer_id  UUID NOT NULL REFERENCES users(id),
    decision     TEXT NOT NULL CHECK (decision IN ('approved','rejected','needs_more_analysis')),
    reason       TEXT,
    comments     TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE audit_log (
    id               BIGSERIAL PRIMARY KEY,
    organization_id  UUID NOT NULL,
    user_id          UUID,
    action           TEXT NOT NULL,       -- query, retrieve, upload, index, approve...
    resource         TEXT,
    detail           JSONB NOT NULL DEFAULT '{}',   -- ids only, never document content
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ---------- Evaluation ----------
CREATE TABLE evaluation_cases (
    id               TEXT PRIMARY KEY,     -- GC-001
    category         TEXT NOT NULL,
    input            JSONB NOT NULL,
    expected_output  JSONB NOT NULL
);

CREATE TABLE evaluation_results (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id     TEXT NOT NULL REFERENCES evaluation_cases(id),
    run_id      UUID REFERENCES agent_runs(id),
    model       TEXT NOT NULL,
    scores      JSONB NOT NULL,
    passed      BOOLEAN NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ---------- Seed: one synthetic org, three projects, three users ----------
INSERT INTO organizations (id, name) VALUES
  ('00000000-0000-0000-0000-000000000001', 'Northwind Labs (synthetic)');

INSERT INTO projects (id, organization_id, slug, name, domain, description) VALUES
  ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-000000000001', 'project-a',
   'Customer Notification Platform', 'Customer Platform', 'Auth, email/SMS notifications, retries, templates, delivery tracking'),
  ('00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-000000000001', 'project-b',
   'E-commerce Platform', 'E-commerce', 'Auth, checkout; new notification requirement'),
  ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-000000000001', 'project-c',
   'HR Platform', 'HR', 'Employee onboarding, email, approval workflow');

INSERT INTO users (id, organization_id, email, display_name, role) VALUES
  ('00000000-0000-0000-0000-00000000e001', '00000000-0000-0000-0000-000000000001', 'engineer@northwind.example', 'Sample Engineer', 'engineer'),
  ('00000000-0000-0000-0000-00000000e002', '00000000-0000-0000-0000-000000000001', 'hr.dev@northwind.example',  'HR Developer',    'engineer'),
  ('00000000-0000-0000-0000-00000000e003', '00000000-0000-0000-0000-000000000001', 'employee@northwind.example','Sample Employee', 'employee'),
  -- Project owners (admin on their project): they review reuse of their project's code
  ('00000000-0000-0000-0000-00000000e0a1', '00000000-0000-0000-0000-000000000001', 'notifications.lead@northwind.example', 'Notification Platform Lead', 'tech_lead'),
  ('00000000-0000-0000-0000-00000000e0b1', '00000000-0000-0000-0000-000000000001', 'storefront.lead@northwind.example',    'Storefront Lead',            'tech_lead'),
  ('00000000-0000-0000-0000-00000000e0c1', '00000000-0000-0000-0000-000000000001', 'hr.lead@northwind.example',            'HR Platform Lead',           'tech_lead');

-- engineer: A + B + C; hr.dev: C only (unauthorized-access test); employee: no projects (policies only)
INSERT INTO project_members (project_id, user_id) VALUES
  ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-00000000e001'),
  ('00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-00000000e001'),
  ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-00000000e001'),
  ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-00000000e002');

-- Owners: access 'admin' on the project they own
INSERT INTO project_members (project_id, user_id, access) VALUES
  ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-00000000e0a1', 'admin'),
  ('00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-00000000e0b1', 'admin'),
  ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-00000000e0c1', 'admin');
