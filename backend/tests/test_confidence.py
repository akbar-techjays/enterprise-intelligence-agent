"""Confidence bands (week-1 decision 5): code decides how sure the answer may sound."""

from agent.confidence import HIGH_CUTOFF, band_for, verdict

PIECE = {"name": "Redis Retry Queue", "reuse_type": "import", "location": {"path": "retry.py", "lines": "33-42"}}


def cand(**kw):
    base = {"project": "project-a", "recommendation": "extend", "score": 0.8, "evidence_status": "tests_found",
            "capability_evidence": {"retry": {"status": "tests_found"}, "push": {"status": "not_found"}},
            "features": [PIECE]}
    return base | kw


def test_confident_pick_needs_everything():
    assert band_for(cand()) == {"band": "high", "label": "Reuse with gaps", "reasons": []}
    assert band_for(cand(recommendation="reuse_as_is"))["label"] == "Reuse this"


def test_each_missing_condition_drops_to_might_be_related():
    low_score = band_for(cand(score=HIGH_CUTOFF - 0.01))
    assert low_score["band"] == "related" and "below" in low_score["reasons"][0]
    assert band_for(cand(features=[{**PIECE, "location": None}]))["band"] == "related"  # unverified piece
    assert band_for(cand(recommendation="reuse_pattern"))["band"] == "related"
    assert band_for(cand(evidence_status="documented_only"))["band"] == "related"


def test_no_strong_match():
    assert band_for(cand(recommendation="build_new"))["band"] == "none"
    assert band_for(cand(score=0.1))["band"] == "none"
    docs_only = {"retry": {"status": "documented_only"}}
    assert band_for(cand(capability_evidence=docs_only))["band"] == "none"  # a README claim is not a match


def test_verdict_is_the_best_band():
    a = cand() | {"confidence": band_for(cand())}
    c = cand(project="project-c", score=0.9, recommendation="build_new")
    c["confidence"] = band_for(c)
    assert verdict([c, a]) == {"band": "high", "label": "Reuse with gaps", "project": "project-a"}
    assert verdict([c])["label"] == "No strong match" and verdict([c])["project"] is None
    assert verdict([])["band"] == "none"


def test_request_outside_the_vocabulary_matches_nothing():
    """"PDF payslips" must not match Project A just because Project A has many capabilities."""
    from agent.nodes.analysis import match_features

    row = {"project": "project-a", "name": "Redis Retry Queue", "capabilities": ["retry", "queue"],
           "citation": {"path": "retry.py", "evidence_type": "implementation"}}
    state = {"entities": {"capabilities": ["pdf_generation", "payslip_generation"]}, "related_features": [row]}
    cand = match_features(state)["candidates"][0]
    assert cand["score"] == 0 and cand["capability_evidence"] == {}
    state["entities"]["capabilities"] = ["retry with backoff"]
    assert match_features(state)["candidates"][0]["score"] == 0.9
