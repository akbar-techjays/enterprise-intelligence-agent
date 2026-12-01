"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ChunkView, Citation } from "@/lib/types";
import { Badge, ErrorBox, type Tone } from "./ui";
import { useUser } from "./UserContext";

const MARKER = /\[(S\d+(?:\s*,\s*S\d+)*)\]/g;

const TYPE_TONE: Record<string, Tone> = {
  policy: "gray",
  implementation: "blue",
  test: "green",
  decision: "gray",
  documentation: "amber",
  dependency: "gray",
};

export function sourceLabel(c: Citation): string {
  if (c.source_type === "policy" || c.doc_type === "policy") return "policy";
  if (c.evidence_type === "implementation") return "code";
  if (c.evidence_type === "documentation" && c.doc_type) return c.doc_type.replace("_", " ");
  return c.evidence_type ?? c.source_type ?? "source";
}

/** Text with [S1, S2] markers rendered as clickable chips. */
export function CitedText({ text, onCite }: { text: string; onCite: (id: string) => void }) {
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(MARKER)) {
    parts.push(text.slice(last, m.index));
    const ids = m[1].split(",").map((s) => s.trim());
    parts.push(
      <span key={`${m.index}`} className="whitespace-nowrap">
        {ids.map((id) => (
          <CiteChip key={id} id={id} onClick={() => onCite(id)} />
        ))}
      </span>,
    );
    last = (m.index ?? 0) + m[0].length;
  }
  parts.push(text.slice(last));
  return <div className="whitespace-pre-wrap leading-relaxed">{parts}</div>;
}

export function CiteChip({ id, onClick }: { id: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="mx-0.5 rounded bg-zinc-200 px-1 align-baseline font-mono text-[11px] text-zinc-800 hover:bg-zinc-300 dark:bg-zinc-700 dark:text-zinc-100 dark:hover:bg-zinc-600"
      aria-label={`Show source ${id}`}
    >
      {id}
    </button>
  );
}

export function CitationList({
  citations,
  active,
  onOpen,
}: {
  citations: Citation[];
  active?: string | null;
  onOpen: (c: Citation) => void;
}) {
  if (!citations.length) return <p className="text-sm text-zinc-500">No sources cited.</p>;
  return (
    <ul className="space-y-2">
      {citations.map((c, i) => (
        <li key={`${c.source_id ?? ""}-${c.path}-${c.lines ?? i}`}>
          <button
            type="button"
            onClick={() => onOpen(c)}
            className={`w-full rounded-lg border p-2.5 text-left text-sm transition hover:border-zinc-400 dark:hover:border-zinc-500 ${
              active && c.source_id === active
                ? "border-zinc-900 ring-1 ring-zinc-900 dark:border-zinc-100 dark:ring-zinc-100"
                : "border-zinc-200 dark:border-zinc-800"
            }`}
          >
            <div className="flex flex-wrap items-center gap-1.5">
              {c.source_id && <span className="font-mono text-xs text-zinc-500">{c.source_id}</span>}
              <Badge tone={TYPE_TONE[c.source_type === "policy" ? "policy" : c.evidence_type ?? ""] ?? "gray"}>{sourceLabel(c)}</Badge>
              {c.project && <Badge>{c.project}</Badge>}
              {c.status === "superseded" && <Badge tone="red">superseded</Badge>}
              {c.version && <span className="text-xs text-zinc-500">v{c.version}</span>}
              {c.effective_date && <span className="text-xs text-zinc-500">eff. {c.effective_date}</span>}
            </div>
            <div className="mt-1 break-all font-mono text-xs text-zinc-800 dark:text-zinc-200">
              {c.path}
              {c.lines ? `:${c.lines}` : ""}
            </div>
            {c.section && <div className="mt-0.5 truncate text-xs text-zinc-500">§ {c.section}</div>}
            {c.commit_sha && <div className="mt-0.5 font-mono text-[11px] text-zinc-400">@ {c.commit_sha.slice(0, 10)}</div>}
          </button>
        </li>
      ))}
    </ul>
  );
}

export function SourceViewer({ citation, onClose }: { citation: Citation | null; onClose: () => void }) {
  const { user } = useUser();
  const [chunk, setChunk] = useState<ChunkView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setChunk(null);
    setError(null);
    if (!citation?.chunk_id) return;
    api.chunk(user, citation.chunk_id).then(setChunk).catch((e: Error) => setError(e.message));
  }, [citation, user]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (!citation) return null;
  const start = chunk?.start_line ?? 1;
  const webUrl =
    chunk?.web_url ??
    (citation.repo_url && citation.commit_sha && citation.path_in_repo
      ? `${citation.repo_url}/blob/${citation.commit_sha}/${citation.path_in_repo}`
      : null);

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/30" onClick={onClose}>
      <aside
        role="dialog"
        aria-label="Source"
        className="flex h-full w-full max-w-2xl flex-col overflow-hidden bg-white shadow-xl dark:bg-zinc-950"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start gap-3 border-b border-zinc-200 p-4 dark:border-zinc-800">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              {citation.source_id && <span className="font-mono text-xs text-zinc-500">{citation.source_id}</span>}
              <Badge tone={TYPE_TONE[citation.evidence_type ?? ""] ?? "gray"}>{sourceLabel(citation)}</Badge>
              {citation.project && <Badge>{citation.project}</Badge>}
              {citation.status === "superseded" && (
                <Badge tone="red">superseded{citation.superseded_by ? ` by ${citation.superseded_by}` : ""}</Badge>
              )}
            </div>
            <div className="mt-1 font-medium">{citation.title}</div>
            <div className="break-all font-mono text-xs text-zinc-500">
              {citation.path}
              {citation.lines ? `:${citation.lines}` : ""}
            </div>
            {citation.section && <div className="text-xs text-zinc-500">§ {citation.section}</div>}
            <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-zinc-500">
              {citation.version && <span>version {citation.version}</span>}
              {citation.effective_date && <span>effective {citation.effective_date}</span>}
              {citation.commit_sha && <span className="font-mono">commit {citation.commit_sha.slice(0, 12)}</span>}
              {citation.branch && <span>branch {citation.branch}</span>}
            </div>
            {webUrl && (
              <div className="mt-1 break-all text-xs text-zinc-500">
                Repository link: <span className="font-mono">{webUrl}</span>{" "}
                <span className="text-zinc-400">(synthetic repo, not hosted)</span>
              </div>
            )}
          </div>
          <button onClick={onClose} className="rounded-md px-2 py-1 text-sm text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800">
            Close
          </button>
        </div>
        <div className="flex-1 overflow-auto p-4">
          {!citation.chunk_id && (
            <p className="text-sm text-zinc-500">
              File-level evidence from the feature catalog. Open the path above in the repository to read it.
            </p>
          )}
          {error && <ErrorBox message={error} />}
          {citation.chunk_id && !chunk && !error && <p className="text-sm text-zinc-500">Loading…</p>}
          {chunk && (
            <pre className="overflow-x-auto rounded-lg bg-zinc-50 p-3 text-xs leading-5 dark:bg-zinc-900">
              {chunk.content.split("\n").map((line, i) => (
                <div key={i} className="flex">
                  <span className="mr-4 w-8 shrink-0 select-none text-right text-zinc-400">{start + i}</span>
                  <code className="whitespace-pre">{line}</code>
                </div>
              ))}
            </pre>
          )}
        </div>
      </aside>
    </div>
  );
}
