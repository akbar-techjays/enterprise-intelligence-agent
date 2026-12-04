"use client";

import { CheckCircle2, ChevronRight, Clock, Copy as CopyIcon, Send, XCircle, FileCode2, Globe, Package, Server, ShieldAlert, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Candidate, Citation, Confidence, FeatureRecord, Point, Recommendation, ReviewInfo } from "@/lib/types";
import { CiteChip, fileName } from "./Sources";
import { Badge, StatusBadge, STATUS_LABEL, type Tone } from "./ui";
import { useUser } from "./UserContext";

const RECO: Record<string, { label: string; tone: Tone; blurb: string }> = {
  reuse_as_is: { label: "Reuse as-is", tone: "green", blurb: "covers the requirement with implemented, tested code" },
  extend: { label: "Reuse and extend", tone: "green", blurb: "a solid base, but some gaps need new work" },
  reuse_pattern: { label: "Reuse the design", tone: "blue", blurb: "copy the approach, not the code" },
  build_new: { label: "Build new", tone: "red", blurb: "too little overlap to be worth reusing" },
  investigate: { label: "Investigate first", tone: "amber", blurb: "not enough evidence to decide yet" },
};

const BAND_TONE: Record<Confidence["band"], Tone> = { high: "green", related: "amber", none: "gray" };

const CELL: Record<string, string> = {
  production_verified: "✓✓",
  tests_found: "✓✓",
  implementation_found: "✓",
  documented_only: "~",
  candidate: "?",
  not_found: "✕",
};
const CELL_TONE: Record<string, string> = {
  production_verified: "text-emerald-700 dark:text-emerald-400",
  tests_found: "text-emerald-700 dark:text-emerald-400",
  implementation_found: "text-sky-700 dark:text-sky-400",
  documented_only: "text-amber-700 dark:text-amber-400",
  candidate: "text-zinc-500",
  not_found: "text-rose-600 dark:text-rose-400",
};

