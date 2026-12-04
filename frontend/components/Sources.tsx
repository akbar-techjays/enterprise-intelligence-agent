"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "@/lib/api";
import type { ChunkView, Citation } from "@/lib/types";
import { Badge, ErrorBox, type Tone } from "./ui";
import { shortProject, useUser } from "./UserContext";

const KIND: Record<string, { label: string; tone: Tone; group: string }> = {
  policy: { label: "Policy", tone: "gray", group: "Company policies" },
  implementation: { label: "Code", tone: "blue", group: "Code & tests" },
  test: { label: "Test", tone: "green", group: "Code & tests" },
  decision: { label: "Decision record", tone: "gray", group: "Project documents" },
  dependency: { label: "Config", tone: "gray", group: "Code & tests" },
  documentation: { label: "Document", tone: "amber", group: "Project documents" },
  system_card: { label: "System card", tone: "blue", group: "Project documents" },
};
const DOC_LABEL: Record<string, string> = {
  prd: "Product requirements",
  architecture: "Architecture",
  requirement: "Requirement",
  readme: "README",
  release_notes: "Changelog",
  adr: "Decision record",
};
const GROUP_ORDER = ["Company policies", "Project documents", "Code & tests"];

function kindOf(c: Citation) {
  if (c.source_type === "policy" || c.doc_type === "policy") return KIND.policy;
  return KIND[c.evidence_type ?? ""] ?? KIND.documentation;
}

export function sourceLabel(c: Citation): string {
  const k = kindOf(c);
  return (c.doc_type && DOC_LABEL[c.doc_type]) || k.label;
}

export function fileName(path: string): string {
  return path.split("/").pop() ?? path;
}

export function CiteChip({ id, onClick }: { id: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="mx-0.5 inline-flex -translate-y-px items-center rounded-md bg-indigo-50 px-1.5 align-baseline text-[11px] font-semibold text-indigo-700 ring-1 ring-inset ring-indigo-200 transition hover:bg-indigo-100 dark:bg-indigo-950 dark:text-indigo-300 dark:ring-indigo-900"
      aria-label={`Show source ${id}`}
      title="Show source"
    >
      {id.replace("S", "")}
    </button>
  );
}

