"use client";

import { CheckCircle2, ClipboardCheck, Clock, MessageSquareMore, XCircle } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { ResultView } from "@/components/ResultView";
import { Badge, ErrorBox, Spinner, inputClass, type Tone } from "@/components/ui";
import { shortProject, useUser } from "@/components/UserContext";
import { api } from "@/lib/api";
import type { AgentResponse, ReviewDecisionKind, ReviewList, ReviewListItem } from "@/lib/types";

const STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "Waiting for review", tone: "amber" },
  deciding: { label: "Deciding…", tone: "blue" },
  approved: { label: "Approved", tone: "green" },
  rejected: { label: "Rejected", tone: "red" },
};

const DECISION_LABEL: Record<ReviewDecisionKind, string> = {
  approved: "Approved",
  rejected: "Rejected",
  needs_more_analysis: "Asked for more analysis",
};

function when(iso: string) {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function Row({ item, active, onOpen }: { item: ReviewListItem; active: boolean; onOpen: () => void }) {
  const s = STATUS[item.status] ?? { label: item.status, tone: "gray" as Tone };
  return (
    <li>
      <button
        onClick={onOpen}
        aria-current={active ? "true" : undefined}
        className={`flex w-full flex-col gap-1 rounded-lg border px-3 py-2.5 text-left transition ${
          active
            ? "border-zinc-400 bg-white shadow-sm dark:border-zinc-600 dark:bg-zinc-900"
            : "border-transparent hover:border-zinc-200 hover:bg-white dark:hover:border-zinc-800 dark:hover:bg-zinc-900"
        }`}
      >
        <span className="line-clamp-2 text-sm font-medium leading-snug">{item.requirement}</span>
        <span className="flex flex-wrap items-center gap-1.5 text-xs text-zinc-500">
          <Badge tone={s.tone}>{s.label}</Badge>
          <span>
            {shortProject(item.requested_project)} → {shortProject(item.review_project)}
          </span>
          <span>· {when(item.created_at)}</span>
        </span>
      </button>
    </li>
  );
}

function Group({ title, hint, items, selected, onOpen }: { title: string; hint: string; items: ReviewListItem[]; selected: string | null; onOpen: (id: string) => void }) {
  return (
    <section className="space-y-1.5">
      <h2 className="px-1 text-[11px] font-medium uppercase tracking-wide text-zinc-400">
        {title} · {items.length}
      </h2>
      {items.length === 0 ? (
        <p className="px-1 text-xs text-zinc-400">{hint}</p>
      ) : (
        <ul className="space-y-1">
          {items.map((i) => (
            <Row key={i.run_id} item={i} active={i.run_id === selected} onOpen={() => onOpen(i.run_id)} />
          ))}
        </ul>
      )}
    </section>
  );
}

function DecisionPanel({ project, onDecide, busy }: { project: string; onDecide: (d: ReviewDecisionKind, reason: string) => void; busy: ReviewDecisionKind | null }) {
  const [reason, setReason] = useState("");
  const needsReason = !reason.trim();
  return (
    <div className="space-y-3 rounded-xl border border-indigo-200 bg-indigo-50/60 p-4 dark:border-indigo-900/60 dark:bg-indigo-950/40">
      <div>
        <h3 className="text-[15px] font-semibold">Your decision as lead of {shortProject(project)}</h3>
        <p className="mt-0.5 text-sm text-zinc-600 dark:text-zinc-400">
          The requester already sees this as a draft. Approving lets their team build on your code. Asking for more analysis re-runs the
          comparison with your note.
        </p>
      </div>
      <label htmlFor="review-reason" className="block text-xs font-medium text-zinc-600 dark:text-zinc-400">
        Note to the requester (needed to reject or ask for more)
      </label>
      <textarea
        id="review-reason"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        rows={3}
        placeholder="e.g. Call POST /v1/notifications through an adapter; we will add tenant_id first."
        className={`${inputClass} w-full resize-y`}
        disabled={!!busy}
      />
      {busy ? (
        <Spinner
          label={busy === "needs_more_analysis" ? "Re-running the comparison with your note" : "Saving your decision"}
          hint={busy === "needs_more_analysis" ? "about 30–60s" : undefined}
        />
      ) : (
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => onDecide("approved", reason)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-medium text-white shadow-sm hover:bg-emerald-700"
          >
            <CheckCircle2 className="h-4 w-4" /> Approve reuse
          </button>
          <button
            onClick={() => onDecide("needs_more_analysis", reason)}
            disabled={needsReason}
            title={needsReason ? "Write what you want checked first" : undefined}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-white px-3.5 py-2 text-sm font-medium text-amber-900 hover:bg-amber-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-amber-800 dark:bg-zinc-900 dark:text-amber-200"
          >
            <MessageSquareMore className="h-4 w-4" /> Ask for more analysis
          </button>
          <button
            onClick={() => onDecide("rejected", reason)}
            disabled={needsReason}
            title={needsReason ? "Say why first" : undefined}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3.5 py-2 text-sm font-medium text-rose-800 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50 dark:border-rose-800 dark:bg-zinc-900 dark:text-rose-200"
          >
            <XCircle className="h-4 w-4" /> Reject
          </button>
        </div>
      )}
    </div>
  );
}

function History({ res }: { res: AgentResponse }) {
  const h = res.review?.history ?? [];
  if (!h.length) return null;
  const icon = { approved: CheckCircle2, rejected: XCircle, needs_more_analysis: MessageSquareMore };
  return (
    <section className="space-y-2">
      <h3 className="text-xs font-medium text-zinc-500">Review history</h3>
      <ol className="space-y-2 border-l border-zinc-200 pl-4 dark:border-zinc-700">
        {h.map((e, i) => {
          const Icon = icon[e.decision];
          return (
            <li key={i} className="text-sm">
              <span className="flex items-center gap-1.5 font-medium">
                <Icon className="h-4 w-4 text-zinc-500" /> {DECISION_LABEL[e.decision]} by {e.reviewer}
                <span className="font-normal text-zinc-400">· {when(e.at)}</span>
              </span>
              {e.reason && <p className="mt-0.5 text-zinc-600 dark:text-zinc-400">“{e.reason}”</p>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function ReviewsInner() {
  const { user, projectName } = useUser();
  const params = useSearchParams();
  const router = useRouter();
  const selected = params.get("run");
  const [list, setList] = useState<ReviewList | null>(null);
  const [res, setRes] = useState<AgentResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<ReviewDecisionKind | null>(null);

  const loadList = useCallback(() => {
    api.reviews(user).then(setList).catch((e) => setError(e.message));
  }, [user]);

  useEffect(loadList, [loadList]);

  useEffect(() => {
    setRes(null);
    setError(null);
    if (!selected) return;
    api
      .review(user, selected)
      .then(setRes)
      .catch((e) => setError(e.status === 404 ? "You can't see this review. Switch to the requester or their lead." : e.message));
  }, [user, selected]);

  const open = (id: string) => router.push(`/reviews?run=${id}`);

  async function decide(d: ReviewDecisionKind, reason: string) {
    if (!selected) return;
    setBusy(d);
    setError(null);
    try {
      setRes(await api.decide(user, selected, d, reason));
      loadList();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const items = list?.items ?? [];
  const waiting = items.filter((i) => i.to_review && i.status === "pending");
  const decided = items.filter((i) => i.to_review && i.status !== "pending");
  const mine = items.filter((i) => i.mine);
  const owns = list?.owned_projects ?? [];

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-8 md:flex-row">
      <aside className="flex shrink-0 flex-col gap-5 md:w-80">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-semibold tracking-tight">
            <ClipboardCheck className="h-5 w-5" /> Reuse reviews
          </h1>
          <p className="mt-1 text-sm text-zinc-500">
            {owns.length
              ? `You lead ${owns.map(shortProject).join(", ")}. When your team wants to reuse code found by the agent, it waits for your decision.`
              : "Reuse suggestions you asked for, and what your lead decided."}
          </p>
        </div>
        {owns.length > 0 && (
          <>
            <Group title="Waiting for you" hint="Nothing to review right now." items={waiting} selected={selected} onOpen={open} />
            <Group title="You decided" hint="Your past decisions show up here." items={decided} selected={selected} onOpen={open} />
          </>
        )}
        <Group
          title="Your requests"
          hint="Run Find reusable work. When it suggests reusing another project's code, the request appears here."
          items={mine}
          selected={selected}
          onOpen={open}
        />
      </aside>

      <section className="min-w-0 flex-1 space-y-4">
        {error && <ErrorBox message={error} />}
        {!selected && !error && (
          <div className="grid place-items-center rounded-xl border border-dashed border-zinc-300 p-10 text-center text-sm text-zinc-500 dark:border-zinc-700">
            <Clock className="mb-2 h-6 w-6" />
            Pick a review on the left to see the recommendation and its evidence.
          </div>
        )}
        {selected && !res && !error && <Spinner label="Loading the review" />}
        {res?.review && (
          <>
            <header className="space-y-1">
              <p className="text-xs text-zinc-500">
                Requested by {res.review.requester} for {projectName(res.review.requested_project)} · reuses code from{" "}
                {projectName(res.review.project)}
              </p>
              <h2 className="text-lg font-semibold leading-snug">{res.recommendation?.requirement_summary ?? res.recommendation?.requirement}</h2>
            </header>
            {res.review.can_review && <DecisionPanel key={res.review.history.length} project={res.review.project} onDecide={decide} busy={busy} />}
            <History res={res} />
            <ResultView res={res} />
          </>
        )}
      </section>
    </div>
  );
}

export default function ReviewsPage() {
  return (
    <Suspense fallback={<div className="p-8"><Spinner label="Loading reviews" /></div>}>
      <ReviewsInner />
    </Suspense>
  );
}