const CAP_LABEL: Record<string, string> = { sms: "SMS", multi_tenancy: "Multi-tenancy", approval_workflow: "Approval workflow" };
function capLabel(cap: string): string {
  const s = CAP_LABEL[cap] ?? cap.replaceAll("_", " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function PointList({ title, points, onCite, tone }: { title: string; points: Point[]; onCite: (id: string) => void; tone: string }) {
  if (!points.length) return null;
  return (
    <div>
      <h4 className={`mb-1 text-xs font-semibold uppercase tracking-wide ${tone}`}>
        {title} <span className="font-normal text-zinc-400">· {points.length}</span>
      </h4>
      <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed">
        {points.map((p, i) =>
          typeof p === "string" ? (
            <li key={i}>{p}</li>
          ) : (
            <li key={i}>
              {p.point}
              {p.source_ids.map((id) => (
                <CiteChip key={id} id={id} onClick={() => onCite(id)} />
              ))}
            </li>
          ),
        )}
      </ul>
    </div>
  );
}

function Verdict({ rec, top, name }: { rec: Recommendation; top: Candidate | undefined; name: string }) {
  const band = rec.verdict?.band ?? top?.confidence?.band ?? "related";
  const reco = top ? RECO[top.recommendation] : undefined;
  const covered = top ? Object.values(top.capability_evidence ?? {}).filter((e) => e.status !== "not_found").length : 0;
  const total = top ? Object.keys(top.capability_evidence ?? {}).length : 0;
  const box =
    band === "high"
      ? "border-emerald-200 bg-emerald-50 dark:border-emerald-900 dark:bg-emerald-950/50"
      : band === "related"
        ? "border-amber-200 bg-amber-50/60 dark:border-amber-900 dark:bg-amber-950/40"
        : "border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900";
  return (
    <div className={`rounded-xl border p-4 ${box}`}>
      <div
        className={`text-[11px] font-semibold uppercase tracking-wide ${
          band === "high" ? "text-emerald-700 dark:text-emerald-400" : band === "related" ? "text-amber-700 dark:text-amber-400" : "text-zinc-500"
        }`}
      >
        {band === "high" ? "Confident match" : band === "related" ? "Possible match: check it" : "Verdict"}
      </div>
      {band === "none" || !top ? (
        <>
          <div className="mt-1 text-lg font-semibold">{rec.verdict?.label ?? "No strong match"}</div>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            Nothing in the projects you can access is a good enough match to reuse. Building new is likely; the closest candidates are below for reference.
          </p>
        </>
      ) : (
        <>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <span className="text-lg font-semibold">{name}</span>
            <Badge tone={BAND_TONE[band]}>{top.confidence?.label ?? rec.verdict?.label}</Badge>
            <StatusBadge status={top.evidence_status} />
          </div>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            {top.feature ? `${top.feature} — ` : ""}
            {band === "high"
              ? `${reco?.blurb ?? "backed by implemented code"}`
              : top.confidence?.reasons?.[0]
                ? `the code covers the need, but ${top.confidence.reasons[0].charAt(0).toLowerCase()}${top.confidence.reasons[0].slice(1).replace(/\.$/, "")}`
                : "some code overlaps, but not enough to recommend reuse with confidence"}
            . Covers {covered} of {total} requested capabilities
            {top.gaps.length ? `, with ${top.gaps.length} gap${top.gaps.length === 1 ? "" : "s"} to close` : ""}.
          </p>
        </>
      )}
    </div>
  );
}

function Matrix({ candidates }: { candidates: Candidate[] }) {
  const { projectName } = useUser();
  const caps = Array.from(new Set(candidates.flatMap((c) => Object.keys(c.capability_evidence ?? {}))));
  if (!caps.length || candidates.length < 1) return null;
  return (
    <div className="overflow-x-auto rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-zinc-200 bg-zinc-50 text-left text-xs text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
            <th className="px-3 py-2.5 font-medium">Capability</th>
            {candidates.map((c) => (
              <th key={c.project} className="px-3 py-2 font-medium">
                {projectName(c.project)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {caps.map((cap) => (
            <tr key={cap} className="border-b border-zinc-100 last:border-0 dark:border-zinc-800/60">
              <td className="px-3 py-1.5">{capLabel(cap)}</td>
              {candidates.map((c) => {
                const e = c.capability_evidence?.[cap];
                const st = e?.status ?? "not_found";
                return (
                  <td key={c.project} className="px-3 py-1.5" title={e?.paths?.join("\n") || "no evidence found"}>
                    <span className={`font-semibold ${CELL_TONE[st]}`}>{CELL[st]}</span>{" "}
                    <span className="text-xs text-zinc-500">{STATUS_LABEL[st] ?? st}</span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="border-t border-zinc-100 px-3 py-1.5 text-[11px] text-zinc-400 dark:border-zinc-800">
        ✓✓ code + tests · ✓ code found · ~ documented only · ✕ no evidence. Hover a cell for the files.
      </p>
    </div>
  );
}

const REUSE: Record<string, { label: string; icon: LucideIcon; hint: string }> = {
  import: { label: "Import it", icon: Package, hint: "Shared module you pull into your project" },
  copy: { label: "Copy it", icon: CopyIcon, hint: "Self-contained code you paste in and adapt" },
  call_endpoint: { label: "Call the endpoint", icon: Globe, hint: "Running endpoint you send requests to" },
  call_service: { label: "Adopt the service", icon: Server, hint: "Whole running service (phase 2)" },
};

function ReusablePieces({ records, onOpenFile }: { records: FeatureRecord[]; onOpenFile: (c: Citation) => void }) {
  if (!records.length) return null;
  // Endpoints first (call them, nothing to copy), then modules, then anything unverified.
  const order = (r: FeatureRecord) => (r.unit === "endpoint" ? 0 : r.unit === "module" ? 1 : 2);
  records = [...records].sort((a, b) => order(a) - order(b));
  return (
    <div>
      <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-indigo-700 dark:text-indigo-400">
        Reusable pieces <span className="font-normal text-zinc-400">· {records.length}</span>
      </h4>
      <ul className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
        {records.map((r) => {
          const t = r.reuse_type ? REUSE[r.reuse_type] : null;
          const Icon = t?.icon ?? FileCode2;
          return (
            <li key={r.name} className="flex gap-3 p-3">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-indigo-50 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-300">
                <Icon className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-sm font-medium">{r.name}</span>
                  {r.unit && (
                    <Badge title={r.unit === "endpoint" ? "One HTTP route of a running service" : "Code in one file you can import or copy"}>
                      {r.unit === "endpoint" ? "Endpoint" : "Module"}
                    </Badge>
                  )}
                  {t ? (
                    <Badge tone="blue" title={t.hint}>
                      {t.label}
                    </Badge>
                  ) : (
                    <Badge tone="amber" title="The proposed reuse type did not match the code">
                      Reuse type not verified
                    </Badge>
                  )}
                  <StatusBadge status={r.status} />
                </div>
                {r.usage && (
                  <code className="block truncate rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-xs text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300" title={r.usage}>
                    {r.usage}
                  </code>
                )}
                <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-zinc-500">
                  {r.location ? (
                    <button onClick={() => onOpenFile(r.location!)} className="font-mono text-indigo-700 hover:underline dark:text-indigo-300" title={r.location.path}>
                      {fileName(r.location.path)}:{r.location.lines}
                    </button>
                  ) : (
                    <span className="text-amber-700 dark:text-amber-400">Location not verified</span>
                  )}
                  {r.dependencies.length > 0 && <span>Needs: {r.dependencies.join(", ")}</span>}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function CandidateCard({
  c,
  rank,
  open,
  onCite,
  onOpenFile,
}: {
  c: Candidate;
  rank: number;
  open: boolean;
  onCite: (id: string) => void;
  onOpenFile: (c: Citation) => void;
}) {
  const { projectName } = useUser();
  const reco = RECO[c.recommendation] ?? { label: c.recommendation, tone: "gray" as Tone, blurb: "" };
  const files = c.evidence.filter((e) => !e.source_id);
  return (
    <details open={open} className="group rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 p-4">
        <ChevronRight className="h-4 w-4 text-zinc-400 transition group-open:rotate-90" />
        <div className="min-w-0 flex-1">
          <div className="text-xs text-zinc-500">
            #{rank} · covers {Object.values(c.capability_evidence ?? {}).filter((e) => e.status !== "not_found").length} of{" "}
            {Object.keys(c.capability_evidence ?? {}).length} requested capabilities
          </div>
          <div className="font-semibold">{projectName(c.project)}</div>
          {c.feature && <div className="truncate text-xs text-zinc-500">{c.feature}</div>}
        </div>
        {c.confidence ? (
          <Badge tone={BAND_TONE[c.confidence.band]} title={`Suggested approach: ${reco.label}`}>
            {c.confidence.label}
          </Badge>
        ) : (
          <Badge tone={reco.tone}>{reco.label}</Badge>
        )}
        <StatusBadge status={c.evidence_status} />
      </summary>
      <div className="space-y-4 border-t border-zinc-100 p-4 dark:border-zinc-800">
        {c.confidence && (
          <div className="text-xs text-zinc-500">
            Suggested approach: <span className="font-medium text-zinc-700 dark:text-zinc-300">{reco.label}</span>
            {c.confidence.reasons.length > 0 && (
              <ul className="mt-1 list-disc pl-5">
                {c.confidence.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            )}
          </div>
        )}
        {c.guard_notes.map((n) => (
          <p key={n} className="flex items-start gap-1.5 rounded-lg bg-amber-50 px-2.5 py-1.5 text-xs text-amber-900 dark:bg-amber-950 dark:text-amber-300">
            <ShieldAlert className="mt-px h-3.5 w-3.5 shrink-0" /> Safety check: {n}
          </p>
        ))}
        {c.rationale && <p className="text-sm leading-relaxed text-zinc-700 dark:text-zinc-300">{c.rationale}</p>}
        <ReusablePieces records={c.features ?? []} onOpenFile={onOpenFile} />
        <div className="grid gap-4 md:grid-cols-2">
          <PointList title="What matches" points={c.similarities} onCite={onCite} tone="text-emerald-700 dark:text-emerald-400" />
          <PointList title="Gaps to close" points={c.gaps} onCite={onCite} tone="text-rose-700 dark:text-rose-400" />
          <PointList title="Risks" points={c.risks} onCite={onCite} tone="text-amber-700 dark:text-amber-400" />
          <PointList title="Questions for the team" points={c.compatibility_questions} onCite={onCite} tone="text-zinc-600 dark:text-zinc-400" />
        </div>
        {files.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-xs text-zinc-500">Evidence files in the catalog ({files.length})</summary>
            <ul className="mt-1 grid gap-0.5 sm:grid-cols-2">
              {files.map((f) => (
                <li key={f.path} className="truncate">
                  <button onClick={() => onOpenFile(f)} className="font-mono text-xs text-zinc-700 hover:underline dark:text-zinc-300" title={f.path}>
                    {fileName(f.path)}
                  </button>{" "}
                  <span className="text-[11px] text-zinc-400">{f.evidence_type}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </details>
  );
}

function RequestApproval({ review, onDone }: { review: ReviewInfo; onDone: (r: ReviewInfo) => void }) {
  const { user } = useUser();
  const options = review.requestable;
  const [project, setProject] = useState(options.find((o) => o.id === review.requested_project)?.id ?? options[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chosen = options.find((o) => o.id === project);
  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.requestReview(user, review.run_id, project);
      if (res.review) onDone(res.review);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-2 rounded-lg border border-zinc-300 bg-zinc-50 px-3 py-2.5 text-sm dark:border-zinc-700 dark:bg-zinc-900">
      <div className="flex items-start gap-2">
        <Send className="mt-0.5 h-4 w-4 shrink-0 text-zinc-500" />
        <span>
          <strong>Draft suggestion.</strong> Want your team to build on it? Ask your lead to approve it first. Nothing is sent until
          you do.
        </span>
      </div>
      {options.length === 0 ? (
        <p className="pl-6 text-xs text-zinc-500">None of your projects has a lead set up, so there is no one to send it to.</p>
      ) : (
        <div className="flex flex-wrap items-center gap-2 pl-6">
          {options.length > 1 && (
            <select
              id={`request-project-${review.run_id}`}
              value={project}
              onChange={(e) => setProject(e.target.value)}
              className="rounded-lg border border-zinc-300 bg-white px-2 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-950"
              aria-label="Your project"
            >
              {options.map((o) => (
                <option key={o.id} value={o.id}>
                  For {o.name}
                </option>
              ))}
            </select>
          )}
          <button
            onClick={send}
            disabled={busy || !project}
            className="inline-flex items-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-zinc-700 disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-900"
          >
            {busy ? "Sending…" : `Request approval from ${chosen?.leads.join(", ") ?? "your lead"}`}
          </button>
        </div>
      )}
      {error && <p className="pl-6 text-xs text-rose-700 dark:text-rose-400">{error}</p>}
    </div>
  );
}

function ReviewBanner({ status: initialStatus, review: initial }: { status: string; review?: ReviewInfo | null }) {
  const { projectName, user } = useUser();
  const [review, setReview] = useState(initial);
  const status = review?.status ?? initialStatus;
  // Answers are kept in the browser, so refresh the review's status when an old answer is opened again.
  useEffect(() => {
    if (!initial?.run_id) return;
    api.review(user, initial.run_id).then((r) => r.review && setReview(r.review)).catch(() => {});
  }, [initial?.run_id, user]);
  if (review && status === "not_requested") return review.can_request ? <RequestApproval review={review} onDone={setReview} /> : null;
  const owner = review ? `${review.owners.map((o) => o.name).join(", ") || "your lead"} (lead of ${projectName(review.project)})` : "your team's lead";
  const last = review?.history.at(-1);
  const link = review && (
    <Link href={`/reviews?run=${review.run_id}`} className="ml-1 font-medium underline underline-offset-2">
      Open review
    </Link>
  );
  if (status === "approved")
    return (
      <div className="flex items-start gap-2 rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">
        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
        <span>
          <strong>Approved for reuse</strong> by {last?.reviewer ?? owner}.{last?.reason ? ` “${last.reason}”` : ""}
          {link}
        </span>
      </div>
    );
  if (status === "rejected")
    return (
      <div className="flex items-start gap-2 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-900 dark:border-rose-800 dark:bg-rose-950 dark:text-rose-200">
        <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
        <span>
          <strong>Reuse rejected</strong> by {last?.reviewer ?? owner}.{last?.reason ? ` “${last.reason}”` : ""} Don&apos;t build on this code.
          {link}
        </span>
      </div>
    );
  if (status !== "pending" && status !== "deciding") return null;
  const asked = last?.decision === "needs_more_analysis";
  return (
    <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200">
      <Clock className="mt-0.5 h-4 w-4 shrink-0" />
      <span>
        <strong>Draft, waiting for review by {owner}.</strong>{" "}
        {asked
          ? `Updated after ${last!.reviewer} asked: “${last!.reason}”.`
          : "You can read it now. Your lead decides whether the team builds on it."}
        {link}
      </span>
    </div>
  );
}

export function RecommendationView({
  rec,
  reviewStatus,
  review,
  onCite,
  onOpenFile,
}: {
  rec: Recommendation;
  reviewStatus: string;
  review?: ReviewInfo | null;
  onCite: (id: string) => void;
  onOpenFile: (c: Citation) => void;
}) {
  const { projectName } = useUser();
  const top = rec.candidates[0];
  return (
    <div className="space-y-4">
      {top || rec.verdict ? (
        <Verdict rec={rec} top={top} name={top ? projectName(top.project) : ""} />
      ) : (
        <p className="text-sm text-zinc-500">No matching work found in projects you can access.</p>
      )}
      <ReviewBanner key={review?.run_id ?? "none"} status={review?.status ?? reviewStatus} review={review} />
      {rec.candidates.length > 0 && <Matrix candidates={rec.candidates} />}
      {rec.requirement_summary && (
        <details className="rounded-xl border border-zinc-200 bg-white p-4 text-sm dark:border-zinc-800 dark:bg-zinc-900">
          <summary className="cursor-pointer text-xs font-semibold uppercase tracking-wide text-zinc-500">How I understood the requirement</summary>
          <p className="mt-2 leading-relaxed">{rec.requirement_summary}</p>
        </details>
      )}
      {rec.candidates.map((c, i) => (
        <CandidateCard key={c.project} c={c} rank={i + 1} open={i === 0} onCite={onCite} onOpenFile={onOpenFile} />
      ))}
    </div>
  );
}