function SourceCard({ c, active, onOpen }: { c: Citation; active: boolean; onOpen: () => void }) {
  const k = kindOf(c);
  return (
    <button
      type="button"
      onClick={onOpen}
      className={`w-full rounded-lg border bg-white p-2.5 text-left text-sm transition hover:border-zinc-400 dark:bg-zinc-900 dark:hover:border-zinc-500 ${
        active ? "border-sky-500 ring-1 ring-sky-500" : "border-zinc-200 dark:border-zinc-800"
      }`}
    >
      <div className="flex items-center gap-1.5">
        {c.source_id && <span className="font-mono text-[11px] text-sky-700 dark:text-sky-300">{c.source_id}</span>}
        <span className="truncate font-medium">{c.doc_type === "policy" || !c.path.includes("github_repos") ? c.title : fileName(c.path)}</span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-1">
        <Badge tone={k.tone}>{sourceLabel(c)}</Badge>
        {c.project && <Badge>{shortProject(c.project)}</Badge>}
        {c.status === "superseded" && <Badge tone="red">Superseded</Badge>}
        {c.version && <span className="text-[11px] text-zinc-500">v{c.version}</span>}
        {c.effective_date && <span className="text-[11px] text-zinc-500">· effective {c.effective_date}</span>}
      </div>
      {c.section && <div className="mt-1 truncate text-xs text-zinc-500">{c.section.split(" > ").pop()}</div>}
      <div className="mt-0.5 truncate font-mono text-[11px] text-zinc-400">
        {c.path}
        {c.lines ? `:${c.lines}` : ""}
      </div>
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
  if (!citations.length) return <p className="text-sm text-zinc-500">No sources for this answer.</p>;
  const groups = new Map<string, Citation[]>();
  for (const c of citations) {
    const g = kindOf(c).group;
    groups.set(g, [...(groups.get(g) ?? []), c]);
  }
  return (
    <div className="space-y-4">
      {GROUP_ORDER.filter((g) => groups.has(g)).map((g) => (
        <section key={g}>
          <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-zinc-500">
            {g} · {groups.get(g)!.length}
          </h4>
          <ul className="space-y-2">
            {groups.get(g)!.map((c, i) => (
              <li key={`${c.source_id ?? ""}-${c.path}-${c.lines ?? i}`}>
                <SourceCard c={c} active={!!active && c.source_id === active} onOpen={() => onOpen(c)} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function displayTitle(c: Citation) {
  return c.doc_type === "policy" || !c.path.includes("github_repos") ? (c.title ?? fileName(c.path)) : fileName(c.path);
}

/** Compact source cards under an answer: the first few, with the rest behind "more". */
export function SourceStrip({ citations, active, onOpen }: { citations: Citation[]; active?: string | null; onOpen: (c: Citation) => void }) {
  const [all, setAll] = useState(false);
  const SHOW = 3;
  const shown = all ? citations : citations.slice(0, SHOW);
  return (
    <div className="grid gap-2 sm:grid-cols-3">
      {shown.map((c, i) => {
        const on = !!active && c.source_id === active;
        return (
          <button
            key={`${c.source_id ?? ""}-${c.path}-${c.lines ?? i}`}
            type="button"
            onClick={() => onOpen(c)}
            className={`group flex min-w-0 flex-col gap-1 rounded-xl border bg-white p-2.5 text-left transition hover:border-indigo-200 hover:shadow-sm dark:bg-zinc-900 dark:hover:border-indigo-900 ${
              on ? "border-indigo-400 ring-1 ring-indigo-400" : "border-zinc-200 dark:border-zinc-800"
            }`}
            title={`${c.path}${c.lines ? `:${c.lines}` : ""}`}
          >
            <span className="flex items-center gap-1.5 text-[11px] text-zinc-500">
              {c.source_id && (
                <span className="grid h-4 min-w-4 place-items-center rounded bg-indigo-50 px-1 text-[10px] font-semibold text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">
                  {c.source_id.replace("S", "")}
                </span>
              )}
              <span className="truncate">
                {sourceLabel(c)}
                {c.project ? ` · ${shortProject(c.project)}` : ""}
              </span>
            </span>
            <span className="line-clamp-2 text-[13px] font-medium leading-snug text-zinc-800 dark:text-zinc-200">{displayTitle(c)}</span>
            <span className="mt-auto flex flex-wrap items-center gap-1 text-[11px] text-zinc-400">
              {c.status === "superseded" ? <Badge tone="red">Superseded</Badge> : c.version ? <span>v{c.version}</span> : null}
              {c.section ? (
                <span className="min-w-0 flex-1 truncate">{c.section.split(" > ").pop()}</span>
              ) : (
                c.lines && <span className="font-mono">lines {c.lines}</span>
              )}
            </span>
          </button>
        );
      })}
      {citations.length > SHOW && (
        <button
          type="button"
          onClick={() => setAll((a) => !a)}
          className="rounded-xl border border-dashed border-zinc-300 p-2.5 text-xs text-zinc-500 hover:border-zinc-400 hover:text-zinc-800 sm:col-span-3 dark:border-zinc-700 dark:hover:text-zinc-200"
        >
          {all ? "Show fewer sources" : `Show ${citations.length - SHOW} more source${citations.length - SHOW === 1 ? "" : "s"}`}
        </button>
      )}
    </div>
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
  const k = kindOf(citation);

  // Portal to <body>: an animated ancestor (the answer's fade-in) would otherwise trap this fixed panel inside it.
  return createPortal(
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30 backdrop-blur-[2px]" onClick={onClose}>
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Source"
        className="fade-up flex h-full w-full max-w-2xl flex-col overflow-hidden bg-white shadow-2xl dark:bg-zinc-950"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start gap-3 border-b border-zinc-200 p-4 dark:border-zinc-800">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              {citation.source_id && <span className="font-mono text-xs text-indigo-700 dark:text-indigo-300">{citation.source_id}</span>}
              <Badge tone={k.tone}>{sourceLabel(citation)}</Badge>
              {citation.project && <Badge>{shortProject(citation.project)}</Badge>}
              {citation.card_state && citation.card_state !== "current" && (
                <Badge tone="amber">Card {citation.card_state}: code changed since it was written</Badge>
              )}
              {citation.card_status === "draft" && <Badge>Not yet reviewed by the owner</Badge>}
              {citation.status === "superseded" && (
                <Badge tone="red">Superseded{citation.superseded_by ? ` by ${citation.superseded_by}` : ""}</Badge>
              )}
            </div>
            <div className="mt-1.5 text-base font-semibold">{citation.title}</div>
            <div className="break-all font-mono text-xs text-zinc-500">
              {citation.path}
              {citation.lines ? ` · lines ${citation.lines}` : ""}
            </div>
            {citation.section && <div className="mt-0.5 text-xs text-zinc-500">Section: {citation.section}</div>}
            {citation.doc_type === "system_card" && citation.project && (
              <Link href={`/systems?project=${citation.project}`} className="mt-1 inline-block text-xs font-medium text-indigo-700 underline underline-offset-2 dark:text-indigo-300">
                Open the full system card with diagrams
              </Link>
            )}
            <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-zinc-500">
              {citation.version && <span>Version {citation.version}</span>}
              {citation.effective_date && <span>Effective {citation.effective_date}</span>}
              {citation.commit_sha && <span className="font-mono">Commit {citation.commit_sha.slice(0, 12)}</span>}
              {citation.branch && <span>Branch {citation.branch}</span>}
            </div>
            {webUrl && (
              <div className="mt-1 break-all text-xs text-zinc-400">
                <span className="font-mono">{webUrl}</span> (synthetic repo, not hosted)
              </div>
            )}
          </div>
          <button
            onClick={onClose}
            className="rounded-md px-2 py-1 text-sm text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
            aria-label="Close source"
          >
            ✕
          </button>
        </div>
        <div className="flex-1 overflow-auto p-4">
          {!citation.chunk_id && (
            <p className="text-sm text-zinc-500">
              This file is listed as evidence in the feature catalog. Open the path above in the repository to read it.
            </p>
          )}
          {error && <ErrorBox message={error} />}
          {citation.chunk_id && !chunk && !error && <p className="text-sm text-zinc-500">Loading…</p>}
          {chunk && (
            <pre className="overflow-x-auto rounded-lg border border-zinc-200 bg-zinc-50 p-3 text-xs leading-5 dark:border-zinc-800 dark:bg-zinc-900">
              {chunk.content.split("\n").map((line, i) => (
                <div key={i} className="flex">
                  <span className="mr-4 w-8 shrink-0 select-none text-right text-zinc-400">{start + i}</span>
                  <code className={citation.doc_type === "system_card" ? "whitespace-pre-wrap break-words" : "whitespace-pre"}>{line}</code>
                </div>
              ))}
            </pre>
          )}
        </div>
      </aside>
    </div>,
    document.body,
  );
}
