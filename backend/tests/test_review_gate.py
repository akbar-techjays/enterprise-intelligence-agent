"""Review gate: a reuse run pauses for the requesting team's lead, then resumes on their decision."""

import os

import pytest

os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent.graph import build_graph
from agent.nodes.analysis import human_review
from tests.test_graph import ENGINEER, FixtureRetriever

REQUIREMENT = "Build a notification service with email, SMS, retry handling and delivery tracking"


@pytest.fixture
def gated():
    return build_graph(FixtureRetriever(), checkpointer=InMemorySaver())


def start(graph, thread="t1", query=REQUIREMENT):
    cfg = {"configurable": {"thread_id": thread}}
    out = graph.invoke({"query": query, "access": ENGINEER, "requested_project": "project-b", "trace": []}, cfg)
    return out, cfg


def test_draft_is_shown_and_run_pauses_for_the_source_owner(gated):
    out, cfg = start(gated)
    assert out["review_status"] == "pending"
    assert out["review"]["project"] == "project-b"  # the requesting team's lead decides
    assert out["review"]["source_project"] == "project-a"
    assert "draft, waiting for review by the lead of E-commerce Platform" in out["final_response"]
    assert out["recommendation"]["candidates"]  # the requester already has the full recommendation
    assert gated.get_state(cfg).next == ("await_review",)


def test_approve_finishes_the_run(gated):
    _, cfg = start(gated)
    out = gated.invoke(Command(resume={"decision": "approved", "reason": "ok", "reviewer": "Owner A"}), cfg)
    assert out["review_status"] == "approved"
    assert "approved for reuse by Owner A" in out["final_response"]
    assert gated.get_state(cfg).next == ()
    assert [h["decision"] for h in out["review_history"]] == ["approved"]


def test_reject_finishes_the_run(gated):
    _, cfg = start(gated)
    out = gated.invoke(Command(resume={"decision": "rejected", "reason": "Being retired", "reviewer": "Owner A"}), cfg)
    assert out["review_status"] == "rejected"
    assert "Do not reuse this" in out["final_response"] and "Being retired" in out["final_response"]


def test_needs_more_analysis_reruns_the_comparison_and_waits_again(gated):
    _, cfg = start(gated)
    out = gated.invoke(Command(resume={"decision": "needs_more_analysis", "reason": "Can they call the API?",
                                       "reviewer": "Owner A"}), cfg)
    nodes = [t["node"] for t in out["trace"]]
    assert nodes[nodes.index("await_review") + 1] == "compare_implementations"
    assert out["review_status"] == "pending" and out["review"]["round"] == 2
    assert out["human_feedback"] == "Can they call the API?"
    assert gated.get_state(cfg).next == ("await_review",)


def test_unknown_decision_is_refused(gated):
    _, cfg = start(gated)
    with pytest.raises(ValueError):
        gated.invoke(Command(resume={"decision": "ship it"}), cfg)


def test_no_strong_match_needs_no_review():
    out = human_review({"recommendation": {"verdict": {"band": "none", "label": "No strong match", "project": None}}})
    assert out["review_status"] == "not_required"


def test_without_a_checkpointer_the_run_ends_at_the_draft():
    out = build_graph(FixtureRetriever()).invoke(
        {"query": REQUIREMENT, "access": ENGINEER, "requested_project": "project-b", "trace": []})
    assert out["review_status"] == "pending" and "await_review" not in [t["node"] for t in out["trace"]]
