"use client";

import { ListTree } from "lucide-react";
import { useState } from "react";
import type { TraceStep } from "@/lib/types";
import { LiveGraph } from "./LiveGraph";
import { STEP_LABEL, useStepsView, ViewToggle } from "./Progress";
import { useUser } from "./UserContext";

/** "How I got this answer": the agent's steps, for people who want to check the work. */
export function Trace({ steps, latencyMs, errors, waiting = false }: { steps: TraceStep[]; latencyMs: number; errors: string[]; waiting?: boolean }) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useStepsView();
  const { user } = useUser();
  const visits = steps.map((s) => ({ node: s.node, ms: typeof s.ms === "number" ? s.ms : undefined,
                                     project: typeof s.project === "string" ? s.project : undefined }));
  return (
    <div className="contents">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex items-center gap-1 rounded-md px-1.5 py-1 hover:bg-zinc-100 hover:text-zinc-800 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
      >
        <ListTree className="h-3.5 w-3.5" />
        How I got this
        {errors.length ? <span className="text-amber-600"> · {errors.length} fallback</span> : null}
      </button>
      {open && (
        <div className="mt-1 w-full rounded-xl border border-zinc-200 bg-zinc-50 p-3 dark:border-zinc-800 dark:bg-zinc-900">
          <div className="mb-2 flex justify-end">
            <ViewToggle view={view} onChange={setView} />
          </div>
          {view === "graph" && <LiveGraph user={user} visits={visits} status={waiting ? "waiting" : "done"} />}
          {view === "list" && (
          <ol className="space-y-1.5 border-l border-zinc-200 pl-3 dark:border-zinc-700">
            {steps.map((s, i) => {
              const { node, ...rest } = s;
              return (
                <li key={i}>
                  <span className="text-zinc-700 dark:text-zinc-300">{STEP_LABEL[node] ?? node}</span>{" "}
                  <span className="break-all font-mono text-[11px] text-zinc-400">{Object.keys(rest).length ? JSON.stringify(rest) : ""}</span>
                </li>
              );
            })}
          </ol>
          )}
          <p className="mt-2 text-[11px] text-zinc-400">
            {steps.length} steps · {(latencyMs / 1000).toFixed(1)}s total
          </p>
          {errors.map((e) => (
            <p key={e} className="mt-1 text-amber-700 dark:text-amber-400">
              {e}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
