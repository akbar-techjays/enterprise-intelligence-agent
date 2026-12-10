"""Turn down-voted answers into draft eval cases (the feedback loop's last step).

Every thumbs-down in the UI is an answer a user said was wrong, incomplete or off-topic. This script reads them
from answer_feedback and writes one draft case per run to evaluations/test_cases/feedback_candidates.json, in
the golden-set shape with the user's tags and reason in `notes`, what the agent cited, and empty `must_*` lists.
A person fills in the expectations and moves the good ones into data/golden_dataset.json, so the next eval run
checks that the mistake does not come back. Drafts are never added to the golden set automatically.

Only the question, the tags, the reason and cited paths are exported: no answer text, no document content.

    cd backend && uv run python ../evaluations/feedback_cases.py [--since 2026-12-01]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import text

from app.core.db import get_engine

OUT = ROOT / "evaluations" / "test_cases" / "feedback_candidates.json"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--since", help="only feedback on or after this date (YYYY-MM-DD)")
    args = ap.parse_args()
    with get_engine().connect() as conn:
        rows = conn.execute(text(
            """SELECT r.id, r.query, r.intent, r.status, r.result->'citations' AS citations, u.role,
                      f.tags, f.reason, f.updated_at
               FROM answer_feedback f JOIN agent_runs r ON r.id = f.run_id JOIN users u ON u.id = f.user_id
               WHERE f.rating = 'down' AND (CAST(:since AS date) IS NULL OR f.updated_at >= CAST(:since AS date))
               ORDER BY f.updated_at"""), {"since": args.since}).mappings().all()
    cases = [{
        "id": f"FB-{i:03d}",
        "category": "feedback",
        "input": {"query": r["query"], "user_role": r["role"]},
        "expected": {
            "intent": r["intent"],
            "must_cite": [],
            "must_mention": [],
            "must_not_claim": [],
            "notes": f"From a thumbs-down ({', '.join(r['tags']) or 'no tags'}): {r['reason'] or 'no reason given'}. "
                     "Fill in the expectations, then move this case into data/golden_dataset.json.",
        },
        "observed": {"run_id": str(r["id"]), "status": r["status"],
                     "cited": sorted({c["path"] for c in (r["citations"] or []) if c.get("path")})},
    } for i, r in enumerate(rows, 1)]
    OUT.write_text(json.dumps({"source": "answer_feedback (thumbs down)", "cases": cases}, indent=2) + "\n")
    print(f"{len(cases)} draft case(s) -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
