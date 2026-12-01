"""Golden-dataset evaluator.

Week 1: intent-classification accuracy (works offline with the keyword baseline,
or with the LLM when ANTHROPIC_API_KEY is set).
Week 3: add retrieval@k, citation correctness, unsupported-claim checks,
latency/tokens/cost, and a --model sweep for the model-swap comparison.

Run from backend/:  uv run python ../evaluations/evaluator.py
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from agent.llm import llm_available
from agent.nodes.understanding import classify_intent, understand_query


def main() -> None:
    cases = json.loads((ROOT / "data" / "golden_dataset.json").read_text())["cases"]
    rows, correct = [], 0
    for case in cases:
        state = {"query": case["input"]["query"], "requested_project": None, "trace": []}
        state.update(understand_query(state))
        state.update(classify_intent(state))
        expected = case["expected"]["intent"]
        ok = state["intent"] == expected
        correct += ok
        rows.append({"id": case["id"], "expected": expected, "got": state["intent"], "pass": ok})
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']}  expected={expected:<20} got={state['intent']}")

    acc = correct / len(cases)
    mode = "llm" if llm_available() else "keyword_baseline"
    print(f"\nIntent accuracy ({mode}): {correct}/{len(cases)} = {acc:.0%}  (target 90%+)")
    out = ROOT / "evaluations" / "reports" / f"intent_{mode}_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps({"mode": mode, "accuracy": acc, "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
