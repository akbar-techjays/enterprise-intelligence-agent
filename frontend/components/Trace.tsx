import type { TraceStep } from "@/lib/types";

export function Trace({ steps, latencyMs, errors }: { steps: TraceStep[]; latencyMs: number; errors: string[] }) {
  return (
    <details className="text-xs text-zinc-500">
      <summary className="cursor-pointer select-none">
        Agent trace · {steps.length} steps · {(latencyMs / 1000).toFixed(1)}s{errors.length ? ` · ${errors.length} fallback(s)` : ""}
      </summary>
      <ol className="mt-2 space-y-1 border-l border-zinc-200 pl-3 dark:border-zinc-800">
        {steps.map((s, i) => {
          const { node, ...rest } = s;
          return (
            <li key={i}>
              <span className="font-mono text-zinc-800 dark:text-zinc-200">{node}</span>{" "}
              <span className="font-mono">{Object.keys(rest).length ? JSON.stringify(rest) : ""}</span>
            </li>
          );
        })}
      </ol>
      {errors.map((e) => (
        <p key={e} className="mt-1 text-amber-700 dark:text-amber-400">
          {e}
        </p>
      ))}
    </details>
  );
}
