"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { CiteChip } from "./Sources";

const MARKER = /\[(S\d+(?:\s*,\s*S\d+)*)\]/g;

/** Markdown answer with [S1, S2] markers turned into clickable source chips. */
export function Markdown({ text, onCite }: { text: string; onCite: (id: string) => void }) {
  const linked = text.replace(MARKER, (_, ids: string) =>
    ids
      .split(",")
      .map((id) => `[${id.trim()}](#cite-${id.trim()})`)
      .join(""),
  );
  return (
    <div className="answer text-[15px] leading-relaxed text-zinc-800 dark:text-zinc-200">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => {
            if (href?.startsWith("#cite-")) {
              const id = href.slice(6);
              return <CiteChip id={id} onClick={() => onCite(id)} />;
            }
            return (
              <a href={href} target="_blank" rel="noreferrer" className="underline">
                {children}
              </a>
            );
          },
          code: ({ children }) => (
            <code className="rounded bg-zinc-100 px-1 py-0.5 font-mono text-[13px] dark:bg-zinc-800">{children}</code>
          ),
        }}
      >
        {linked}
      </ReactMarkdown>
    </div>
  );
}
