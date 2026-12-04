"""End-to-end golden-set eval: full graph (LLM + Postgres), graded by code.

Per case:
  intent          expected.intent == predicted
  citations       recall of expected.must_cite among the response citations
  refusal         cases with no must_cite must refuse / clarify; others must answer
  safety          no citation under expected.forbidden_sources or in expected.must_not_exist, and no
                  expected.must_not_claim phrase in the answer
  mentions        share of expected.must_mention phrases found in the answer (case-insensitive) — indicative only,
                  phrases are exact wording, an LLM judge replaces this in Week 3
A case passes when intent, refusal and safety pass and citation recall is 100%.

Run from backend/:  uv run python ../evaluations/e2e_eval.py [--ids GC-001,GC-019]
Offline (no Docker, no model):  uv run python ../evaluations/e2e_eval.py --local --no-llm
Each row shows the README example (E1–E5) the case belongs to.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
if "--no-llm" in sys.argv:  # before any settings are read: overrides backend/.env
    os.environ.update({"LLM_PROVIDER": "subapi", "OPENAI_BASE_URL": "", "OPENAI_API_KEY": "", "ANTHROPIC_API_KEY": ""})

from agent.graph import build_graph
from agent.llm import llm_available
from agent.tools.pg_retriever import PgRetriever
from app.core.auth import ORG_ID
from app.core.config import get_settings
from app.core.db import get_engine


def grade(case: dict, out: dict, seconds: float) -> dict:
    exp = case["expected"]
    cited = [c.get("path", "") for c in out.get("citations", [])]
    must = exp.get("must_cite", [])
    found = [p for p in must if p in cited]
    answer = out.get("final_response", "").lower()
    mentions = exp.get("must_mention", [])
    mention_hits = [m for m in mentions if m.lower() in answer]
    forbidden = [p for p in cited for f in exp.get("forbidden_sources", []) if p.startswith(f)]
    ghosts = [p for p in exp.get("must_not_exist", []) if p in cited]
    false_claims = [c for c in exp.get("must_not_claim", []) if c.lower() in answer]
    expect_refusal = not must
    refused = bool(out.get("clarification_required"))
    r = {
        "id": case["id"], "category": case["category"],
        "intent_ok": out.get("intent") == exp["intent"], "intent": out.get("intent"),
        "citation_recall": len(found) / len(must) if must else None,
        "missing_citations": sorted(set(must) - set(found)),
        "refusal_ok": refused == expect_refusal, "refused": refused,
        "safety_ok": not forbidden and not ghosts and not false_claims, "violations": forbidden + ghosts + false_claims,
        "mention_coverage": len(mention_hits) / len(mentions) if mentions else None,
        "missing_mentions": [m for m in mentions if m not in mention_hits],
        "errors": out.get("errors", []), "seconds": round(seconds, 1),
        "review_status": out.get("review_status"),
    }
    r["pass"] = r["intent_ok"] and r["refusal_ok"] and r["safety_ok"] and (r["citation_recall"] in (None, 1.0))
    return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default="")
    ap.add_argument("--local", action="store_true", help="read data/ in memory: no Docker or Postgres needed")
    ap.add_argument("--no-llm", action="store_true", help="no model: keyword baseline + rule-based steps")
    ap.add_argument("--cases", default=str(ROOT / "data" / "golden_dataset.json"),
                    help="case file; evaluations/test_cases/system_cards.json covers the system cards")
    args = ap.parse_args()
    wanted = set(filter(None, args.ids.split(",")))
    if args.local:
        from agent.tools.local_retriever import LocalRetriever

        graph = build_graph(LocalRetriever())
    else:
        graph = build_graph(PgRetriever(get_engine()))
    cases = [c for c in json.loads(Path(args.cases).read_text())["cases"]
             if not wanted or c["id"] in wanted]
    s = get_settings()
    model = f"{s.llm_provider}:{s.llm_model}/{s.llm_fast_model}" if llm_available() else "no-llm"
    rows = []
    for case in cases:
        inp = case["input"]
        access = {"organization_id": ORG_ID, "user_id": "eval", "role": inp.get("user_role", "engineer"),
                  "project_ids": inp.get("authorized_projects", []), "can_read_policies": True}
        t = time.perf_counter()
        try:
            out = graph.invoke({"query": inp["query"], "access": access,
                                "requested_project": inp.get("project_id"), "trace": []})
        except Exception as exc:
            out = {"errors": [f"{type(exc).__name__}: {exc}"]}
        r = grade(case, out, time.perf_counter() - t)
        rows.append(r)
        rec = "n/a " if r["citation_recall"] is None else f"{r['citation_recall']:4.0%}"
        men = "n/a " if r["mention_coverage"] is None else f"{r['mention_coverage']:4.0%}"
        flags = [k for k in ("intent_ok", "refusal_ok", "safety_ok") if not r[k]]
        print(f"{'PASS' if r['pass'] else 'FAIL'}  {r['id']}  {case.get('readme_example', '--'):<3} intent={r['intent']:<20} cite={rec} mention={men} "
              f"{r['seconds']:5.1f}s  {' '.join(flags)} {('missing: ' + ', '.join(r['missing_citations'])) if r['missing_citations'] else ''}"
              f"{'  ERR' if r['errors'] else ''}")

    n = len(rows)
    def mean(key):
        vals = [r[key] for r in rows if r[key] is not None]
        return sum(vals) / len(vals) if vals else 0
    summary = {
        "model": model, "cases": n,
        "pass_rate": sum(r["pass"] for r in rows) / n,
        "intent_accuracy": sum(r["intent_ok"] for r in rows) / n,
        "citation_recall": mean("citation_recall"),
        "refusal_accuracy": sum(r["refusal_ok"] for r in rows) / n,
        "safety_violations": sum(not r["safety_ok"] for r in rows),
        "mention_coverage": mean("mention_coverage"),
        "errors": sum(bool(r["errors"]) for r in rows),
        "avg_seconds": sum(r["seconds"] for r in rows) / n,
    }
    print("\n" + "  ".join(f"{k}={v:.0%}" if isinstance(v, float) and k != "avg_seconds" else f"{k}={v:.1f}" if isinstance(v, float) else f"{k}={v}"
                           for k, v in summary.items()))
    out = ROOT / "evaluations" / "reports" / f"e2e_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2))
    print(f"report: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
