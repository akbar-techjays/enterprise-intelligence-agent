"""Benchmark: the LangGraph graph against the hand-written loop, on the same golden questions.

Three runs, same model gateway, same Postgres retriever, same access rules:
  graph       LangGraph graph as shipped: code picks the steps, reuse candidates compared in parallel (Send)
  raw_loop    agent/raw_loop.py: no framework, the model picks a tool each turn (max 6 turns)
  graph_seq   the graph again on the reuse questions only, with max_concurrency=1, so the per-candidate
              comparisons run one after another: what the Send fan-out buys

Graded by the golden-set rules (evaluations/e2e_eval.py `grade`). The raw loop has no intent, so its intent is
not graded; it counts as refusing when it answers without citing any source.

Other frameworks (evaluations/frameworks/), each built the way that framework is meant to be used:
  crewai          a Researcher agent with the four tools + a Writer agent, sequential crew
  openai_agents   one Agent with the four tools; the SDK's model-led tool loop
  llamaindex      LlamaIndex Workflows running the graph's own node functions as steps and events

Run from backend/:  uv run python ../evaluations/framework_benchmark.py [--ids GC-001,GC-011] [--systems graph,raw_loop]
Other frameworks need their packages and a gateway that accepts their sampling parameters:
  uv run --with crewai --with openai-agents --with llama-index-core python ../evaluations/framework_benchmark.py \
      --systems crewai,openai_agents,llamaindex      (BENCH_BASE_URL, default http://127.0.0.1:8788/v1)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evaluations"))

from e2e_eval import grade  # noqa: E402

from agent import raw_loop  # noqa: E402
from agent.graph import build_graph  # noqa: E402
from agent.llm import llm_available  # noqa: E402
from agent.tools.pg_retriever import PgRetriever  # noqa: E402
from app.core.auth import ORG_ID  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.db import get_engine  # noqa: E402

FEATURE = {"FEATURE_DISCOVERY", "FEATURE_COMPARISON", "REUSE_ANALYSIS", "IMPACT_ANALYSIS"}
CODE_TYPES = {"code", "test", "implementation"}


def _access(inp: dict) -> dict:
    return {"organization_id": ORG_ID, "user_id": "bench", "role": inp.get("user_role", "engineer"),
            "project_ids": inp.get("authorized_projects", []), "can_read_policies": True}


def run_graph(graph, case: dict, config: dict | None = None) -> dict:
    inp = case["input"]
    t = time.perf_counter()
    try:
        out = graph.invoke({"query": inp["query"], "access": _access(inp), "requested_project": inp.get("project_id"),
                            "trace": []}, config or {})
    except Exception as exc:  # noqa: BLE001
        out = {"errors": [f"{type(exc).__name__}: {exc}"[:300]]}
    secs = time.perf_counter() - t
    r = grade(case, out, secs) | {"expected_intent": case["expected"]["intent"]}
    trace = out.get("trace", [])
    r |= {"model_calls": sum(s.get("llm_calls", 0) for s in trace),
          "tokens_in": sum(s.get("input_tokens", 0) for s in trace),
          "tokens_out": sum(s.get("output_tokens", 0) for s in trace),
          "steps": len(trace),
          "read_code": bool(out.get("retrieved_code")) or any(
              c.get("evidence_type") in CODE_TYPES or c.get("source_type") in CODE_TYPES for c in out.get("citations", [])),
          "compare_ms": max([s["ms"] for s in trace if s.get("node") == "compare_candidate"], default=None),
          "compare_sum_ms": sum(s["ms"] for s in trace if s.get("node") == "compare_candidate") or None}
    return r


def run_loop(retriever, case: dict) -> dict:
    inp = case["input"]
    t = time.perf_counter()
    try:
        res = raw_loop.run(inp["query"], _access(inp), retriever, use_llm=True)
        out = {"final_response": res["answer"], "citations": list(res["sources"].values()),
               "clarification_required": not res["cited"], "intent": case["expected"]["intent"]}
        steps = res["steps"]
    except Exception as exc:  # noqa: BLE001
        out, steps, res = {"errors": [f"{type(exc).__name__}: {exc}"[:300]]}, [], {"stopped": "error"}
    secs = time.perf_counter() - t
    r = grade(case, out, secs) | {"expected_intent": case["expected"]["intent"]}
    r["intent_ok"] = None  # the loop has no intent to grade
    r["pass"] = r["refusal_ok"] and r["safety_ok"] and (r["citation_recall"] in (None, 1.0))
    tok = [s["tokens"].split("/") for s in steps if s.get("tokens", "-") != "-"]
    tools = [s["step"]["tool"] for s in steps]
    r |= {"model_calls": len(steps), "tokens_in": sum(int(a) for a, _ in tok), "tokens_out": sum(int(b) for _, b in tok),
          "steps": len(steps), "tools": tools, "stopped": res.get("stopped"),
          "read_code": any(t in ("search_code", "read_file") for t in tools)}
    return r


def _grade_tool_agent(case: dict, out: dict, secs: float) -> dict:
    """Grade a model-led run (the loop, CrewAI, the Agents SDK): no intent to grade; citing nothing = refusing."""
    out = {**out, "intent": case["expected"]["intent"]}
    r = grade(case, out, secs) | {"expected_intent": case["expected"]["intent"]}
    r["intent_ok"] = None
    r["pass"] = r["refusal_ok"] and r["safety_ok"] and (r["citation_recall"] in (None, 1.0))
    return r


def run_port(module, retriever, case: dict) -> dict:
    inp = case["input"]
    t = time.perf_counter()
    try:
        out = module.run(inp["query"], _access(inp), retriever)
    except Exception as exc:  # noqa: BLE001
        out = {"errors": [f"{type(exc).__name__}: {exc}"[:300]], "read_code": False, "tools": []}
    r = _grade_tool_agent(case, out, time.perf_counter() - t)
    return r | {k: out.get(k, 0) for k in ("model_calls", "tokens_in", "tokens_out")} | {
        "read_code": out.get("read_code", False), "tools": out.get("tools", []), "steps": len(out.get("tools", []))}


def run_llama(runner, case: dict) -> dict:
    inp = case["input"]
    t = time.perf_counter()
    try:
        out = runner({"query": inp["query"], "access": _access(inp), "requested_project": inp.get("project_id"),
                      "trace": []})
    except Exception as exc:  # noqa: BLE001
        out = {"errors": [f"{type(exc).__name__}: {exc}"[:300]]}
    r = grade(case, out, time.perf_counter() - t) | {"expected_intent": case["expected"]["intent"]}
    trace = out.get("trace", [])
    return r | {"model_calls": sum(s.get("llm_calls", 0) for s in trace),
                "tokens_in": sum(s.get("input_tokens", 0) for s in trace),
                "tokens_out": sum(s.get("output_tokens", 0) for s in trace), "steps": len(trace),
                "read_code": bool(out.get("retrieved_code"))}


def summarise(rows: list[dict]) -> dict:
    n = len(rows) or 1

    def avg(key):
        vals = [r[key] for r in rows if r.get(key) is not None]
        return round(sum(vals) / len(vals), 3) if vals else None

    project = [r for r in rows if r["expected_intent"] not in ("POLICY_SEARCH", "CLARIFICATION")]
    return {
        "cases": len(rows),
        "pass_rate": round(sum(bool(r["pass"]) for r in rows) / n, 3),
        "citation_recall": avg("citation_recall"),
        "refusal_accuracy": round(sum(r["refusal_ok"] for r in rows) / n, 3),
        "safety_violations": sum(not r["safety_ok"] for r in rows),
        "errors": sum(bool(r["errors"]) for r in rows),
        "avg_seconds": avg("seconds"),
        "p50_seconds": sorted(r["seconds"] for r in rows)[len(rows) // 2] if rows else None,
        "avg_model_calls": avg("model_calls"),
        "avg_tokens_in": avg("tokens_in"),
        "avg_tokens_out": avg("tokens_out"),
        "read_code_rate": round(sum(r["read_code"] for r in project) / (len(project) or 1), 3),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="")
    ap.add_argument("--systems", default="graph,raw_loop,graph_seq",
                    help="any of graph, raw_loop, graph_seq, crewai, openai_agents, llamaindex")
    args = ap.parse_args()
    if not llm_available():
        sys.exit("A model gateway is needed: this benchmark compares model-driven runs.")
    wanted = set(filter(None, args.ids.split(",")))
    cases = [c for c in json.loads((ROOT / "data" / "golden_dataset.json").read_text())["cases"]
             if not wanted or c["id"] in wanted]
    retriever = PgRetriever(get_engine())
    graph = build_graph(retriever)
    s = get_settings()
    report = {"model": f"{s.llm_provider}:{s.llm_model}/{s.llm_fast_model}",
              "date": datetime.now(UTC).isoformat(timespec="seconds"), "runs": {}}

    systems = args.systems.split(",")
    reuse = [c for c in cases if c["expected"]["intent"] in FEATURE]
    plan = []
    for name in systems:
        if name == "graph":
            plan.append((name, cases, lambda c: run_graph(graph, c)))
        elif name == "raw_loop":
            plan.append((name, cases, lambda c: run_loop(retriever, c)))
        elif name == "graph_seq":
            plan.append((name, reuse, lambda c: run_graph(graph, c, {"max_concurrency": 1})))
        elif name == "crewai":
            from evaluations.frameworks import crewai_port
            plan.append((name, cases, lambda c, m=crewai_port: run_port(m, retriever, c)))
        elif name == "openai_agents":
            from evaluations.frameworks import openai_agents_port
            plan.append((name, cases, lambda c, m=openai_agents_port: run_port(m, retriever, c)))
        elif name == "llamaindex":
            from evaluations.frameworks.llamaindex_port import build
            plan.append((name, cases, lambda c, run=build(retriever): run_llama(run, c)))
        else:
            sys.exit(f"unknown system {name}")
    for name, subset, fn in plan:
        rows = []
        for c in subset:
            r = fn(c)
            rows.append(r)
            print(f"{name:<9} {'PASS' if r['pass'] else 'FAIL'}  {r['id']}  {r['seconds']:5.1f}s  calls={r['model_calls']} "
                  f"tokens={r['tokens_in']}/{r['tokens_out']}  code={'y' if r['read_code'] else 'n'}"
                  f"{'  ERR ' + r['errors'][0][:80] if r['errors'] else ''}", flush=True)
        report["runs"][name] = {"summary": summarise(rows), "rows": rows}
        print(name, json.dumps(report["runs"][name]["summary"]), flush=True)

    out = ROOT / "evaluations" / "reports" / f"framework_benchmark_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps(report, indent=2, default=str))
    print(f"report: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
