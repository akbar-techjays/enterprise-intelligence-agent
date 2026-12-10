"""Offline graph tests (no LLM key, fixture retriever). Run: uv run pytest"""

import os

import pytest

os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""

from agent.graph import build_graph
from app.core.auth import DEV_USERS

ENGINEER = DEV_USERS["engineer@northwind.example"]
HR_DEV = DEV_USERS["hr.dev@northwind.example"]


class FixtureRetriever:
    """Tiny in-memory stand-in honouring the access contract."""

    FEATURES = [
        {"project": "project-a", "name": "Notification Service", "capabilities": ["email", "sms", "retry", "delivery_tracking", "notification"],
         "citation": {"source_type": "code", "evidence_type": "implementation", "project": "project-a",
                      "path": "github_repos/notification-service/src/notifications/retry.py", "title": "retry.py"}},
        {"project": "project-c", "name": "SMTP Mailer", "capabilities": ["email", "notification"],
         "citation": {"source_type": "readme", "evidence_type": "documentation", "project": "project-c",
                      "path": "github_repos/hr-portal/README.md", "title": "hr-portal README"}},
    ]

    def search_project_docs(self, query, access, projects=None, k=8):
        return []

    def search_cards(self, query, access, projects=None, k=4):
        return []

    def search_code(self, query, access, projects=None, k=8):
        if "retry code" not in query.lower() or "project-a" not in access["project_ids"]:
            return []
        return [{"content": "MAX_ATTEMPTS = 5", "citation": {
            "source_type": "code", "evidence_type": "implementation", "project": "project-a", "title": "retry.py",
            "path": "github_repos/notification-service/src/notifications/retry.py", "status": "current"}}]

    def find_features(self, capabilities, access, exclude_project=None, query=None, terms=None):
        return [f for f in self.FEATURES if f["project"] in access["project_ids"]]


@pytest.fixture
def graph():
    return build_graph(FixtureRetriever())


def run(graph, query, access=ENGINEER, project=None):
    return graph.invoke({"query": query, "access": access, "requested_project": project, "trace": []})


def test_code_question_cites_the_code(graph):
    out = run(graph, "Show me the retry code in the notification service")
    assert out["intent"] == "TECHNICAL_KNOWLEDGE"
    assert out["citations"][0]["path"].endswith("retry.py")


def test_hr_question_is_out_of_scope(graph):
    out = run(graph, "How many days a week can I work from home?")
    assert out["intent"] == "CLARIFICATION" and out["clarification_required"]
    assert "code and systems only" in out["final_response"] and out["citations"] == []


def test_feature_discovery_ranks_project_a_and_marks_c_documented_only(graph):
    out = run(graph, "Build a notification service with email, SMS, retry handling and delivery tracking", project="project-b")
    cands = {c["project"]: c for c in out["recommendation"]["candidates"]}
    assert out["recommendation"]["candidates"][0]["project"] == "project-a"
    assert cands["project-a"]["evidence_status"] == "implementation_found"
    assert cands["project-c"]["evidence_status"] == "documented_only"  # README alone != implementation
    assert out["review_status"] == "pending"


def test_unauthorized_project_is_refused_without_retrieval(graph):
    out = run(graph, "Show me the retry code in Project A", access=HR_DEV)
    assert out["clarification_required"]
    assert "access" in out["final_response"]
    assert not any(t["node"].startswith(("retrieve", "search")) for t in out["trace"])


def test_no_evidence_says_so():
    out = run(build_graph(), "Have we implemented retry handling before?")
    assert out["clarification_required"]
    assert "evidence" in out["final_response"]


def test_repo_and_product_names_resolve_to_projects():
    from agent.projects import resolve_projects

    assert resolve_projects(["notification-service", "HR Portal", "Project B", "mystery-app"]) == (
        ["project-a", "project-c", "project-b"], ["mystery-app"])


def test_repo_name_in_query_is_not_treated_as_denied(graph):
    out = run(graph, "Show the retry code in hr-portal", access=HR_DEV)
    assert not out["entities"]["denied_projects"]
    out = run(graph, "Show the retry code in notification-service", access=HR_DEV)
    assert out["entities"]["denied_projects"] == ["project-a"]


def test_vague_feature_request_asks_for_clarification():
    from agent.nodes.understanding import classify_intent

    base = {"intent": "FEATURE_DISCOVERY", "requested_project": None, "trace": []}
    vague = classify_intent({**base, "intent_confidence": 0.6, "entities": {"capabilities": ["notification"], "projects": []}})
    assert vague["intent"] == "CLARIFICATION" and vague["clarification_question"]
    specific = classify_intent({**base, "intent_confidence": 0.6, "entities": {"capabilities": ["sms"], "projects": []}})
    assert specific["intent"] == "FEATURE_DISCOVERY"
    confident = classify_intent({**base, "intent_confidence": 0.85, "entities": {"capabilities": ["notification"], "projects": []}})
    assert confident["intent"] == "FEATURE_DISCOVERY"


def test_stream_endpoint_emits_steps_then_result(monkeypatch):
    import json

    from fastapi.testclient import TestClient

    from app.api import routes
    from app.main import app

    monkeypatch.setattr(routes, "get_graph", lambda: build_graph(FixtureRetriever()))
    monkeypatch.setattr(routes, "current_access", lambda: ENGINEER)
    app.dependency_overrides[routes.current_access] = lambda: ENGINEER
    try:
        with TestClient(app).stream("POST", "/api/v1/assistant/stream", json={"query": "Show me the retry code in the notification service"}) as r:
            body = "".join(r.iter_text())
    finally:
        app.dependency_overrides.clear()
    events = [blk.split("\n") for blk in body.strip().split("\n\n")]
    names = [e[0].removeprefix("event: ") for e in events]
    assert names[0] == "step" and names[-1] == "result"
    result = json.loads(events[-1][1].removeprefix("data: "))
    assert result["details"]["kind"] == "answer" and result["citations"]


