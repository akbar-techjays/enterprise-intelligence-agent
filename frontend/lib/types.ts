export type Citation = {
  source_id?: string;
  source_type?: string;
  doc_type?: string;
  evidence_type?: string;
  title?: string;
  path: string;
  project?: string;
  section?: string;
  lines?: string;
  page?: number;
  version?: string;
  effective_date?: string;
  status?: string;
  superseded_by?: string;
  commit_sha?: string;
  repo_url?: string;
  path_in_repo?: string;
  chunk_id?: string;
  branch?: string;
  card_state?: "current" | "stale" | "broken";
  card_status?: "draft" | "reviewed";
};

export type Point = { point: string; source_ids: string[] } | string;

export type CapabilityEvidence = Record<string, { status: string; paths: string[] }>;

export type FeatureRecord = {
  name: string;
  unit: "module" | "endpoint" | null;
  reuse_type: "import" | "copy" | "call_endpoint" | "call_service" | null;
  usage: string | null;
  dependencies: string[];
  owner: string | null;
  status: string;
  capabilities: string[];
  location: Citation | null;
};

export type Confidence = { band: "high" | "related" | "none"; label: string; reasons: string[] };

export type Candidate = {
  project: string;
  feature: string | null;
  score: number;
  evidence_status: string;
  capability_evidence: CapabilityEvidence;
  features?: FeatureRecord[];
  recommendation: string;
  confidence?: Confidence;
  rationale?: string | null;
  guard_notes: string[];
  similarities: Point[];
  gaps: Point[];
  risks: Point[];
  compatibility_questions: string[];
  evidence: Citation[];
  next_steps: string[];
};

export type Recommendation = {
  requirement: string;
  requirement_summary?: string | null;
  verdict?: { band: Confidence["band"]; label: string; project: string | null };
  candidates: Candidate[];
};

export type TraceStep = { node: string; [k: string]: unknown };

export type Conflict = { topic: string; positions: string[]; source_ids: string[]; resolution: string };

export type AnswerDetails = {
  kind: "answer" | "recommendation" | "clarification" | "no_evidence" | "refusal";
  text: string;
  conflicts: Conflict[];
  open_questions: string[];
  searched: string[];
  denied_projects: string[];
  unresolved_projects: string[];
  understood_as?: string | null; // a follow-up question, rewritten with the earlier turns of the chat
};

export type AgentResponse = {
  intent: string;
  answer: string;
  clarification_required: boolean;
  review_status: string;
  citations: Citation[];
  recommendation: Recommendation | null;
  requested_project: string | null;
  errors: string[];
  latency_ms: number;
  details: AnswerDetails | null;
  trace: TraceStep[];
  review?: ReviewInfo | null;
  run_id?: string | null;
  guardrails?: GuardrailEvent[];
};

/** A guardrail that fired during a run (backend agent/guardrails.py). */
export type GuardrailEvent = { check: string; action: string; kinds?: string[]; lines?: number; count?: number; sources?: string[] };

export type FeedbackTag = "wrong" | "missing_source" | "not_relevant" | "outdated" | "too_slow";
export type Feedback = { rating: "up" | "down"; tags: FeedbackTag[]; reason: string | null };

export type RunItem = {
  run_id: string;
  query: string;
  intent: string | null;
  status: string;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  llm_calls: number;
  recovered_calls: number;
  logged: boolean;
  guardrails: GuardrailEvent[];
  created_at: string;
  feedback: Feedback | null;
};

export type RunList = {
  items: RunItem[];
  totals: { runs: number; avg_latency_ms: number; input_tokens: number; output_tokens: number; guardrail_events: number;
            recovered_calls: number; rated: number; thumbs_up: number; thumbs_down: number };
};

export type ReviewStatus = "not_requested" | "pending" | "approved" | "rejected" | "deciding" | "not_required";
export type ReviewDecisionKind = "approved" | "rejected" | "needs_more_analysis";

export type ReviewInfo = {
  run_id: string;
  status: ReviewStatus;
  project: string;
  owners: { name: string; email: string }[];
  requester: string;
  requested_project: string | null;
  can_review: boolean;
  can_request: boolean;
  requestable: { id: string; name: string; leads: string[] }[];
  history: { decision: ReviewDecisionKind; reason: string | null; reviewer: string; at: string }[];
  created_at: string;
};

export type ReviewListItem = {
  run_id: string;
  requirement: string;
  status: ReviewStatus;
  review_project: string;
  requested_project: string | null;
  verdict: string | null;
  requester: string;
  mine: boolean;
  to_review: boolean;
  created_at: string;
};

export type ReviewList = { owned_projects: string[]; items: ReviewListItem[] };

export type CardSource = "code" | "doc" | "developer" | "not_recorded";
export type CardEvidence = { path: string; lines: string; quote: string };
export type CardClaim = { text: string; source: CardSource; evidence?: CardEvidence[]; by?: string | null };
export type CardState = "current" | "stale" | "broken";
export type Coverage = Record<CardSource, number>;

export type SystemCardData = {
  source: { commit_sha: string | null; generated_at: string; generator: string; status: "draft" | "reviewed"; reviewed_by?: string | null; reviewed_at?: string | null };
  system: { name: string; repo: string; project_id: string; owner?: string | null; summary: CardClaim; consumers?: CardClaim[] };
  components: { name: string; responsibility: CardClaim }[];
  runtime?: { name: string; what: CardClaim }[];
  flows: { name: string; steps: { step: CardClaim }[] }[];
  diagrams?: { title: string; source: string; derived_from?: CardEvidence[] }[];
  stack: { tech: string; used_for: CardClaim; why: CardClaim }[];
  decisions: { title: string; problem: CardClaim; options?: string[]; choice: CardClaim; why: CardClaim; consequences?: CardClaim[]; status?: string }[];
  configuration?: { name: string; value?: string | null; meaning: CardClaim }[];
  limits?: CardClaim[];
  security?: CardClaim[];
  drift?: { topic: string; docs_say: CardClaim; code_says: CardClaim; impact: string }[];
  reusable_pieces?: { name: string; unit: string; reuse_type: string; usage: string; location: CardEvidence }[];
  open_questions?: string[];
  not_covered?: string[];
};

export type SystemSummary = {
  project: string;
  project_name: string;
  name: string;
  repo: string;
  summary: string;
  state: CardState;
  status: "draft" | "reviewed";
  generated_at: string;
  coverage: Coverage;
  drift: number;
  open_questions: number;
  diagrams: number;
};

export type SystemDetail = {
  project: string;
  project_name: string;
  state: CardState;
  problems: string[];
  indexed_at: string | null;
  coverage: Coverage;
  card: SystemCardData;
};

export type Project = { id: string; name: string; domain: string; description?: string };
export type DevUser = { email: string; role: string; name?: string | null; projects?: string[] };

export type StepEvent = { node: string; info: Record<string, unknown>; elapsed_ms: number };
export type Health = { status: string; llm_provider: string; llm_model: string; llm_configured: boolean; index_ready: boolean };

export type ChunkView = {
  content: string;
  section?: string;
  start_line?: number;
  end_line?: number;
  path: string;
  title: string;
  doc_type: string;
  version?: string;
  effective_date?: string;
  status: string;
  commit_sha?: string;
  repo_url?: string;
  web_url?: string;
  project?: string;
};
