"use client";

import { AlertTriangle, Boxes, CircleHelp, GitCompareArrows, ShieldCheck } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Mermaid } from "@/components/Mermaid";
import { Badge, ErrorBox, Spinner, type Tone } from "@/components/ui";
import { shortProject, useUser } from "@/components/UserContext";
import { api } from "@/lib/api";
import type { CardClaim, CardState, Coverage, SystemDetail, SystemSummary } from "@/lib/types";

const STATE: Record<CardState, { label: string; tone: Tone; hint: string }> = {
  current: { label: "Up to date", tone: "green", hint: "Every cited line still matches the code." },
  stale: { label: "Code changed", tone: "amber", hint: "Cited files changed after the card was written. The big picture probably holds; check specifics in the code." },
  broken: { label: "Out of date", tone: "red", hint: "Some cited code moved or disappeared. Re-run /capture-system --update." },
};

const SOURCE: Record<CardClaim["source"], { label: string; cls: string }> = {
  code: { label: "code", cls: "bg-sky-50 text-sky-800 ring-sky-600/20 dark:bg-sky-950 dark:text-sky-300" },
  doc: { label: "doc", cls: "bg-zinc-100 text-zinc-700 ring-zinc-500/20 dark:bg-zinc-800 dark:text-zinc-300" },
  developer: { label: "team", cls: "bg-emerald-50 text-emerald-800 ring-emerald-600/20 dark:bg-emerald-950 dark:text-emerald-300" },
  not_recorded: { label: "not recorded", cls: "bg-amber-50 text-amber-900 ring-amber-600/25 dark:bg-amber-950 dark:text-amber-300" },
};

function Claim({ c }: { c: CardClaim }) {
  const s = SOURCE[c.source];
  const refs = (c.evidence ?? []).map((e) => `${e.path}:${e.lines}`);
  return (
    <span>
      {c.source === "not_recorded" ? <span className="italic text-zinc-500">{c.text || "Nobody has recorded this."}</span> : c.text}{" "}
      <span
        className={`ml-0.5 inline-flex items-center rounded px-1 py-px align-middle text-[10px] font-medium ring-1 ring-inset ${s.cls}`}
        title={refs.length ? refs.join("\n") : c.by ? `Said by ${c.by}` : undefined}
      >
        {s.label}
        {c.by ? ` · ${c.by}` : ""}
        {refs.length ? ` · ${refs.length === 1 ? refs[0].replace(/^.*\//, "") : `${refs.length} refs`}` : ""}
      </span>
    </span>
  );
}

