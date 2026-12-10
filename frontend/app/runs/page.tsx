"use client";

import { Activity, ShieldCheck, ThumbsDown, ThumbsUp } from "lucide-react";
import { useEffect, useState } from "react";
import { guardrailText } from "@/components/Feedback";
import { Badge, ErrorBox, Spinner, type Tone } from "@/components/ui";
import { useUser } from "@/components/UserContext";
import { api } from "@/lib/api";
import type { RunList } from "@/lib/types";

const STATUS: Record<string, { label: string; tone: Tone }> = {
  completed: { label: "Answered", tone: "green" },
  needs_clarification: { label: "Asked back / no evidence", tone: "amber" },
  awaiting_review: { label: "Waiting for review", tone: "blue" },
  failed: { label: "Failed", tone: "red" },
  running: { label: "Deciding", tone: "blue" },
};

const secs = (ms: number) => `${(ms / 1000).toFixed(1)} s`;
const k = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-zinc-200 bg-white px-4 py-3 dark:border-zinc-800 dark:bg-zinc-900">
      <div className="text-xs text-zinc-500">{label}</div>
      <div className="mt-0.5 text-xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="text-[11px] text-zinc-400">{hint}</div>}
    </div>
  );
}

/** The run log: every question this user asked, with what it cost, which guardrails fired and how they rated it. */
export default function RunsPage() {
  const { user } = useUser();
  const [data, setData] = useState<RunList | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    setData(null);
    api.runs(user).then(setData, (e: Error) => setError(e.message));
  }, [user]);

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <div>
        <h1 className="flex items-center gap-2 text-xl font-semibold tracking-tight">
          <Activity className="h-5 w-5" /> Run log
        </h1>
        <p className="mt-1 text-sm text-zinc-500">
          Every question you asked: the outcome, the models and tokens it used, the guardrails that fired, and your rating.
          Thumbs-down answers become draft test cases for the next evaluation.
        </p>
      </div>
      {error && <ErrorBox message={error} />}
      {!data && !error && <Spinner label="Loading your runs" />}
      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="Runs" value={String(data.totals.runs)} />
            <Stat label="Average time" value={secs(data.totals.avg_latency_ms)} />
            <Stat label="Tokens in / out" value={`${k(data.totals.input_tokens)} / ${k(data.totals.output_tokens)}`} />
            <Stat label="Guardrails fired" value={String(data.totals.guardrail_events)}
              hint={data.totals.recovered_calls ? `${data.totals.recovered_calls} model calls recovered by retry or fallback` : undefined} />
            <Stat label="Your ratings" value={`${data.totals.thumbs_up} up · ${data.totals.thumbs_down} down`} hint={`${data.totals.rated} of ${data.totals.runs} rated`} />
          </div>
          {data.items.length === 0 ? (
            <p className="text-sm text-zinc-500">No runs yet. Ask a question first.</p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-zinc-200 dark:border-zinc-800">
              <table className="w-full min-w-[720px] text-left text-sm">
                <thead className="bg-zinc-50 text-xs text-zinc-500 dark:bg-zinc-900">
                  <tr>
                    <th className="px-3 py-2 font-medium">Question</th>
                    <th className="px-3 py-2 font-medium">Outcome</th>
                    <th className="px-3 py-2 font-medium">Models</th>
                    <th className="px-3 py-2 text-right font-medium">Calls</th>
                    <th className="px-3 py-2 text-right font-medium">Tokens</th>
                    <th className="px-3 py-2 text-right font-medium">Time</th>
                    <th className="px-3 py-2 font-medium">Rating</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                  {data.items.map((r) => {
                    const s = STATUS[r.status] ?? { label: r.status, tone: "gray" as Tone };
                    return (
                      <tr key={r.run_id} className="align-top">
                        <td className="max-w-[340px] px-3 py-2.5">
                          <div className="line-clamp-2 font-medium leading-snug">{r.query}</div>
                          <div className="mt-0.5 text-xs text-zinc-400">{when(r.created_at)}</div>
                          {r.guardrails.map((g, i) => (
                            <div key={i} className="mt-1 flex items-start gap-1 text-xs text-zinc-500">
                              <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" aria-hidden /> {guardrailText(g)}
                            </div>
                          ))}
                        </td>
                        <td className="px-3 py-2.5"><Badge tone={s.tone}>{s.label}</Badge></td>
                        <td className="px-3 py-2.5 text-xs text-zinc-600 dark:text-zinc-300">{!r.logged ? "not logged (before the run log)" : r.model ?? "rules only"}</td>
                        <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">
                          {r.logged ? r.llm_calls : "–"}
                          {r.recovered_calls > 0 && <div className="text-[11px] text-amber-600">{r.recovered_calls} recovered</div>}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">{r.logged ? `${k(r.input_tokens)} / ${k(r.output_tokens)}` : "–"}</td>
                        <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">{r.latency_ms ? secs(r.latency_ms) : "–"}</td>
                        <td className="px-3 py-2.5 text-xs">
                          {r.feedback?.rating === "up" && <ThumbsUp className="h-4 w-4 text-emerald-600" aria-label="Good answer" />}
                          {r.feedback?.rating === "down" && (
                            <div className="space-y-0.5">
                              <ThumbsDown className="h-4 w-4 text-rose-600" aria-label="Not a good answer" />
                              {r.feedback.tags.length > 0 && <div className="text-zinc-500">{r.feedback.tags.join(", ").replaceAll("_", " ")}</div>}
                              {r.feedback.reason && <div className="max-w-[200px] text-zinc-500">{r.feedback.reason}</div>}
                            </div>
                          )}
                          {!r.feedback && <span className="text-zinc-400">–</span>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
