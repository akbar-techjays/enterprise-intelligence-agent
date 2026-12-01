"use client";

import type { Candidate, Citation, Point, Recommendation } from "@/lib/types";
import { CiteChip } from "./Sources";
import { Badge, Card, StatusBadge, type Tone } from "./ui";

const RECO: Record<string, { label: string; tone: Tone }> = {
  reuse_as_is: { label: "Reuse as-is", tone: "green" },
  extend: { label: "Reuse and extend", tone: "green" },
  reuse_pattern: { label: "Reuse the pattern", tone: "blue" },
  build_new: { label: "Build new", tone: "red" },
  investigate: { label: "Investigate first", tone: "amber" },
};

function PointList({ title, points, onCite }: { title: string; points: Point[]; onCite: (id: string) => void }) {
  if (!points.length) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">{title}</h4>
      <ul className="list-disc space-y-1 pl-5 text-sm">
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

function CandidateCard({
  c,
  rank,
  onCite,
  onOpenFile,
}: {
  c: Candidate;
  rank: number;
  onCite: (id: string) => void;
  onOpenFile: (c: Citation) => void;
}) {
  const reco = RECO[c.recommendation] ?? { label: c.recommendation, tone: "gray" as Tone };
  const files = c.evidence.filter((e) => !e.source_id);
  return (
    <Card>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="text-xs text-zinc-500">
            #{rank} · {c.project} · match {Math.round(c.score * 100)}%
          </div>
          <div className="font-semibold">{c.feature ?? c.project}</div>
        </div>
        <Badge tone={reco.tone}>{reco.label}</Badge>
        <StatusBadge status={c.evidence_status} />
      </div>

      {Object.keys(c.capability_evidence).length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {Object.entries(c.capability_evidence).map(([cap, e]) => (
            <span
              key={cap}
              title={e.paths.join("\n") || "no evidence"}
              className="inline-flex items-center gap-1 rounded-md border border-zinc-200 px-1.5 py-0.5 text-xs dark:border-zinc-700"
            >
              <span className="font-medium">{cap.replace("_", " ")}</span>
              <StatusBadge status={e.status} />
            </span>
          ))}
        </div>
      )}

      {c.guard_notes.map((n) => (
        <p key={n} className="mt-3 rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-900 dark:bg-amber-950 dark:text-amber-300">
          Guard: {n}
        </p>
      ))}
      {c.rationale && <p className="mt-3 text-sm text-zinc-700 dark:text-zinc-300">{c.rationale}</p>}

      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <PointList title="Similar" points={c.similarities} onCite={onCite} />
        <PointList title="Gaps" points={c.gaps} onCite={onCite} />
        <PointList title="Risks" points={c.risks} onCite={onCite} />
        <PointList title="Open questions" points={c.compatibility_questions} onCite={onCite} />
      </div>

      {files.length > 0 && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-xs text-zinc-500">Catalog evidence files ({files.length})</summary>
          <ul className="mt-1 space-y-0.5">
            {files.map((f) => (
              <li key={f.path}>
                <button onClick={() => onOpenFile(f)} className="font-mono text-xs text-zinc-700 hover:underline dark:text-zinc-300">
                  {f.path}
                </button>{" "}
                <span className="text-xs text-zinc-400">{f.evidence_type}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}

export function RecommendationView({
  rec,
  reviewStatus,
  onCite,
  onOpenFile,
}: {
  rec: Recommendation;
  reviewStatus: string;
  onCite: (id: string) => void;
  onOpenFile: (c: Citation) => void;
}) {
  return (
    <div className="space-y-3">
      {reviewStatus === "pending" && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200">
          <strong>Pending engineering review.</strong> These are candidates with evidence, not approved reuse decisions.
        </div>
      )}
      {rec.requirement_summary && (
        <Card>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">Requirement as understood</h3>
          <p className="text-sm">{rec.requirement_summary}</p>
        </Card>
      )}
      {rec.candidates.length === 0 && <p className="text-sm text-zinc-500">No candidates found in projects you can access.</p>}
      {rec.candidates.map((c, i) => (
        <CandidateCard key={c.project} c={c} rank={i + 1} onCite={onCite} onOpenFile={onOpenFile} />
      ))}
    </div>
  );
}
