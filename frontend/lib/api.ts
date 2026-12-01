import type { AgentResponse, ChunkView, DevUser, Project } from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8010";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, user: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", "X-User-Email": user, ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, `Can't reach the API at ${API_URL}. Is the backend running?`);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  users: () => call<DevUser[]>("/api/v1/users", ""),
  projects: (user: string) => call<Project[]>("/api/v1/projects", user),
  ask: (user: string, query: string, projectId?: string) =>
    call<AgentResponse>("/api/v1/assistant/query", user, {
      method: "POST",
      body: JSON.stringify({ query, project_id: projectId || null }),
    }),
  discover: (user: string, projectId: string, requirement: string) =>
    call<AgentResponse>("/api/v1/features/discover", user, {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, requirement }),
    }),
  chunk: (user: string, chunkId: string) => call<ChunkView>(`/api/v1/chunks/${chunkId}`, user),
};
