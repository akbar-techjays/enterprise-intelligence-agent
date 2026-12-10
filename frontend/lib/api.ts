import type {
  AgentResponse,
  ChunkView,
  DevUser,
  Feedback,
  Health,
  Project,
  ReviewDecisionKind,
  ReviewList,
  RunList,
  StepEvent,
  SystemDetail,
  SystemSummary,
} from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8010";
const UNREACHABLE = `Can't reach the agent API at ${API_URL}. Start everything with ./scripts/dev.sh and try again.`;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request(path: string, user: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", "X-User-Email": user, ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(res.status, detail);
  }
  return res;
}

async function call<T>(path: string, user: string, init?: RequestInit): Promise<T> {
  return (await request(path, user, init)).json() as Promise<T>;
}

/** POST that streams server-sent events: `step` per agent node, then `result` or `error`. */
async function stream(
  path: string,
  user: string,
  body: unknown,
  onStep: (s: StepEvent) => void,
  signal?: AbortSignal,
): Promise<AgentResponse> {
  const res = await request(path, user, { method: "POST", body: JSON.stringify(body), signal });
  if (!res.body) throw new ApiError(0, "Streaming is not supported by this browser.");
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const event = /^event: (.*)$/m.exec(block)?.[1];
      const data = /^data: (.*)$/m.exec(block)?.[1];
      if (!event || !data) continue;
      const payload = JSON.parse(data);
      if (event === "step") onStep(payload as StepEvent);
      else if (event === "result") return payload as AgentResponse;
      else if (event === "error") throw new ApiError(500, `The agent hit an error: ${payload.message}`);
    }
  }
  throw new ApiError(0, "The connection closed before the agent finished. Try again.");
}

export const api = {
  health: () => call<Health>("/health", ""),
  users: () => call<DevUser[]>("/api/v1/users", ""),
  projects: (user: string) => call<Project[]>("/api/v1/projects", user),
  ask: (
    user: string,
    query: string,
    projectId: string | undefined,
    onStep: (s: StepEvent) => void,
    signal?: AbortSignal,
    conversationId?: string,
  ) =>
    stream("/api/v1/assistant/stream", user, { query, project_id: projectId || null, conversation_id: conversationId ?? null }, onStep, signal),
  discover: (user: string, projectId: string, requirement: string, onStep: (s: StepEvent) => void, signal?: AbortSignal) =>
    stream("/api/v1/features/discover/stream", user, { project_id: projectId, requirement }, onStep, signal),
  chunk: (user: string, chunkId: string) => call<ChunkView>(`/api/v1/chunks/${chunkId}`, user),
  reviews: (user: string) => call<ReviewList>("/api/v1/reviews", user),
  graph: (user: string) => call<AgentGraph>("/api/v1/graph", user),
  systems: (user: string) => call<SystemSummary[]>("/api/v1/systems", user),
  system: (user: string, project: string) => call<SystemDetail>(`/api/v1/systems/${project}`, user),
  review: (user: string, runId: string) => call<AgentResponse>(`/api/v1/reviews/${runId}`, user),
  requestReview: (user: string, runId: string, project: string) =>
    call<AgentResponse>(`/api/v1/reviews/${runId}/request`, user, { method: "POST", body: JSON.stringify({ project }) }),
  runs: (user: string) => call<RunList>("/api/v1/runs", user),
  feedback: (user: string, runId: string, fb: Feedback) =>
    call<Feedback>(`/api/v1/runs/${runId}/feedback`, user, { method: "POST", body: JSON.stringify(fb) }),
  decide: (user: string, runId: string, decision: ReviewDecisionKind, reason: string) =>
    call<AgentResponse>(`/api/v1/reviews/${runId}/decision`, user, {
      method: "POST",
      body: JSON.stringify({ decision, reason: reason.trim() || null }),
    }),
};

/** The agent's LangGraph graph, as GET /api/v1/graph returns it. */
export type AgentGraph = {
  nodes: { id: string; kind: "start" | "end" | "model" | "code" | "pause"; model?: string }[];
  edges: { source: string; target: string; conditional: boolean }[];
};
