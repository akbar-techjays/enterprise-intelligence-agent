"use client";

import { useEffect, useState } from "react";
import { api, type AgentGraph } from "@/lib/api";
import { shortProject } from "./UserContext";

/** One finished step of a run: from the live stream while it runs, from the trace once it is done. */
export type Visit = { node: string; ms?: number; project?: string };

export type RunStatus = "running" | "done" | "waiting";

let cached: Promise<AgentGraph> | null = null;
function loadGraph(user: string): Promise<AgentGraph> {
  cached ??= api.graph(user).catch((e) => {
    cached = null;
    throw e;
  });
  return cached;
}

// Where each node sits: [column 0–4, row]. Only the placement lives here; the nodes and edges themselves come
// from the compiled LangGraph graph (GET /api/v1/graph), so a node added in code still appears (at the bottom).
const PLACE: Record<string, [number, number]> = {
  __start__: [2, 0], guard_input: [2, 1], understand_query: [2, 2], classify_intent: [2, 3], check_permissions: [2, 4],
  retrieve_policies: [0, 5], retrieve_projects: [2, 5], search_github: [2, 6],
  match_features: [3, 7], compare_implementations: [3, 8], compare_candidate: [3, 9], merge_comparisons: [3, 10],
  verify_evidence: [1, 11], compose_answer: [0, 12], generate_recommendation: [2, 12], human_review: [2, 13],
  ask_clarification: [4, 13], format_response: [1, 14], guard_output: [1, 15], remember_turn: [2, 16], __end__: [1, 17],
  await_review: [3, 17],
};
const COL = 172, ROW = 60, W = 160, H = 38, PAD = 20;

const BOX = {
  done: "fill-emerald-50 stroke-emerald-500 dark:fill-emerald-950 dark:stroke-emerald-500",
  current: "fill-indigo-50 stroke-indigo-500 dark:fill-indigo-950 dark:stroke-indigo-400 animate-pulse",
  waiting: "fill-amber-50 stroke-amber-500 dark:fill-amber-950 dark:stroke-amber-400 animate-pulse",
  idle: "fill-white stroke-zinc-300 dark:fill-zinc-900 dark:stroke-zinc-700",
  skipped: "fill-zinc-50 stroke-zinc-200 dark:fill-zinc-900 dark:stroke-zinc-800",
} as const;
const TEXT = {
  done: "fill-emerald-900 dark:fill-emerald-100", current: "fill-indigo-900 dark:fill-indigo-100",
  waiting: "fill-amber-900 dark:fill-amber-100", idle: "fill-zinc-700 dark:fill-zinc-300", skipped: "fill-zinc-400 dark:fill-zinc-600",
} as const;
type State = keyof typeof BOX;

