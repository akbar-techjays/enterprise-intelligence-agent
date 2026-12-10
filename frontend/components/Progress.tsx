"use client";

import { Check } from "lucide-react";
import { useEffect, useState } from "react";
import type { StepEvent } from "@/lib/types";
import { LiveGraph, type Visit } from "./LiveGraph";
import { shortProject, useUser } from "./UserContext";

const VIEW_KEY = "eia.stepsView2"; // Steps is the default; a new key so an earlier "graph" choice does not stick

/** Steps as a list or as the live LangGraph graph; the choice is remembered in this browser. */
export function useStepsView(): ["graph" | "list", (v: "graph" | "list") => void] {
  const [view, setView] = useState<"graph" | "list">("list");
  useEffect(() => {
    try {
      if (localStorage.getItem(VIEW_KEY) === "graph") setView("graph");
    } catch {}
  }, []);
  return [view, (v) => {
    setView(v);
    try {
      localStorage.setItem(VIEW_KEY, v);
    } catch {}
  }];
}

export function ViewToggle({ view, onChange }: { view: "graph" | "list"; onChange: (v: "graph" | "list") => void }) {
  return (
    <div className="inline-flex rounded-md border border-zinc-200 p-0.5 text-[11px] dark:border-zinc-700" role="tablist">
      {(["list", "graph"] as const).map((v) => (
        <button
          key={v}
          type="button"
          role="tab"
          aria-selected={view === v}
          onClick={() => onChange(v)}
          className={`rounded px-2 py-0.5 ${view === v ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900" : "text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"}`}
        >
          {v === "graph" ? "Graph" : "Steps"}
        </button>
      ))}
    </div>
  );
}

export const visitsFromSteps = (steps: StepEvent[]): Visit[] =>
  steps.map((s) => ({ node: s.node, ms: typeof s.info.ms === "number" ? s.info.ms : undefined,
                      project: typeof s.info.project === "string" ? s.info.project : undefined }));

export const STEP_LABEL: Record<string, string> = {
  guard_input: "Checked the question (guardrail)",
  understand_query: "Understood the question",
  classify_intent: "Worked out what kind of question it is",
  check_permissions: "Checked your project access",
  retrieve_policies: "Searched company policies",
  retrieve_projects: "Searched project documents",
  search_github: "Searched code repositories",
  match_features: "Matched features across projects",
  compare_implementations: "Planned one comparison per candidate project",
  compare_candidate: "Compared one candidate's code (in parallel)",
  merge_comparisons: "Joined the comparisons and checked their sources",
  remember_turn: "Saved this turn for follow-up questions",
  guard_output: "Checked the answer (guardrail)",
  verify_evidence: "Checked the evidence behind each source",
  compose_answer: "Wrote the answer with citations",
  generate_recommendation: "Built the recommendation",
  human_review: "Marked as a draft for your lead to approve",
  await_review: "Lead's decision received",
  ask_clarification: "Prepared a reply",
  format_response: "Prepared the final answer",
};

const NEXT_HINT: Record<string, string> = {
  guard_input: "Understanding the question",
  understand_query: "Classifying the question",
  classify_intent: "Checking your access",
  check_permissions: "Searching your sources",
  retrieve_policies: "Checking the evidence",
  retrieve_projects: "Searching code repositories",
  search_github: "Matching and checking evidence",
  match_features: "Planning the comparisons",
  compare_implementations: "Reading code and comparing each candidate in parallel",
  compare_candidate: "Waiting for the other comparisons",
  merge_comparisons: "Checking the evidence",
  verify_evidence: "Writing the answer",
  generate_recommendation: "Finishing up",
  human_review: "Finishing up",
};

function detail(s: StepEvent): string | null {
  const i = s.info as Record<string, number | string | boolean | string[]>;
  switch (s.node) {
    case "retrieve_policies":
      return `${i.hits} passages`;
    case "retrieve_projects":
      return `${i.cards ? `${i.cards} system card sections, ` : ""}${i.docs} passages, ${i.features} catalog features`;
    case "search_github":
      return `${i.hits} code passages`;
    case "compare_candidate":
      return i.project ? shortProject(String(i.project)) : null;
    case "merge_comparisons":
      return `${i.parallel_calls} parallel call${i.parallel_calls === 1 ? "" : "s"}`;
    case "understand_query":
      return i.follow_up ? "follow-up to the earlier question" : null;
    case "match_features":
      return `${i.candidates} candidate project${i.candidates === 1 ? "" : "s"}`;
    case "check_permissions":
      return Array.isArray(i.denied) && i.denied.length ? `no access to ${i.denied.join(", ")}` : null;
    case "compose_answer":
      return `${i.cited} sources cited${i.guarded_lines ? `, ${i.guarded_lines} instruction-like source line${i.guarded_lines === 1 ? "" : "s"} removed` : ""}`;
    case "guard_input":
    case "guard_output":
      return i.events ? `${i.events} check${i.events === 1 ? "" : "s"} fired` : "nothing to fix";
    default:
      return null;
  }
}

export function Progress({ steps, label }: { steps: StepEvent[]; label: string }) {
  const [seconds, setSeconds] = useState(0);
  const [view, setView] = useStepsView();
  const { user } = useUser();
  useEffect(() => {
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, []);
  const last = steps[steps.length - 1]?.node;
  const hint = (last && NEXT_HINT[last]) || label;
  return (
    <div className="rounded-xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900" role="status" aria-live="polite">
      <div className="mb-3 flex items-center gap-2.5">
        <span className="relative flex h-5 w-5 items-center justify-center">
          <span className="absolute h-5 w-5 animate-ping rounded-full bg-indigo-400/30" />
          <span className="h-2.5 w-2.5 rounded-full bg-indigo-500" />
        </span>
        <span className="text-sm font-medium text-zinc-900 dark:text-zinc-100">{hint}…</span>
        <span className="ml-auto font-mono text-xs tabular-nums text-zinc-400">{seconds}s</span>
        <ViewToggle view={view} onChange={setView} />
      </div>
      {view === "graph" && (
        <div className="border-t border-zinc-100 pt-3 dark:border-zinc-800">
          <LiveGraph user={user} visits={visitsFromSteps(steps)} status="running" />
        </div>
      )}
      {view === "list" && steps.length > 0 && (
        <ol className="space-y-1.5 border-t border-zinc-100 pt-3 text-[13px] dark:border-zinc-800">
          {steps.map((s, i) => (
            <li key={i} className="fade-up flex items-start gap-2 text-zinc-600 dark:text-zinc-400">
              <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" strokeWidth={3} />
              <span>
                {STEP_LABEL[s.node] ?? s.node}
                {detail(s) && <span className="text-zinc-400 dark:text-zinc-500"> · {detail(s)}</span>}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
