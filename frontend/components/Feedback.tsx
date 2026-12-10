"use client";

import { ShieldCheck, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import type { Feedback, FeedbackTag, GuardrailEvent } from "@/lib/types";
import { useUser } from "./UserContext";

const TAGS: { id: FeedbackTag; label: string }[] = [
  { id: "wrong", label: "Wrong" },
  { id: "missing_source", label: "Missed a source" },
  { id: "not_relevant", label: "Not what I asked" },
  { id: "outdated", label: "Out of date" },
  { id: "too_slow", label: "Too slow" },
];

/** Thumbs up / down on an answer. A down-vote asks what was wrong; the note goes to the chat's memory (the next
 *  question is read with it) and becomes a draft eval case (evaluations/feedback_cases.py). */
export function FeedbackButtons({ runId }: { runId?: string | null }) {
  const { user } = useUser();
  const [saved, setSaved] = useState<Feedback | null>(null);
  const [asking, setAsking] = useState(false);
  const [tags, setTags] = useState<FeedbackTag[]>([]);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  if (!runId) return null;

  const send = async (fb: Feedback) => {
    setError(null);
    try {
      setSaved(await api.feedback(user, runId, fb));
      setAsking(false);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const btn = "flex items-center gap-1 rounded-md px-1.5 py-1 hover:bg-zinc-100 hover:text-zinc-800 dark:hover:bg-zinc-800 dark:hover:text-zinc-200";

  return (
    <>
      <button type="button" className={`${btn} ${saved?.rating === "up" ? "text-emerald-600" : ""}`} title="Good answer"
        aria-pressed={saved?.rating === "up"} onClick={() => send({ rating: "up", tags: [], reason: null })}>
        <ThumbsUp className="h-3.5 w-3.5" />
      </button>
      <button type="button" className={`${btn} ${saved?.rating === "down" ? "text-rose-600" : ""}`} title="Not a good answer"
        aria-pressed={saved?.rating === "down"} onClick={() => setAsking((a) => !a)}>
        <ThumbsDown className="h-3.5 w-3.5" />
      </button>
      {saved && !asking && <span className="px-1 text-zinc-400">Thanks, noted{saved.rating === "down" ? ": I'll use it for your next question" : ""}</span>}
      {asking && (
        <div className="mt-1 w-full space-y-2 rounded-xl border border-zinc-200 bg-zinc-50 p-3 text-sm dark:border-zinc-800 dark:bg-zinc-900">
          <p className="text-xs font-medium text-zinc-600 dark:text-zinc-300">What was wrong?</p>
          <div className="flex flex-wrap gap-1.5">
            {TAGS.map((t) => {
              const on = tags.includes(t.id);
              return (
                <button key={t.id} type="button" aria-pressed={on}
                  onClick={() => setTags((x) => (on ? x.filter((y) => y !== t.id) : [...x, t.id]))}
                  className={`rounded-full border px-2.5 py-1 text-xs ${on ? "border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-800 dark:bg-rose-950 dark:text-rose-200" : "border-zinc-200 bg-white text-zinc-600 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-300"}`}>
                  {t.label}
                </button>
              );
            })}
          </div>
          <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2} maxLength={2000}
            placeholder="Optional: what should it have said, or which file did it miss?"
            className="w-full rounded-lg border border-zinc-200 bg-white px-2.5 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-950" />
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => send({ rating: "down", tags, reason: reason.trim() || null })}
              className="rounded-lg bg-zinc-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-zinc-700 dark:bg-zinc-100 dark:text-zinc-900">
              Send feedback
            </button>
            <button type="button" onClick={() => setAsking(false)} className="text-xs text-zinc-500 hover:underline">Cancel</button>
            {error && <span className="text-xs text-rose-600">{error}</span>}
          </div>
        </div>
      )}
      {error && !asking && <span className="text-rose-600">{error}</span>}
    </>
  );
}

export function guardrailText(e: GuardrailEvent): string {
  switch (e.check) {
    case "source_injection":
      return `${e.lines ?? 1} line${(e.lines ?? 1) === 1 ? "" : "s"} in a source read like an instruction to an AI and ${(e.lines ?? 1) === 1 ? "was" : "were"} removed before the model saw ${(e.lines ?? 1) === 1 ? "it" : "them"}`;
    case "input_secret":
      return `A secret in your question (${(e.kinds ?? []).join(", ")}) was masked before the model saw it`;
    case "input_override_attempt":
      return "Your question asked the agent to change its rules; the rules stay the same";
    case "output_secret":
      return "A secret in the answer was masked";
    case "output_access":
      return `${e.count ?? 1} source${(e.count ?? 1) === 1 ? "" : "s"} you can't read ${(e.count ?? 1) === 1 ? "was" : "were"} dropped from the answer`;
    default:
      return e.check;
  }
}

/** One quiet line per guardrail that fired in this run. */
export function GuardrailNote({ events }: { events?: GuardrailEvent[] }) {
  if (!events?.length) return null;
  return (
    <ul className="space-y-1 text-xs text-zinc-500">
      {events.map((e, i) => (
        <li key={i} className="flex items-start gap-1.5">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" aria-hidden />
          <span>Guardrail: {guardrailText(e)}.</span>
        </li>
      ))}
    </ul>
  );
}