def _candidate(project):
    return {"project": project, "feature": "Retry", "sources": [], "capability_evidence": {}, "features": [],
            "matched_capabilities": ["retry"], "missing_capabilities": []}


def test_compare_retries_a_stub_then_falls_back(monkeypatch):
    """A schema-valid stub (an empty assessment) is a failed call, never an answer: retried once, then labelled."""
    from agent.nodes import analysis

    calls = []

    class StubLLM:
        def structured(self, **kw):
            calls.append(1)
            empty = analysis.CandidateAssessment(project="project-a", similarities=[], gaps=[], risks=[],
                                                 compatibility_questions=[], recommendation="investigate",
                                                 rationale=" ", next_steps=[])
            return analysis.CandidateComparison(requirement_summary="placeholder", assessment=empty)

    monkeypatch.setattr(analysis, "llm_available", lambda: True)
    monkeypatch.setattr(analysis, "get_llm", lambda: StubLLM())
    state = {"query": "need retry", "candidates": [_candidate("project-a")], "access": {}}
    plan = analysis.compare_implementations(state, retriever=None)
    assert [j["project"] for j in plan["comparison_jobs"]] == ["project-a"]
    one = analysis.compare_candidate(plan["comparison_jobs"][0])
    assert len(calls) == 2 and one["candidate_assessments"][0]["ok"] is False
    merged = analysis.merge_comparisons({**state, **plan, "candidate_assessments": one["candidate_assessments"]})
    assert merged["comparison_results"][0]["fallback"] and merged["trace"][0]["source"] == "rules_fallback"
    assert "requirement_summary" not in merged


def test_reuse_comparison_runs_one_parallel_call_per_candidate(monkeypatch):
    """compare_implementations plans one job per candidate; LangGraph Send runs them side by side and
    merge_comparisons joins them. Each call sees only its own candidate, and ids it was not given are dropped."""
    import threading
    import time

    from agent.nodes import analysis

    seen, threads = [], set()

    class FakeLLM:
        def structured(self, *, user, schema, **kw):
            project = user.split('<candidate project="')[1].split('"')[0]
            seen.append(project)
            threads.add(threading.get_ident())
            time.sleep(0.2)  # long enough that a sequential run would show
            point = analysis.Point(point=f"{project} retries [S1, S99]", source_ids=["S1", "S99"])
            return schema(requirement_summary="retry with backoff", assessment=analysis.CandidateAssessment(
                project=project, similarities=[point], gaps=[], risks=[], compatibility_questions=[],
                recommendation="investigate", rationale="ok [S99]", next_steps=[]))

    monkeypatch.setattr(analysis, "llm_available", lambda: True)
    monkeypatch.setattr(analysis, "get_llm", lambda: FakeLLM())
    cands = [_candidate("project-a"), _candidate("project-c")]
    cands[0]["sources"] = [{"content": "retry code", "citation": {"path": "a/retry.py", "project": "project-a"}}]
    cands[1]["sources"] = [{"content": "retry code", "citation": {"path": "c/retry.py", "project": "project-c"}}]

    from langgraph.graph import END, START, StateGraph

    from agent.graph import fan_out_comparisons
    from agent.state import EnterpriseAgentState

    g = StateGraph(EnterpriseAgentState)
    g.add_node("compare_implementations", analysis.make_compare_implementations(None))
    g.add_node("compare_candidate", analysis.compare_candidate)
    g.add_node("merge_comparisons", analysis.merge_comparisons)
    g.add_node("verify_evidence", lambda s: {})
    g.add_edge(START, "compare_implementations")
    g.add_conditional_edges("compare_implementations", fan_out_comparisons, ["compare_candidate", "verify_evidence"])
    g.add_edge("compare_candidate", "merge_comparisons")
    g.add_edge("merge_comparisons", "verify_evidence")
    g.add_edge("verify_evidence", END)
    start = time.perf_counter()
    out = g.compile().invoke({"query": "need retry", "candidates": cands, "access": {}, "trace": []})
    took = time.perf_counter() - start

    assert sorted(seen) == ["project-a", "project-c"]
    assert len(threads) == 2 and took < 0.35  # side by side, not one after the other
    assert [r["project"] for r in out["comparison_results"]] == ["project-a", "project-c"]
    first = out["comparison_results"][0]
    assert first["similarities"][0]["source_ids"] == ["S1"] and "S99" not in first["similarities"][0]["point"]
    assert out["requirement_summary"] == "retry with backoff"


def test_describe_lists_the_compiled_graph():
    """GET /api/v1/graph draws the graph from LangGraph's own nodes and edges, so the picture matches the code."""
    from langgraph.checkpoint.memory import InMemorySaver

    from agent.graph import describe

    d = describe(build_graph(checkpointer=InMemorySaver()))
    kinds = {n["id"]: n["kind"] for n in d["nodes"]}
    assert kinds["understand_query"] == "model" and kinds["await_review"] == "pause" and kinds["verify_evidence"] == "code"
    assert {"source": "compare_implementations", "target": "compare_candidate", "conditional": True} in d["edges"]
