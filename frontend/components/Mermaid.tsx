"use client";

import { useEffect, useId, useState } from "react";

/** Renders one Mermaid diagram. Mermaid is loaded only when a diagram is on screen, and follows the colour scheme. */
export function Mermaid({ source, title }: { source: string; title: string }) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const [svg, setSvg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const dark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
    import("mermaid")
      .then(async ({ default: mermaid }) => {
        mermaid.initialize({ startOnLoad: false, theme: dark ? "dark" : "neutral", securityLevel: "strict", fontFamily: "inherit" });
        const out = await mermaid.render(`m${id}`, source);
        if (!cancelled) setSvg(out.svg);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [id, source]);

  if (error)
    return (
      <div className="space-y-1 text-xs text-zinc-500">
        <p>This diagram could not be drawn ({error.split("\n")[0]}). Its source:</p>
        <pre className="overflow-x-auto rounded-lg bg-zinc-50 p-3 dark:bg-zinc-900">{source}</pre>
      </div>
    );
  if (!svg) return <p className="text-xs text-zinc-400">Drawing {title}…</p>;
  // Mermaid output in strict mode, from cards that the indexer validated.
  return <div className="overflow-x-auto [&_svg]:mx-auto [&_svg]:h-auto [&_svg]:max-w-full" role="img" aria-label={title} dangerouslySetInnerHTML={{ __html: svg }} />;
}
