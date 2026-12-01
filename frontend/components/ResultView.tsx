"use client";

import { useState } from "react";
import type { AgentResponse, Citation } from "@/lib/types";
import { RecommendationView } from "./Recommendation";
import { CitationList, CitedText, SourceViewer } from "./Sources";
import { Badge, Card } from "./ui";
import { Trace } from "./Trace";

/** Shared result layout: answer or recommendation on the left, cited sources on the right. */
export function ResultView({ res }: { res: AgentResponse }) {
  const [open, setOpen] = useState<Citation | null>(null);
  const byId = new Map(res.citations.filter((c) => c.source_id).map((c) => [c.source_id!, c]));
  const cite = (id: string) => {
    const c = byId.get(id);
    if (c) setOpen(c);
  };
  // The text answer ends with a plain-text "Sources:" footer; the panel shows those instead.
  const body = res.answer.split(/\n+Sources:\n/)[0];
  const cited = res.citations.filter((c) => c.source_id);

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="min-w-0 space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Badge tone="blue">{res.intent.replaceAll("_", " ").toLowerCase()}</Badge>
          {res.requested_project && <Badge>for {res.requested_project}</Badge>}
          {res.clarification_required && <Badge tone="amber">needs clarification / no evidence</Badge>}
          {res.review_status === "pending" && <Badge tone="amber">review pending</Badge>}
        </div>
        {res.recommendation ? (
          <RecommendationView rec={res.recommendation} reviewStatus={res.review_status} onCite={cite} onOpenFile={setOpen} />
        ) : (
          <Card>
            <CitedText text={body} onCite={cite} />
          </Card>
        )}
        <Trace steps={res.trace} latencyMs={res.latency_ms} errors={res.errors} />
      </div>
      <aside className="min-w-0">
        <h3 className="mb-2 text-sm font-semibold">Sources {cited.length ? `(${cited.length})` : ""}</h3>
        <CitationList citations={cited.length ? cited : res.citations} active={open?.source_id} onOpen={setOpen} />
      </aside>
      <SourceViewer citation={open} onClose={() => setOpen(null)} />
    </div>
  );
}
