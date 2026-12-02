"""The reuse scorer (decision 5) grades finding and judging separately."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("reuse_eval", Path(__file__).parents[2] / "evaluations" / "reuse_eval.py")
reuse_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reuse_eval)

REQ = {"id": "R1", "pairs": [
    {"entry": "notification-service/src/notifications/retry.py", "label": "use_with_gaps"},
    {"entry": "notification-service/src/notifications/api.py", "symbol": "POST /v1/notifications", "label": "use_with_gaps"},
    {"entry": "hr-portal/src/mailer/smtp_sender.py", "label": "looks_related"},
]}


def rec(path, section=None):
    return {"location": {"path": f"github_repos/{path}", "section": section}}


def test_finding_and_judging_are_separate():
    out = {"verdict": {"band": "high"}, "candidates": [
        {"project": "project-a", "confidence": {"band": "high"},
         "features": [rec("notification-service/src/notifications/retry.py"),
                      rec("notification-service/src/notifications/api.py", "GET /v1/notifications/{id}")]},
        {"project": "project-c", "confidence": {"band": "high"}, "features": [rec("hr-portal/src/mailer/smtp_sender.py")]},
    ]}
    r = reuse_eval.grade(REQ, out)
    assert (r["found"], r["positives"]) == (1, 2)  # the POST endpoint was not listed, only GET
    s = reuse_eval.summarize([r])
    assert s["finding_recall_at_8"] == 0.5
    assert s["judging_precision"] == 0.5  # project-c is a look-alike picked with confidence
    assert s["lookalike_false_yes"] == 1.0


def test_nothing_case_wants_no_strong_match():
    r = reuse_eval.grade({"id": "R2", "pairs": []}, {"verdict": {"band": "none"}, "candidates": []})
    assert reuse_eval.summarize([r])["nothing_said_no_strong_match"] == 1.0
    assert reuse_eval.summarize([r])["judging_precision"] is None  # no confident picks, nothing to grade


def test_pilot_scores_project_b_against_project_a_only():
    reqs = [{"id": "B", "project": "project-b", "pairs": REQ["pairs"]},
            {"id": "C", "project": "project-c", "pairs": REQ["pairs"]}]
    pilot = reuse_eval.scope(reqs, pilot=True)
    assert [r["id"] for r in pilot] == ["B"]
    assert {p["entry"].split("/")[0] for p in pilot[0]["pairs"]} == {"notification-service"}  # hr-portal label dropped
    assert reuse_eval.scope(reqs, pilot=False) == reqs
