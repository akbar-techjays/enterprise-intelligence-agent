"use client";

import { useEffect, useState } from "react";
import { ResultView } from "@/components/ResultView";
import { buttonClass, ErrorBox, inputClass, Spinner } from "@/components/ui";
import { useUser } from "@/components/UserContext";
import { api } from "@/lib/api";
import type { AgentResponse } from "@/lib/types";

const SAMPLE = `Build a notification service supporting email, SMS, retry handling, and delivery tracking.
Shoppers must be notified of order events (order.paid, order.shipped, order.delivered, order.cancelled).
Also needed: mobile push via PushBeam, delivery tracking for all channels including SMS delivery receipts,
per-tenant templates and sender identity, and consuming order events from EventStream.
Constraints: TypeScript / Node.js 20 runtime or an independent service; callers authenticate with AuthHarbor OAuth2 (RS256 JWT).`;

export default function DiscoverPage() {
  const { user, projects } = useUser();
  const [project, setProject] = useState("");
  const [requirement, setRequirement] = useState("");
  const [res, setRes] = useState<AgentResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!projects.some((p) => p.id === project)) {
      setProject(projects.find((p) => p.id === "project-b")?.id ?? projects[0]?.id ?? "");
    }
  }, [projects, project]);

  async function run() {
    setLoading(true);
    setError(null);
    setRes(null);
    try {
      setRes(await api.discover(user, project, requirement));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Feature Discovery</h1>
        <p className="text-sm text-zinc-500">
          Describe a new requirement. The agent looks for prior work in other projects you can access, checks the code and
          tests behind it, and lists similarities, gaps and open questions for engineering review.
        </p>
      </div>

      {projects.length === 0 ? (
        <ErrorBox message="This user has no project access, so feature discovery is unavailable. Switch user in the header." />
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run();
          }}
          className="space-y-2"
        >
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="proj" className="text-sm text-zinc-500">
              Requirement belongs to
            </label>
            <select id="proj" value={project} onChange={(e) => setProject(e.target.value)} className={`${inputClass} w-auto`}>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.id})
                </option>
              ))}
            </select>
            <button type="button" onClick={() => setRequirement(SAMPLE)} className="text-sm text-zinc-600 underline dark:text-zinc-400">
              Load Project B notification requirement
            </button>
          </div>
          <textarea
            value={requirement}
            onChange={(e) => setRequirement(e.target.value)}
            rows={7}
            placeholder="What needs to be built, and any constraints (stack, auth, scale, data residency)…"
            className={`${inputClass} w-full`}
            aria-label="Requirement"
          />
          <div className="flex justify-end">
            <button type="submit" disabled={loading || !requirement.trim() || !project} className={buttonClass}>
              {loading ? "Analysing…" : "Find reusable work"}
            </button>
          </div>
        </form>
      )}

      {loading && <Spinner label="Matching features, reading code and comparing" hint="usually 25–45s" />}
      {error && <ErrorBox message={error} />}
      {res && <ResultView res={res} />}
    </div>
  );
}
