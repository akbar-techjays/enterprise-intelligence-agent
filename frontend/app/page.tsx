"use client";

import { BookOpen, GitCompareArrows, Lock, Recycle, RotateCcw, ShieldCheck, Workflow } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useChat, type Turn } from "@/components/ChatContext";
import { Composer, type ComposerHandle } from "@/components/Composer";
import { Logo } from "@/components/Logo";
import { Progress } from "@/components/Progress";
import { ResultView } from "@/components/ResultView";
import { ErrorBox } from "@/components/ui";
import { useUser } from "@/components/UserContext";

const SUGGESTIONS = [
  { icon: BookOpen, tag: "Policy", q: "How many days a week can I work from home?" },
  { icon: Workflow, tag: "Project", q: "What is the maximum number of retries in the Customer Notification Platform?" },
  { icon: Recycle, tag: "Reuse", q: "Can Project B reuse Project A's email integration for its order notifications?" },
  { icon: GitCompareArrows, tag: "Decision", q: "Why did we choose Redis for the notification retry queue?" },
];

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function Welcome({ onPick, children }: { onPick: (q: string) => void; children: React.ReactNode }) {
  const { currentUser, projects } = useUser();
  const first = currentUser?.name?.split(" ")[0];
  const [hello, setHello] = useState("Hello");
  useEffect(() => setHello(greeting()), []);
  return (
    <div className="fade-up">
      <div className="mb-8 text-center">
        <Logo className="mx-auto mb-5 hidden h-12 w-12 rounded-2xl sm:grid" />
        <h1 className="text-3xl font-semibold tracking-tight sm:text-[34px]">
          {hello}
          {first ? `, ${first}` : ""}
        </h1>
        <p className="mx-auto mt-3 max-w-lg text-[15px] leading-relaxed text-zinc-500">
          Ask about company policies, how a project works, or whether another team already built what you need.
        </p>
      </div>
      {children}
      <div className="mt-8">
        <SuggestionGrid onPick={onPick} />
      </div>
      <div className="mt-6 flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-xs text-zinc-500">
        <span className="flex items-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" /> Every answer links to its source
        </span>
        <span className="flex items-center gap-1.5">
          <Lock className="h-3.5 w-3.5 text-zinc-400" />
          {projects.length ? `Searching policies + ${projects.length} project${projects.length === 1 ? "" : "s"} you can access` : "Searching company policies only"}
        </span>
      </div>
    </div>
  );
}

function SuggestionGrid({ onPick }: { onPick: (q: string) => void }) {
  return (
    <div className="grid gap-2.5 sm:grid-cols-2">
      {SUGGESTIONS.map((s) => (
        <button
          key={s.q}
          onClick={() => onPick(s.q)}
          className="group flex items-start gap-3 rounded-xl border border-zinc-200 bg-white p-3.5 text-left transition hover:-translate-y-px hover:border-indigo-200 hover:shadow-sm dark:border-zinc-800 dark:bg-zinc-900 dark:hover:border-indigo-900"
        >
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-zinc-100 text-zinc-600 transition group-hover:bg-indigo-50 group-hover:text-indigo-600 dark:bg-zinc-800 dark:text-zinc-300 dark:group-hover:bg-indigo-950 dark:group-hover:text-indigo-300">
            <s.icon className="h-4 w-4" />
          </span>
          <span className="min-w-0">
            <span className="block text-[11px] font-medium uppercase tracking-wide text-zinc-400">{s.tag}</span>
            <span className="mt-0.5 block text-sm leading-snug text-zinc-700 dark:text-zinc-300">{s.q}</span>
          </span>
        </button>
      ))}
    </div>
  );
}

function TurnView({ t, onAsk, onRetry }: { t: Turn; onAsk: (q: string) => void; onRetry: () => void }) {
  const { projectName } = useUser();
  return (
    <article className="fade-up scroll-mt-6 space-y-5">
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-zinc-100 px-4 py-2.5 text-[15px] leading-relaxed text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100">
          {t.question}
          {t.project && <div className="mt-1 text-xs text-zinc-500">About {projectName(t.project)}</div>}
        </div>
      </div>
      <div className="flex gap-3">
        <Logo className="mt-0.5 hidden h-7 w-7 sm:grid" />
        <div className="min-w-0 flex-1">
          {t.running && <Progress steps={t.steps} label="Getting started" />}
          {t.error && (
            <div className="space-y-2">
              <ErrorBox message={t.error} />
              <button onClick={onRetry} className="flex items-center gap-1.5 text-xs text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200">
                <RotateCcw className="h-3.5 w-3.5" /> Try again
              </button>
            </div>
          )}
          {t.res && <ResultView res={t.res} onAsk={onAsk} />}
        </div>
      </div>
    </article>
  );
}

export default function AskPage() {
  const { active, running, ask, stop } = useChat();
  const { projects } = useUser();
  const [project, setProject] = useState("");
  const composer = useRef<ComposerHandle>(null);
  const lastRef = useRef<HTMLDivElement>(null);
  const turns = active?.turns ?? [];

  useEffect(() => {
    if (project && !projects.some((p) => p.id === project)) setProject("");
  }, [projects, project]);

  // Bring the newest question to the top; its progress and answer appear below it.
  useEffect(() => {
    lastRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [turns.length, active?.id]);

  useEffect(() => composer.current?.focus(), [active?.id]);

  const send = (q: string, p = project) => ask(q, p);

  if (!turns.length) {
    return (
      <div className="flex min-h-full flex-col">
        <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col justify-center px-4 py-8 sm:py-10">
          <Welcome onPick={(q) => send(q)}>
            <Composer ref={composer} large onSubmit={send} onStop={stop} running={running} project={project} onProject={setProject} />
          </Welcome>
        </div>
        <Disclaimer />
      </div>
    );
  }

  return (
    <div className="flex min-h-full flex-col">
      <div className="mx-auto w-full max-w-3xl flex-1 space-y-10 px-4 pb-8 pt-8">
        {turns.map((t, i) => (
          <div key={t.id} ref={i === turns.length - 1 ? lastRef : undefined} className="scroll-mt-6">
            <TurnView t={t} onAsk={(q) => send(q)} onRetry={() => send(t.question, t.project)} />
          </div>
        ))}
        <div className="h-[30vh]" aria-hidden />
      </div>
      <div className="sticky bottom-0 bg-gradient-to-t from-[var(--background)] from-70% to-transparent pt-6">
        <div className="mx-auto w-full max-w-3xl px-4">
          <Composer
            ref={composer}
            onSubmit={send}
            onStop={stop}
            running={running}
            project={project}
            onProject={setProject}
            placeholder="Ask another question…"
          />
        </div>
        <Disclaimer />
      </div>
    </div>
  );
}

function Disclaimer() {
  return (
    <p className="px-4 pb-3 pt-2 text-center text-[11px] text-zinc-400">
      Each question is answered on its own from cited sources. Reuse suggestions need engineering review. Demo data: fictional company.
    </p>
  );
}
