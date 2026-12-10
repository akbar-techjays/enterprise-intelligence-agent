"""Ask the agent from the terminal and see the answer, the sources and the step-by-step trace.

  uv run python -m agent.cli "How many days a week can I work from home?"
  uv run python -m agent.cli --no-llm "Show me the retry code in Project A" --user hr.dev@northwind.example
  uv run python -m agent.cli --project project-b "Have we built this before, and can we reuse it? Retry failed emails with backoff"
  uv run python -m agent.cli --json "..."          # the full result as JSON
  uv run python -m agent.cli --no-llm "How many days a week can I work from home?" "and for new joiners?"
                                                   # several questions = one conversation; later ones may be follow-ups

Retriever: --local (default) reads data/ in memory, so no Docker or Postgres is needed. --pg uses the
Postgres index built by `python -m ingestion`.
Model: Claude through the configured gateway when one is set; --no-llm runs the keyword baseline and the
rule-based comparison (every step still runs and is traced).
Users (seeded): engineer@ (projects A, B, C), hr.dev@ (C only), engineer@techjays.local (real repos); domain northwind.example.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("questions", nargs="+", metavar="question",
                    help="one or more questions, asked in order in one conversation")
    ap.add_argument("--user", default="engineer@northwind.example")
    ap.add_argument("--project", default=None, help="the project asking, e.g. project-b for a reuse question")
    ap.add_argument("--no-llm", action="store_true", help="run without a model: keyword baseline + rules")
    ap.add_argument("--pg", action="store_true", help="use the Postgres index instead of reading data/ in memory")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = ap.parse_args()

    if args.no_llm:  # before any settings are read: these override backend/.env
        os.environ.update({"LLM_PROVIDER": "subapi", "OPENAI_BASE_URL": "", "OPENAI_API_KEY": "", "ANTHROPIC_API_KEY": ""})

    from agent.graph import build_graph
    from app.core.auth import DEV_USERS

    access = DEV_USERS.get(args.user)
    if access is None:
        print(f"Unknown user {args.user}. Use one of: {', '.join(DEV_USERS)}")
        return 2
    if args.pg:
        from agent.tools.pg_retriever import PgRetriever
        from app.core.db import get_engine

        retriever = PgRetriever(get_engine())
    else:
        from agent.tools.local_retriever import LocalRetriever

        retriever = LocalRetriever()

    from langgraph.store.memory import InMemoryStore

    graph = build_graph(retriever, store=InMemoryStore())  # the store carries earlier turns to follow-ups
    for n, question in enumerate(args.questions, 1):
        if n > 1:
            print("\n" + "=" * 100 + "\n")
        start = time.perf_counter()
        out = graph.invoke({"query": question, "access": access, "requested_project": args.project,
                            "conversation_id": "cli", "trace": []},
                           {"configurable": {"thread_id": f"cli-{n}"}})
        _print(args, question, out, int((time.perf_counter() - start) * 1000))
    return 0


def _print(args, question: str, out: dict, total: int) -> None:
    from agent.llm import llm_available

    if args.json:
        keep = ("intent", "final_response", "citations", "recommendation", "review_status", "trace", "errors")
        print(json.dumps({k: out.get(k) for k in keep} | {"latency_ms": total}, indent=2, default=str))
        return

    mode = "model" if llm_available() else "no model (keyword baseline + rules)"
    print(f"Question: {question}" + (f"\nRead as a follow-up: {out['query']}" if out.get("asked") else "")
          + f"\nUser: {args.user} · intent {out.get('intent')} · {mode} · "
          f"{'local' if not args.pg else 'postgres'} index\n")
    print(out.get("final_response", "").strip(), "\n")
    print("Trace")
    print(f"  {'step':<26}{'ms':>8}{'model calls':>13}{'tokens in/out':>16}  model (details on the next line)")
    tin = tout = calls = 0
    for t in out.get("trace", []):
        extra = {k: v for k, v in t.items()
                 if k not in ("node", "ms", "llm_calls", "input_tokens", "output_tokens", "model", "calls")}
        tok = f"{t.get('input_tokens', 0)}/{t.get('output_tokens', 0)}" if t.get("llm_calls") else ""
        tin, tout, calls = tin + t.get("input_tokens", 0), tout + t.get("output_tokens", 0), calls + t.get("llm_calls", 0)
        print(f"  {t['node']:<26}{t.get('ms', ''):>8}{t.get('llm_calls', '') or '':>13}{tok:>16}  {t.get('model', '')}")
        for c in t.get("calls", []):
            print(f"  {'':<26}{'':>8}{'':>13}{'':>16}    call: {c['model']} {c['input_tokens']}/{c['output_tokens']} tokens, "
                  f"{c['latency_ms']} ms{' ' + c['error'] if c.get('error') else ''}")
        if extra:
            print(f"      {json.dumps(extra, default=str)}")
    print(f"  {'total':<26}{total:>8}{calls or '':>13}{(f'{tin}/{tout}' if calls else ''):>16}")
    if out.get("errors"):
        print("\nFallbacks:", *out["errors"], sep="\n  ")


if __name__ == "__main__":
    sys.exit(main())
