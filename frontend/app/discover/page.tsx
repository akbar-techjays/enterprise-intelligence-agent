"use client";

import { Layers, Sparkles, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Progress } from "@/components/Progress";
import { ResultView } from "@/components/ResultView";
import { ErrorBox } from "@/components/ui";
import { shortProject, useUser } from "@/components/UserContext";
import { api } from "@/lib/api";
import type { AgentResponse, StepEvent } from "@/lib/types";

const SAMPLES: { label: string; project: string; text: string }[] = [
  {
    label: "Order notifications (Project B)",
    project: "project-b",
    text: `Build a notification service supporting email, SMS, retry handling, and delivery tracking.
Shoppers must be notified of order events (order.paid, order.shipped, order.delivered, order.cancelled).
Also needed: mobile push via PushBeam, delivery tracking for all channels including SMS delivery receipts,
per-tenant templates and sender identity, and consuming order events from EventStream.
Constraints: TypeScript / Node.js 20 runtime or an independent service; callers authenticate with AuthHarbor OAuth2 (RS256 JWT).`,
  },
  {
    label: "Retry with backoff",
    project: "project-b",
    text: "We need automatic retries with exponential backoff and a dead-letter queue for failed outbound calls to our payment provider.",
  },
  {
    label: "Approval workflow",
    project: "project-b",
    text: "Add a manager approval step before refunds over $500 are issued, with an audit trail of who approved what.",
  },
];

const TIPS = ["What it must do (channels, events, behaviours)", "Constraints: language/runtime, auth, scale, data residency", "Anything already decided"];

export default function DiscoverPage() {
  const { user, projects } = useUser();
  const [project, setProject] = useState("");
  const [requirement, setRequirement] = useState("");
  const [steps, setSteps] = useState<StepEvent[]>([]);
  const [res, setRes] = useState<AgentResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const resultRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!projects.some((p) => p.id === project)) {
      setProject(projects.find((p) => p.id === "project-b")?.id ?? projects[0]?.id ?? "");
    }
  }, [projects, project]);

  async function run() {
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    setError(null);
    setRes(null);
    setSteps([]);
    setTimeout(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    try {
      setRes(await api.discover(user, project, requirement, (s) => setSteps((x) => [...x, s]), ctrl.signal));
    } catch (e) {
      setError((e as Error).name === "AbortError" ? "Stopped." : (e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  // When the result lands, bring it into view (the form stays above for edits).
  useEffect(() => {
    if (res) resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [res]);

  const others = projects.filter((p) => p.id !== project);

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6 px-4 py-8 sm:py-10">
      <div className="flex items-start gap-4">
        <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-indigo-50 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-300">
          <Layers className="h-5 w-5" />
        </span>
        <div>
        <h1 className="text-2xl font-semibold tracking-tight">Find reusable work</h1>
        <p className="mt-1 max-w-2xl text-[15px] leading-relaxed text-zinc-500">
          Describe what your team needs to build. I&apos;ll look for similar work in other projects, check the code and tests behind
          it, and tell you what you could reuse, what&apos;s missing, and what to ask the owning team.
        </p>
        </div>
      </div>

      {projects.length === 0 ? (
        <ErrorBox message="Your account can't see any projects, so there's nothing to search. Switch to another demo user in the top-right corner." />
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run();
          }}
          className="space-y-6 rounded-2xl border border-zinc-200 bg-white p-5 shadow-[0_2px_12px_-4px_rgba(0,0,0,0.06)] sm:p-6 dark:border-zinc-800 dark:bg-zinc-900"
        >
          <fieldset>
            <legend className="text-sm font-medium">
              <span className="mr-2 inline-grid h-5 w-5 place-items-center rounded-full bg-indigo-600 text-[11px] text-white">
                1
              </span>
              Which project needs it?
            </legend>
            <div className="mt-2 grid gap-2 sm:grid-cols-3">
              {projects.map((p) => (
                <label
                  key={p.id}
                  className={`cursor-pointer rounded-xl border p-3 text-sm transition ${
                    project === p.id
                      ? "border-indigo-500 bg-indigo-50/50 ring-1 ring-indigo-500 dark:bg-indigo-950/40"
                      : "border-zinc-200 hover:border-zinc-300 dark:border-zinc-700"
                  }`}
                >
                  <input type="radio" name="project" value={p.id} checked={project === p.id} onChange={() => setProject(p.id)} className="sr-only" />
                  <div className="font-medium">{p.name}</div>
                  <div className="text-xs text-zinc-500">
                    {shortProject(p.id)} · {p.domain}
                  </div>
                </label>
              ))}
            </div>
            <p className="mt-1.5 text-xs text-zinc-500">
              {others.length
                ? `I'll search for prior work in ${others.map((p) => p.name).join(" and ")}.`
                : "You can only see this one project, so there's nowhere else to look for prior work."}
            </p>
          </fieldset>

          <fieldset>
            <legend className="text-sm font-medium">
              <span className="mr-2 inline-grid h-5 w-5 place-items-center rounded-full bg-indigo-600 text-[11px] text-white">
                2
              </span>
              What do you need to build?
            </legend>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-zinc-500">Try an example:</span>
              {SAMPLES.map((s) => (
                <button
                  key={s.label}
                  type="button"
                  onClick={() => {
                    setRequirement(s.text);
                    if (projects.some((p) => p.id === s.project)) setProject(s.project);
                  }}
                  className="rounded-full border border-zinc-200 px-2.5 py-1 text-xs text-zinc-600 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700 dark:border-zinc-700 dark:text-zinc-400 dark:hover:bg-indigo-950"
                >
                  {s.label}
                </button>
              ))}
            </div>
            <textarea
              value={requirement}
              onChange={(e) => setRequirement(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && requirement.trim()) run();
              }}
              rows={6}
              placeholder="e.g. Shoppers should get email and SMS updates when their order ships, with retries if the provider is down…"
              className="mt-2 w-full rounded-xl border border-zinc-300 bg-white px-3 py-2 text-sm outline-none placeholder:text-zinc-400 focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100 dark:border-zinc-700 dark:bg-zinc-950 dark:focus:ring-zinc-800"
              aria-label="Requirement"
            />
            <p className="mt-1 text-xs text-zinc-500">Better results if you include: {TIPS.join(" · ")}.</p>
          </fieldset>

          <div className="flex items-center justify-end gap-3">
            <span className="hidden text-xs text-zinc-400 sm:inline">Takes about 30–45 seconds · ⌘/Ctrl+Enter</span>
            {loading ? (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="flex items-center gap-2 rounded-lg border border-zinc-300 px-4 py-2 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
              >
                <Square className="h-3 w-3 fill-current" /> Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!requirement.trim() || !project}
                className="flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-500 disabled:bg-zinc-200 disabled:text-zinc-400 dark:disabled:bg-zinc-800 dark:disabled:text-zinc-600"
              >
                <Sparkles className="h-4 w-4" /> Find reusable work
              </button>
            )}
          </div>
        </form>
      )}

      <div ref={resultRef} className="scroll-mt-6 space-y-4">
        {loading && <Progress steps={steps} label="Getting started" />}
        {error && <ErrorBox message={error} />}
        {res && <ResultView res={res} />}
      </div>
    </div>
  );
}
