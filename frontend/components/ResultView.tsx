"use client";

import { Check, CircleHelp, Copy, CornerDownRight, History, Lock, MessageCircleQuestion, Scale, SearchX, type LucideIcon } from "lucide-react";
import { useState } from "react";
import type { AgentResponse, Citation } from "@/lib/types";
import { Markdown } from "./Markdown";
import { RecommendationView } from "./Recommendation";
import { FeedbackButtons, GuardrailNote } from "./Feedback";
import { CiteChip, SourceStrip, SourceViewer } from "./Sources";
import { Trace } from "./Trace";
import { shortProject } from "./UserContext";

const INTENT_LABEL: Record<string, string> = {
  POLICY_SEARCH: "Policy",
  PROJECT_SEARCH: "Project search",
  FEATURE_DISCOVERY: "Feature discovery",
  FEATURE_COMPARISON: "Comparison",
  REUSE_ANALYSIS: "Reuse analysis",
  IMPACT_ANALYSIS: "Impact analysis",
  TECHNICAL_KNOWLEDGE: "Technical",
  CLARIFICATION: "Needs detail",
};

const REFINE = [
  "Do we already have email + SMS notifications with retries in another project?",
  "Can the storefront reuse the notification service's delivery tracking?",
  "Which project has a JWT authentication implementation?",
];

type Tone = "amber" | "rose" | "indigo" | "zinc";
const TONES: Record<Tone, { box: string; icon: string }> = {
  amber: { box: "border-amber-200 bg-amber-50/70 dark:border-amber-900/60 dark:bg-amber-950/40", icon: "bg-amber-100 text-amber-700 dark:bg-amber-900/60 dark:text-amber-300" },
  rose: { box: "border-rose-200 bg-rose-50/70 dark:border-rose-900/60 dark:bg-rose-950/40", icon: "bg-rose-100 text-rose-700 dark:bg-rose-900/60 dark:text-rose-300" },
  indigo: { box: "border-indigo-200 bg-indigo-50/60 dark:border-indigo-900/60 dark:bg-indigo-950/40", icon: "bg-indigo-100 text-indigo-700 dark:bg-indigo-900/60 dark:text-indigo-300" },
  zinc: { box: "border-zinc-200 bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900", icon: "bg-zinc-200/70 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300" },
};