const secs = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`);

/** The agent's LangGraph graph with this question's path lit up: finished steps green with their time, the
 *  latest one pulsing while the run goes on, steps the route skipped dimmed, the review pause amber while it waits
 *  for the lead. Parallel calls show as stacked boxes (×N). */
export function LiveGraph({ user, visits, status }: { user: string; visits: Visit[]; status: RunStatus }) {
  const [graph, setGraph] = useState<AgentGraph | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadGraph(user).then(setGraph, (e: Error) => setError(e.message));
  }, [user]);

  if (error) return <p className="text-xs text-zinc-500">The graph could not be loaded ({error}).</p>;
  if (!graph) return <p className="text-xs text-zinc-400">Loading the graph…</p>;
  return <GraphSvg graph={graph} visits={visits} status={status} />;
}

export function GraphSvg({ graph, visits, status }: { graph: AgentGraph; visits: Visit[]; status: RunStatus }) {
  // Placement, with any node the layout does not know appended below.
  const pos = new Map<string, [number, number]>();
  let extra = 18;
  for (const n of graph.nodes) pos.set(n.id, PLACE[n.id] ?? [4, extra++]);
  const rows = Math.max(...[...pos.values()].map(([, r]) => r)) + 1;
  const width = 4 * COL + W + 2 * PAD + 24;
  const height = (rows - 1) * ROW + H + 2 * PAD;
  const at = (id: string) => {
    const [c, r] = pos.get(id)!;
    return { x: PAD + c * COL, y: PAD + r * ROW };
  };

  // The route actually taken: consecutive steps joined by a real edge (repeats of a parallel step collapse).
  const runs = new Map<string, Visit[]>();
  for (const v of visits) runs.set(v.node, [...(runs.get(v.node) ?? []), v]);
  const order = visits.map((v) => v.node).filter((n, i, a) => i === 0 || a[i - 1] !== n);
  if (order.length) order.unshift("__start__");
  if (status === "done" && order.length) order.push("__end__");
  if (status === "waiting" && order[order.length - 1] !== "await_review") order.push("await_review");
  const taken = new Set(order.slice(1).map((n, i) => `${order[i]}>${n}`));
  const reached = new Set(order);
  const latest = order[order.length - 1];
  const state = (id: string): State =>
    id === "await_review" && status === "waiting" ? "waiting"
    : status === "running" && id === latest ? "current"
    : reached.has(id) ? "done"
    : status === "running" ? "idle" : "skipped";

  const edgePath = (s: string, t: string) => {
    const a = at(s), b = at(t);
    if (b.y > a.y) {
      const x1 = a.x + W / 2, y1 = a.y + H, x2 = b.x + W / 2, y2 = b.y, dy = (y2 - y1) / 2;
      return `M${x1} ${y1} C${x1} ${y1 + dy} ${x2} ${y2 - dy} ${x2} ${y2}`;
    }
    // A loop back (the lead asks for more analysis): out of the right side, up the margin, into the right side.
    const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x + W, y2 = b.y + H / 2, out = width - 6;
    return `M${x1} ${y1} C${out} ${y1} ${out} ${y2} ${x2} ${y2}`;
  };

  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <svg viewBox={`0 0 ${width} ${height}`} className="mx-auto h-auto w-full max-w-[720px]" role="img"
          aria-label="The agent's LangGraph graph with this question's path highlighted">
          <defs>
            {(["on", "off"] as const).map((k) => (
              <marker key={k} id={`lg-arrow-${k}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M0 0L10 5L0 10z" className={k === "on" ? "fill-emerald-500" : "fill-zinc-300 dark:fill-zinc-700"} />
              </marker>
            ))}
          </defs>
          {graph.edges.map((e) => {
            const on = taken.has(`${e.source}>${e.target}`);
            return (
              <path key={`${e.source}>${e.target}`} d={edgePath(e.source, e.target)} fill="none"
                className={on ? "stroke-emerald-500" : "stroke-zinc-300 dark:stroke-zinc-700"}
                strokeWidth={on ? 2.25 : 1} strokeDasharray={e.conditional ? "4 3" : undefined}
                markerEnd={`url(#lg-arrow-${on ? "on" : "off"})`} />
            );
          })}
          {graph.nodes.map((n) => {
            const { x, y } = at(n.id);
            const st = state(n.id);
            const mine = runs.get(n.id) ?? [];
            const ms = Math.max(0, ...mine.map((r) => r.ms ?? 0));
            const name = n.kind === "start" ? "question" : n.kind === "end" ? "answer" : n.id;
            const facts = [
              n.kind === "model" ? `${n.model}${mine.length > 1 ? ` ×${mine.length} parallel` : ""}` : mine.length > 1 ? `×${mine.length}` : null,
              ms ? secs(ms) : null,
              mine.length === 1 && mine[0].project ? shortProject(mine[0].project) : null,
              n.id === "await_review" && status === "waiting" ? "waiting for lead" : null,
            ].filter(Boolean).join(" · ");
            const round = n.kind === "start" || n.kind === "end" ? H / 2 : 6;
            const stack = Math.min(mine.length, 3) - 1;
            return (
              <g key={n.id}>
                {Array.from({ length: Math.max(stack, 0) }, (_, i) => stack - i).map((k) => (
                  <rect key={k} x={x + 6 * k} y={y - 5 * k} width={W} height={H} rx={round} className={BOX[st]} strokeWidth={1} />
                ))}
                {n.kind === "pause" ? (
                  <polygon points={`${x + 10},${y} ${x + W - 10},${y} ${x + W},${y + H / 2} ${x + W - 10},${y + H} ${x + 10},${y + H} ${x},${y + H / 2}`}
                    className={BOX[st]} strokeWidth={st === "waiting" ? 2.5 : 1.25} />
                ) : (
                  <rect x={x} y={y} width={W} height={H} rx={round} className={BOX[st]} strokeWidth={st === "current" ? 2.5 : 1.25} />
                )}
                {n.kind === "model" && <rect x={x + 3} y={y + 3} width={W - 6} height={H - 6} rx={4} fill="none" className={BOX[st]} strokeWidth={1} />}
                <text x={x + W / 2} y={facts ? y + 16 : y + H / 2 + 4} textAnchor="middle" fontSize="11" fontWeight="600" className={TEXT[st]}>{name}</text>
                {facts && <text x={x + W / 2} y={y + 29} textAnchor="middle" fontSize="9" className={TEXT[st]}>{facts}</text>}
              </g>
            );
          })}
        </svg>
      </div>
      <ul className="flex flex-wrap justify-center gap-x-4 gap-y-1 text-[11px] text-zinc-500">
        <li><Swatch c="bg-emerald-500" /> ran for this question</li>
        {status === "running" && <li><Swatch c="bg-indigo-500" /> latest step</li>}
        {status === "waiting" && <li><Swatch c="bg-amber-500" /> waiting for the lead</li>}
        <li><Swatch c="bg-zinc-300 dark:bg-zinc-700" /> {status === "running" ? "not reached yet" : "skipped by the route"}</li>
        <li>double border = calls Claude (Haiku or Sonnet) · hexagon = pause · dashed = code chooses at run time</li>
      </ul>
    </div>
  );
}

function Swatch({ c }: { c: string }) {
  return <span className={`mr-1 inline-block h-2 w-2 rounded-full align-middle ${c}`} />;
}
