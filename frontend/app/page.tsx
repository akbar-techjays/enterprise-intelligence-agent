"use client";

import { useState } from "react";
import { ResultView } from "@/components/ResultView";
import { buttonClass, ErrorBox, inputClass, Spinner } from "@/components/ui";
import { useUser } from "@/components/UserContext";
import { api } from "@/lib/api";
import type { AgentResponse } from "@/lib/types";

const SAMPLES = [
  "How many days a week can I work from home?",
  "Is there a sabbatical policy?",
  "What is the maximum number of retries in the Customer Notification Platform?",
  "Why did we choose Redis for the notification retry queue?",
  "Show me the push notification module in notification-service (src/notifications/push.py).",
  "Can Project B reuse Project A's email integration for its order notifications?",
  "Show me the retry implementation in Project A's notification-service repository.",
];

export default function AssistantPage() {
  const { user, projects } = useUser();
  const [query, setQuery] = useState("");
  const [project, setProject] = useState("");
  const [res, setRes] = useState<AgentResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ask(q: string) {
    if (!q.trim()) return;
    setQuery(q);
    setLoading(true);
    setError(null);
    setRes(null);
    try {
      setRes(await api.ask(user, q, project || undefined));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Assistant</h1>
        <p className="text-sm text-zinc-500">
          Ask about company policies or projects. Every claim links to its source; you only see projects you can access.
        </p>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(query);
        }}
        className="space-y-2"
      >
        <textarea
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) ask(query);
          }}
          rows={3}
          placeholder="e.g. Have we implemented retry handling with exponential backoff anywhere?"
          className={`${inputClass} w-full`}
          aria-label="Question"
        />
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-sm text-zinc-500" htmlFor="project">
            Project context
          </label>
          <select id="project" value={project} onChange={(e) => setProject(e.target.value)} className={`${inputClass} w-auto`}>
            <option value="">None</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.id})
              </option>
            ))}
          </select>
          <button type="submit" disabled={loading || !query.trim()} className={`${buttonClass} ml-auto`}>
            {loading ? "Thinking…" : "Ask"}
          </button>
        </div>
      </form>

      <div className="flex flex-wrap gap-1.5">
        {SAMPLES.map((s) => (
          <button
            key={s}
            onClick={() => ask(s)}
            disabled={loading}
            className="rounded-full border border-zinc-200 bg-white px-3 py-1 text-xs text-zinc-600 hover:border-zinc-400 disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400"
          >
            {s}
          </button>
        ))}
      </div>

      {loading && <Spinner label="Searching policies, project docs and code" hint="usually 10–40s" />}
      {error && <ErrorBox message={error} />}
      {res && <ResultView res={res} />}
    </div>
  );
}
