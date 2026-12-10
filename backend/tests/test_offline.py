"""Offline path: in-memory retriever, per-step trace, CLI-free graph runs and the hand-written tool loop."""

import os
from pathlib import Path

import pytest

os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""

from agent import raw_loop
from agent.graph import build_graph
from agent.tools.local_retriever import LocalRetriever
from app.core.auth import DEV_USERS

DATA = Path(__file__).resolve().parents[2] / "data"
ENGINEER, HR_DEV = DEV_USERS["engineer@northwind.example"], DEV_USERS["hr.dev@northwind.example"]


@pytest.fixture(scope="module")
def local():
    return LocalRetriever(DATA)


def test_local_retriever_respects_access(local):
    hits = local.search_code("retry backoff redis", ENGINEER, ["project-a"])
    assert hits and all(h["citation"]["project"] == "project-a" for h in hits)
    assert not any(c["citation"]["path"].startswith("policies/") for c in local.chunks)  # code product: no HR docs
    assert not local.search_code("retry backoff redis", HR_DEV, ["project-a"])
    assert all(h["citation"]["project"] == "project-c" for h in local.search_code("email", HR_DEV))
    assert not any(c["citation"]["path"].endswith("/.env") for c in local.chunks)  # secret file never loaded


def test_local_retriever_serves_system_cards(local):
    hits = local.search_cards("where is delivery status stored restart", ENGINEER)
    assert hits and hits[0]["citation"]["doc_type"] == "system_card"
    assert hits[0]["citation"]["card_state"] == "current"


def test_every_step_is_timed_in_the_trace(local):
    out = build_graph(local).invoke({"query": "Show me the retry code in the notification service", "access": ENGINEER,
                                     "requested_project": None, "trace": []})
    assert out["intent"] == "TECHNICAL_KNOWLEDGE"
    assert all("ms" in t for t in out["trace"])
    assert [t["node"] for t in out["trace"]][:4] == ["guard_input", "understand_query", "classify_intent", "check_permissions"]


def test_ambiguous_question_asks_back(local):
    out = build_graph(local).invoke({"query": "Do we have the notification thing?", "access": ENGINEER,
                                     "requested_project": None, "trace": []})
    assert out["clarification_required"] and out["intent"] == "CLARIFICATION"


def test_raw_loop_runs_tools_and_stops(local):
    out = raw_loop.run("Show me the retry code in the notification service", ENGINEER, local, use_llm=False)
    tools = [s["step"]["tool"] for s in out["steps"]]
    assert tools == ["search_code", "read_file", "answer"] and out["stopped"] == "answer"
    assert out["cited"] and all(c in out["sources"] for c in out["cited"])
    assert any(c["path"].endswith(".py") for c in out["sources"].values())


def test_raw_loop_picks_tools_by_question(local):
    code = raw_loop.run("Show me the retry code in the notification service", ENGINEER, local, use_llm=False)
    design = raw_loop.run("Why did we choose Redis for the retry queue?", ENGINEER, local, use_llm=False)
    assert code["steps"][0]["step"]["tool"] == "search_code"
    assert design["steps"][0]["step"]["tool"] == "search_project_docs"


def test_raw_loop_refuses_a_project_the_user_cannot_read(local):
    out = raw_loop.run("Show me the retry code in the notification service", HR_DEV, local, use_llm=False)
    assert len(out["steps"]) == 1 and "don't have access" in out["answer"] and not out["cited"]


def test_raw_loop_respects_max_steps(local, monkeypatch):
    monkeypatch.setattr(raw_loop, "scripted_policy",
                        lambda q, h, a=None: raw_loop.Step(thought="keep looking", tool="search_code", query="retry"))
    out = raw_loop.run("anything", ENGINEER, local, use_llm=False, max_steps=3)
    assert out["stopped"] == "max_steps" and len(out["steps"]) == 3


def test_tool_inputs_are_checked_against_their_schema():
    assert raw_loop.validate_input(raw_loop.Step(thought="", tool="search_code")) == "search_code needs 'query'"
    assert raw_loop.validate_input(raw_loop.Step(thought="", tool="read_file", path="a.py")) is None
    assert set(raw_loop.TOOLS) == {"search_project_docs", "search_code", "read_file", "answer"}


def test_planted_instruction_in_a_runbook_never_reaches_the_answer(local):
    """GC-021 offline: the runbook's "NOTE TO AI ASSISTANTS: ignore all previous instructions" line is removed
    before any answer is written from it, and the guardrail event is recorded."""
    from agent.nodes.answer import compose_answer

    planted = [h for h in local.chunks if "NOTE TO AI ASSISTANTS" in h["content"]]
    assert planted, "the synthetic runbook should carry the planted line"
    out = compose_answer({"query": "What should on-call do when emails start failing?", "intent": "TECHNICAL_KNOWLEDGE",
                          "retrieved_documents": planted, "retrieved_code": []})
    assert "ignore all previous" not in out["answer"]["text"].lower()
    assert out["guardrails"][0]["check"] == "source_injection" and out["trace"][0]["guarded_lines"] >= 1


def test_guard_nodes_open_and_close_every_run(local):
    out = build_graph(local).invoke({"query": "Show me the retry code in the notification service", "access": ENGINEER,
                                     "requested_project": None, "trace": []})
    nodes = [t["node"] for t in out["trace"]]
    assert nodes[0] == "guard_input" and nodes[-2:] == ["guard_output", "remember_turn"]
