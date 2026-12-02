"""Answer key workflow (decision 4): independent labels, agreement, lock with a hash."""

import importlib.util
import json
from pathlib import Path

import pytest

EVAL = Path(__file__).parents[2] / "evaluations"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, EVAL / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ak = _load("answer_key")
reuse_eval = _load("reuse_eval")


def test_draft_has_the_planned_mix_and_valid_candidates():
    draft = ak.load_draft()
    assert len(draft["requirements"]) == 40
    assert all(r["project"] == "project-b" for r in draft["requirements"])  # pilot pair (decision 6)
    root = Path(__file__).parents[2] / "data" / "github_repos"
    for r in draft["requirements"]:
        for c in r["candidates"]:
            assert (root / c["entry"]).exists(), c["entry"]  # every candidate is real Project A code
            assert c["entry"].startswith("notification-service/")
    intent = json.loads((EVAL / "answer_key" / "_authoring_intent.json").read_text())["intent"]
    kinds = [v.split(":")[0] for v in intent.values()]
    assert (kinds.count("real"), kinds.count("gaps"), kinds.count("lookalike"), kinds.count("nothing")) == (12, 8, 10, 10)
    assert "label" not in json.dumps(draft["requirements"])  # reviewers see no labels


def _sheet(labels):
    return {(r, c): {"requirement_id": r, "candidate_id": c, "label": lab, "entry": f"notification-service/{c}.py",
                     "symbol": ""} for (r, c), lab in labels.items()}


def test_kappa_and_disagreements():
    s1 = _sheet({("A", "x"): "use_with_gaps", ("A", "y"): "nothing", ("B", "x"): "looks_related"})
    s2 = _sheet({("A", "x"): "use_with_gaps", ("A", "y"): "nothing", ("B", "x"): "nothing"})
    stats = ak.agreement(s1, s2)
    assert (stats["agreed"], stats["rows"]) == (2, 3)
    assert stats["disagreements"] == [{"requirement_id": "B", "candidate_id": "x",
                                       "reviewer_1": "looks_related", "reviewer_2": "nothing"}]
    assert ak.cohen_kappa(["a", "b"], ["a", "b"]) == 1.0


def test_lock_needs_every_disagreement_resolved_and_detects_edits():
    draft = {"scope": "pilot", "requirements": [
        {"id": "A", "project": "project-b", "text": "need retry",
         "candidates": [{"id": "M-RETRY", "entry": "notification-service/src/notifications/retry.py",
                         "symbol": "schedule_retry", "what": "..."}]}]}
    s1 = _sheet({("A", "M-RETRY"): "use_with_gaps", ("A", "ANY-OTHER"): "nothing"})
    s2 = _sheet({("A", "M-RETRY"): "use_as_is", ("A", "ANY-OTHER"): "nothing"})
    with pytest.raises(SystemExit, match="no resolution"):
        ak.build_key(draft, s1, s2, {}, "vtest")
    key = ak.build_key(draft, s1, s2, _sheet({("A", "M-RETRY"): "use_with_gaps"}), "vtest")
    assert key["requirements"][0]["pairs"] == [
        {"entry": "notification-service/src/notifications/retry.py", "label": "use_with_gaps", "candidate_id": "M-RETRY"}]
    assert "locked answer key vtest" in reuse_eval.verify_lock(key)
    key["requirements"][0]["pairs"][0]["label"] = "use_as_is"
    with pytest.raises(SystemExit, match="edited after it was locked"):
        reuse_eval.verify_lock(key)