function Callout({ tone, icon: Icon, title, children }: { tone: Tone; icon: LucideIcon; title: string; children?: React.ReactNode }) {
  const t = TONES[tone];
  return (
    <div className={`flex gap-3 rounded-xl border p-4 ${t.box}`}>
      <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg ${t.icon}`}>
        <Icon className="h-4 w-4" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="pt-1 text-[15px] font-semibold leading-snug">{title}</div>
        {children && <div className="mt-1.5 text-sm leading-relaxed text-zinc-700 dark:text-zinc-300">{children}</div>}
      </div>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={() =>
        navigator.clipboard?.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        })
      }
      className="flex items-center gap-1 rounded-md px-1.5 py-1 hover:bg-zinc-100 hover:text-zinc-800 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
      title="Copy answer"
    >
      {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

export function ResultView({ res, onAsk }: { res: AgentResponse; onAsk?: (q: string) => void }) {
  const [open, setOpen] = useState<Citation | null>(null);
  const byId = new Map(res.citations.filter((c) => c.source_id).map((c) => [c.source_id!, c]));
  const cite = (id: string) => {
    const c = byId.get(id);
    if (c) setOpen(c);
  };
  const d = res.details;
  const kind = d?.kind ?? (res.recommendation ? "recommendation" : "answer");
  const cited = res.citations.filter((c) => c.source_id);
  const sources = cited.length ? cited : res.citations;
  const superseded = cited.filter((c) => c.status === "superseded");

  let main: React.ReactNode;
  if (kind === "refusal") {
    main = (
      <Callout tone="rose" icon={Lock} title={`You don't have access to ${d!.denied_projects.map(shortProject).join(", ")}`}>
        I didn&apos;t search it, so nothing from that project was read or shown. Ask the project owner for access, or ask about a project you
        can see.
      </Callout>
    );
  } else if (kind === "no_evidence") {
    main = (
      <Callout tone="amber" icon={SearchX} title="I couldn't find this in the sources you can access">
        <p>Rather than guess, I&apos;m telling you it isn&apos;t documented in anything I can see.</p>
        {d!.searched.length > 0 && (
          <details className="mt-2 text-xs text-zinc-500">
            <summary className="cursor-pointer">What I checked ({d!.searched.length})</summary>
            <ul className="mt-1 list-disc pl-5">
              {d!.searched.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          </details>
        )}
      </Callout>
    );
  } else if (kind === "clarification") {
    main = (
      <Callout tone="indigo" icon={MessageCircleQuestion} title="Can you be a bit more specific?">
        <p>{d!.text}</p>
        {onAsk && (
          <div className="mt-3 flex flex-col gap-1.5">
            <span className="text-xs text-zinc-500">For example:</span>
            {REFINE.map((q) => (
              <button
                key={q}
                onClick={() => onAsk(q)}
                className="w-fit rounded-lg border border-indigo-200 bg-white px-3 py-1.5 text-left text-[13px] text-indigo-800 transition hover:border-indigo-300 hover:bg-indigo-50 dark:border-indigo-900 dark:bg-zinc-900 dark:text-indigo-200"
              >
                {q}
              </button>
            ))}
          </div>
        )}
      </Callout>
    );
  } else if (kind === "recommendation" && res.recommendation) {
    main = (
      <RecommendationView rec={res.recommendation} reviewStatus={res.review_status} review={res.review} onCite={cite} onOpenFile={setOpen} />
    );
  } else {
    main = (
      <div className="space-y-3">
        <Markdown text={d?.text ?? res.answer} onCite={cite} />
        {d?.conflicts.map((c) => (
          <Callout key={c.topic} tone="amber" icon={Scale} title={`Sources disagree: ${c.topic}`}>
            <ul className="list-disc space-y-0.5 pl-5">
              {c.positions.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
            <p className="mt-2">
              <strong className="font-semibold text-zinc-900 dark:text-zinc-100">Resolution:</strong> {c.resolution}
              {c.source_ids.map((id) => (
                <CiteChip key={id} id={id} onClick={() => cite(id)} />
              ))}
            </p>
          </Callout>
        ))}
        {superseded.map((c) => (
          <Callout key={c.source_id} tone="zinc" icon={History} title={`${c.title} v${c.version ?? "?"} is an older version`}>
            Cited only to show what changed{c.superseded_by ? `; it was replaced by ${c.superseded_by}` : ""}. Follow the current version.
          </Callout>
        ))}
        {d && d.open_questions.length > 0 && (
          <Callout tone="zinc" icon={CircleHelp} title="Still open">
            <ul className="list-disc space-y-0.5 pl-5">
              {d.open_questions.map((q) => (
                <li key={q}>{q}</li>
              ))}
            </ul>
          </Callout>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {d?.understood_as && (
        <p className="flex items-start gap-1.5 text-xs text-zinc-500">
          <CornerDownRight className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          <span>
            Read as a follow-up: <span className="text-zinc-700 dark:text-zinc-300">{d.understood_as}</span>
          </span>
        </p>
      )}
      {main}
      <GuardrailNote events={res.guardrails} />
      {sources.length > 0 && (
        <section>
          <h3 className="mb-2 text-xs font-medium text-zinc-500">
            {cited.length ? "Sources" : "Evidence files"} · {sources.length}
          </h3>
          <SourceStrip citations={sources} active={open?.source_id} onOpen={setOpen} />
        </section>
      )}
      <div className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs text-zinc-500">
        {kind === "answer" && <CopyButton text={d?.text ?? res.answer} />}
        <FeedbackButtons runId={res.run_id} />
        <span className="rounded-md px-1.5 py-1">
          {INTENT_LABEL[res.intent] ?? res.intent}
          {res.requested_project ? ` · ${shortProject(res.requested_project)}` : ""} · {(res.latency_ms / 1000).toFixed(0)}s
        </span>
        <Trace steps={res.trace} latencyMs={res.latency_ms} errors={res.errors} waiting={res.review_status === "pending"} />
      </div>
      <SourceViewer citation={open} onClose={() => setOpen(null)} />
    </div>
  );
}