function CoverageBar({ cov }: { cov: Coverage }) {
  const total = Object.values(cov).reduce((a, b) => a + b, 0) || 1;
  const parts: [keyof Coverage, string][] = [
    ["code", "bg-sky-500"],
    ["doc", "bg-zinc-400"],
    ["developer", "bg-emerald-500"],
    ["not_recorded", "bg-amber-400"],
  ];
  return (
    <div className="space-y-1">
      <div className="flex h-2 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800">
        {parts.map(([k, cls]) => (
          <span key={k} className={cls} style={{ width: `${(100 * cov[k]) / total}%` }} />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-3 text-[11px] text-zinc-500">
        <span>{cov.code} from code</span>
        <span>{cov.doc} from docs</span>
        <span>{cov.developer} from the team</span>
        <span>{cov.not_recorded} not recorded</span>
      </div>
    </div>
  );
}

function Section({ title, icon: Icon, children }: { title: string; icon?: typeof Boxes; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold">
        {Icon && <Icon className="h-4 w-4 text-zinc-500" />}
        {title}
      </h3>
      <div className="text-sm leading-relaxed text-zinc-700 dark:text-zinc-300">{children}</div>
    </section>
  );
}

function Card({ d }: { d: SystemDetail }) {
  const c = d.card;
  const st = STATE[d.state];
  return (
    <article className="space-y-6">
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={st.tone} title={st.hint}>{st.label}</Badge>
          <Badge tone={c.source.status === "reviewed" ? "green" : "gray"}>
            {c.source.status === "reviewed" ? `Reviewed by ${c.source.reviewed_by}` : "Draft: not yet reviewed by the owner"}
          </Badge>
          <Badge>{shortProject(d.project)}</Badge>
        </div>
        <h2 className="text-xl font-semibold tracking-tight">{c.system.name}</h2>
        <p className="text-xs text-zinc-500">
          {c.system.repo} · written {c.source.generated_at} by {c.source.generator}
          {c.source.commit_sha ? ` · commit ${c.source.commit_sha.slice(0, 10)}` : ""}
        </p>
        {d.state !== "current" && <p className="text-xs text-amber-700 dark:text-amber-400">{st.hint}</p>}
        <p className="text-[15px] leading-relaxed">
          <Claim c={c.system.summary} />
        </p>
        <CoverageBar cov={d.coverage} />
      </header>

      {(c.diagrams ?? []).length > 0 && (
        <Section title="Diagrams">
          <div className="grid gap-4">
            {c.diagrams!.map((g) => (
              <figure key={g.title} className="space-y-2 rounded-xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                <figcaption className="text-xs font-medium text-zinc-500">{g.title}</figcaption>
                <Mermaid source={g.source} title={g.title} />
              </figure>
            ))}
          </div>
        </Section>
      )}

      <Section title="Parts" icon={Boxes}>
        <ul className="space-y-1.5">
          {c.components.map((p) => (
            <li key={p.name}>
              <strong className="font-medium text-zinc-900 dark:text-zinc-100">{p.name}:</strong> <Claim c={p.responsibility} />
            </li>
          ))}
        </ul>
      </Section>

      {(c.runtime ?? []).length > 0 && (
        <Section title="What runs">
          <ul className="space-y-1.5">
            {c.runtime!.map((r) => (
              <li key={r.name}>
                <strong className="font-medium text-zinc-900 dark:text-zinc-100">{r.name}:</strong> <Claim c={r.what} />
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section title="How it works">
        <div className="space-y-3">
          {c.flows.map((f) => (
            <div key={f.name}>
              <div className="font-medium text-zinc-900 dark:text-zinc-100">{f.name}</div>
              <ol className="mt-1 list-decimal space-y-1 pl-5">
                {f.steps.map((s, i) => (
                  <li key={i}>
                    <Claim c={s.step} />
                  </li>
                ))}
              </ol>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Technology and why">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-left text-sm">
            <thead className="text-xs text-zinc-500">
              <tr>
                <th className="py-1 pr-3 font-medium">Technology</th>
                <th className="py-1 pr-3 font-medium">Used for</th>
                <th className="py-1 font-medium">Why</th>
              </tr>
            </thead>
            <tbody className="align-top">
              {c.stack.map((t) => (
                <tr key={t.tech} className="border-t border-zinc-100 dark:border-zinc-800">
                  <td className="py-1.5 pr-3 font-medium">{t.tech}</td>
                  <td className="py-1.5 pr-3"><Claim c={t.used_for} /></td>
                  <td className="py-1.5"><Claim c={t.why} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="Key decisions">
        <div className="space-y-3">
          {c.decisions.map((x) => (
            <details key={x.title} className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
              <summary className="cursor-pointer font-medium text-zinc-900 dark:text-zinc-100">
                {x.title}
                {x.status && x.status !== "active" ? ` (${x.status})` : ""}
                {x.why.source === "not_recorded" && <span className="ml-2 text-xs font-normal text-amber-700 dark:text-amber-400">why not recorded</span>}
              </summary>
              <dl className="mt-2 space-y-1">
                <div><dt className="inline font-medium">Problem: </dt><dd className="inline"><Claim c={x.problem} /></dd></div>
                {x.options && x.options.length > 0 && <div><dt className="inline font-medium">Options: </dt><dd className="inline">{x.options.join("; ")}</dd></div>}
                <div><dt className="inline font-medium">Chosen: </dt><dd className="inline"><Claim c={x.choice} /></dd></div>
                <div><dt className="inline font-medium">Why: </dt><dd className="inline"><Claim c={x.why} /></dd></div>
                {(x.consequences ?? []).map((q, i) => (
                  <div key={i}><dt className="inline font-medium">Consequence: </dt><dd className="inline"><Claim c={q} /></dd></div>
                ))}
              </dl>
            </details>
          ))}
        </div>
      </Section>

      {(c.drift ?? []).length > 0 && (
        <Section title="Where the docs and the code disagree" icon={GitCompareArrows}>
          <div className="space-y-2">
            {c.drift!.map((x) => (
              <div key={x.topic} className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 dark:border-amber-900/60 dark:bg-amber-950/30">
                <div className="font-medium text-zinc-900 dark:text-zinc-100">{x.topic}</div>
                <div><span className="font-medium">Docs: </span><Claim c={x.docs_say} /></div>
                <div><span className="font-medium">Code: </span><Claim c={x.code_says} /></div>
                <div className="text-zinc-500">{x.impact}</div>
              </div>
            ))}
          </div>
        </Section>
      )}

      {((c.limits ?? []).length > 0 || (c.security ?? []).length > 0) && (
        <Section title="Limits and gotchas" icon={AlertTriangle}>
          <ul className="list-disc space-y-1 pl-5">
            {(c.limits ?? []).map((l, i) => (
              <li key={i}><Claim c={l} /></li>
            ))}
          </ul>
        </Section>
      )}

      {(c.security ?? []).length > 0 && (
        <Section title="Security model" icon={ShieldCheck}>
          <ul className="list-disc space-y-1 pl-5">
            {c.security!.map((l, i) => (
              <li key={i}><Claim c={l} /></li>
            ))}
          </ul>
        </Section>
      )}

      {(c.reusable_pieces ?? []).length > 0 && (
        <Section title="Reusable pieces">
          <ul className="space-y-1">
            {c.reusable_pieces!.map((p) => (
              <li key={p.name}>
                <strong className="font-medium text-zinc-900 dark:text-zinc-100">{p.name}</strong>{" "}
                <span className="text-zinc-500">({p.unit}, {p.reuse_type.replace("_", " ")})</span>{" "}
                <code className="rounded bg-zinc-100 px-1 text-xs dark:bg-zinc-800">{p.usage}</code>{" "}
                <span className="font-mono text-xs text-zinc-500">{p.location.path}:{p.location.lines}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {(c.open_questions ?? []).length > 0 && (
        <Section title="Open questions for the team" icon={CircleHelp}>
          <ul className="list-disc space-y-1 pl-5">
            {c.open_questions!.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </Section>
      )}

      {(c.not_covered ?? []).length > 0 && (
        <Section title="Not covered by this card">
          <ul className="list-disc space-y-1 pl-5 text-zinc-500">
            {c.not_covered!.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </Section>
      )}
    </article>
  );
}

function SystemsInner() {
  const { user } = useUser();
  const params = useSearchParams();
  const router = useRouter();
  const selected = params.get("project");
  const [list, setList] = useState<SystemSummary[] | null>(null);
  const [detail, setDetail] = useState<SystemDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.systems(user).then(setList).catch((e) => setError(e.message));
  }, [user]);

  useEffect(() => {
    setDetail(null);
    setError(null);
    const want = selected ?? list?.[0]?.project;
    if (!want) return;
    api
      .system(user, want)
      .then(setDetail)
      .catch((e) => setError(e.status === 404 ? "There is no system card for this project, or you can't see it." : e.message));
  }, [user, selected, list]);

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-8 md:flex-row">
      <aside className="flex shrink-0 flex-col gap-4 md:w-72">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-semibold tracking-tight">
            <Boxes className="h-5 w-5" /> Systems
          </h1>
          <p className="mt-1 text-sm text-zinc-500">
            How each system is built and why, from its system card. Every line says whether it comes from the code, a doc, the team, or is not recorded.
          </p>
        </div>
        {list === null && !error && <Spinner label="Loading systems" />}
        {list && list.length === 0 && (
          <p className="text-sm text-zinc-500">
            No system cards for your projects yet. A team adds one by running <code className="font-mono">/capture-system</code> in its repository.
          </p>
        )}
        <ul className="space-y-1">
          {(list ?? []).map((s) => {
            const on = (selected ?? list?.[0]?.project) === s.project;
            return (
              <li key={s.project}>
                <button
                  onClick={() => router.push(`/systems?project=${s.project}`)}
                  aria-current={on ? "true" : undefined}
                  className={`flex w-full flex-col gap-1 rounded-lg border px-3 py-2.5 text-left transition ${
                    on ? "border-zinc-400 bg-white shadow-sm dark:border-zinc-600 dark:bg-zinc-900" : "border-transparent hover:border-zinc-200 hover:bg-white dark:hover:border-zinc-800 dark:hover:bg-zinc-900"
                  }`}
                >
                  <span className="text-sm font-medium">{s.name}</span>
                  <span className="flex flex-wrap items-center gap-1.5 text-xs text-zinc-500">
                    <Badge tone={STATE[s.state].tone}>{STATE[s.state].label}</Badge>
                    {shortProject(s.project)} · {s.drift} doc/code mismatches · {s.open_questions} open questions
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </aside>
      <section className="min-w-0 flex-1">
        {error && <ErrorBox message={error} />}
        {!detail && !error && list && list.length > 0 && <Spinner label="Loading the card" />}
        {detail && <Card d={detail} />}
      </section>
    </div>
  );
}

export default function SystemsPage() {
  return (
    <Suspense fallback={<div className="p-8"><Spinner label="Loading systems" /></div>}>
      <SystemsInner />
    </Suspense>
  );
}
