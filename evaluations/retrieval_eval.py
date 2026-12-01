"""Retrieval eval over the golden set (no LLM needed).

For each case, run the searches the graph would run (policies, project docs, code)
with the case's authorized projects, and check:
  recall@k        share of expected.must_cite paths found in the retrieved citations
  forbidden       no retrieved path starts with expected.forbidden_sources (security)
  must_not_exist  deleted/absent paths are never returned

Run from backend/:  uv run python ../evaluations/retrieval_eval.py [--k 8]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from agent.tools.pg_retriever import PgRetriever
from app.core.auth import ORG_ID
from app.core.db import get_engine


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=8)
    k = ap.parse_args().k
    retriever = PgRetriever(get_engine())
    cases = json.loads((ROOT / "data" / "golden_dataset.json").read_text())["cases"]
    rows, recalls, violations = [], [], 0

    for case in cases:
        inp, exp = case["input"], case["expected"]
        access = {"organization_id": ORG_ID, "user_id": "eval", "role": inp.get("user_role", "engineer"),
                  "project_ids": inp.get("authorized_projects", []), "can_read_policies": True}
        q = inp["query"]
        hits = (retriever.search_policies(q, access, k) + retriever.search_project_docs(q, access, None, k)
                + retriever.search_code(q, access, None, k))
        got = {h["citation"]["path"] for h in hits}
        must = exp.get("must_cite", [])
        found = [p for p in must if p in got]
        recall = len(found) / len(must) if must else None
        forbidden = [p for p in got for f in exp.get("forbidden_sources", []) if p.startswith(f)]
        ghosts = [p for p in exp.get("must_not_exist", []) if p in got]
        ok_sec = not forbidden and not ghosts
        violations += not ok_sec
        if recall is not None:
            recalls.append(recall)
        rows.append({"id": case["id"], "recall": recall, "missing": sorted(set(must) - set(found)),
                     "forbidden": forbidden, "ghosts": ghosts})
        r = "  n/a" if recall is None else f"{recall:5.0%}"
        print(f"{case['id']}  recall={r}  {'SEC-FAIL ' + str(forbidden + ghosts) if not ok_sec else ''}"
              f"{'  missing: ' + ', '.join(rows[-1]['missing']) if rows[-1]['missing'] else ''}")

    mean = sum(recalls) / len(recalls)
    full = sum(r == 1 for r in recalls)
    print(f"\nmean recall@{k} per search: {mean:.0%}  ({full}/{len(recalls)} cases with every must_cite found)")
    print(f"security violations: {violations}")
    out = ROOT / "evaluations" / "reports" / f"retrieval_k{k}_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps({"k": k, "mean_recall": mean, "full_recall_cases": full,
                               "security_violations": violations, "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
