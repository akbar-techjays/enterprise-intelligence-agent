"""LangGraph workflow — one orchestrated graph with specialised nodes (PRD §7.4).

  START -> guard_input (masks secrets in the question, flags rule-override attempts)
        -> understand_query (reads earlier turns of the chat from the store) -> classify_intent -> check_permissions
     POLICY_SEARCH                     -> retrieve_policies ---------------------------------> verify_evidence
     PROJECT_SEARCH / TECHNICAL        -> retrieve_projects -> search_github ----------------> verify_evidence
     FEATURE_* / REUSE / IMPACT        -> retrieve_projects -> search_github -> match_features
                                          -> compare_implementations (plans one job per candidate)
                                             => compare_candidate x N (LLM, in parallel via Send)
                                          -> merge_comparisons --------------------------------> verify_evidence
     CLARIFICATION or denied-only      -> ask_clarification -> guard_output -> remember_turn -> END
  verify_evidence -> insufficient? ask_clarification
                  -> feature intents: generate_recommendation -> human_review -> format_response
                  -> otherwise: compose_answer (LLM) -> unanswerable? ask_clarification : format_response
  format_response -> guard_output (masks secrets, re-checks every citation against the user's access)
                  -> remember_turn (saves the turn for follow-up questions)
                  -> review pending? await_review (interrupt: the requesting team's lead decides)
                        approved / rejected  -> format_response -> remember_turn -> END
                        needs_more_analysis  -> compare_implementations (with the reviewer's note) -> ...

LangGraph features this relies on:
  - conditional edges: the route depends on the question type and on the evidence found;
  - Send (map-reduce): the reuse comparison fans out to one model call per candidate and joins in
    merge_comparisons through a reducer, so three candidates take about as long as one;
  - interrupt() + checkpointer: a reuse run pauses until a lead decides, and survives a restart;
  - store: conversation memory across runs (each turn is its own thread, see agent/memory.py);
  - streaming: each node's update is sent to the UI as it finishes.

Review gate: the requester sees the recommendation at once as a draft. Pausing needs saved state, so the gate is
on only when the graph is compiled with a checkpointer (the API passes a Postgres one). Without one (tests,
evals) the run ends at the draft with review_status "pending".
"""

from __future__ import annotations

import time

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from agent.guardrails import guard_input, guard_output
from agent.memory import remember_turn
from agent.nodes.access import check_permissions
from agent.nodes.analysis import (
    await_review,
    compare_candidate,
    generate_recommendation,
    human_review,
    make_compare_implementations,
    match_features,
    merge_comparisons,
    verify_evidence,
)
from agent.nodes.answer import compose_answer
from agent.nodes.response import ask_clarification, format_response
from agent.nodes.retrieval import (
    make_retrieve_policies,
    make_retrieve_projects,
    make_search_github,
)
from agent.nodes.understanding import classify_intent, understand_query
from agent.state import FEATURE_INTENTS, EnterpriseAgentState, Intent
from agent.tools.retriever import KnowledgeRetriever, NullRetriever

# The steps that call a model, and which one. Everything else is plain code. Shown on the UI's live graph.
MODEL_NODES = {"understand_query": "Haiku", "compare_candidate": "Sonnet", "compose_answer": "Sonnet"}


def describe(graph) -> dict:
    """The compiled graph's own nodes and edges, for drawing it: straight from LangGraph, so the picture always
    matches the code. Dotted (conditional) edges are the ones code chooses between at run time."""
    g = graph.get_graph()
    nodes = [{"id": n, "kind": "start" if n == START else "end" if n == END else
              "model" if n in MODEL_NODES else "pause" if n == "await_review" else "code",
              **({"model": MODEL_NODES[n]} if n in MODEL_NODES else {})} for n in g.nodes]
    edges = [{"source": e.source, "target": e.target, "conditional": e.conditional} for e in g.edges]
    return {"nodes": nodes, "edges": edges}


def route_after_permissions(state: EnterpriseAgentState) -> str:
    intent = Intent(state["intent"])
    ents = state.get("entities", {})
    # Asked only about projects the user can't read -> refuse without retrieving.
    if ents.get("denied_projects") and not ents.get("projects"):
        return "ask_clarification"
    if intent == Intent.CLARIFICATION:
        return "ask_clarification"
    if intent == Intent.POLICY_SEARCH:
        return "retrieve_policies"
    return "retrieve_projects"


def route_after_github(state: EnterpriseAgentState) -> str:
    return "match_features" if Intent(state["intent"]) in FEATURE_INTENTS else "verify_evidence"


def route_after_verify(state: EnterpriseAgentState) -> str:
    if not state.get("evidence_sufficient"):
        return "ask_clarification"
    return "generate_recommendation" if Intent(state["intent"]) in FEATURE_INTENTS else "compose_answer"


def route_after_answer(state: EnterpriseAgentState) -> str:
    return "format_response" if state.get("answer", {}).get("answerable") else "ask_clarification"


def fan_out_comparisons(state: EnterpriseAgentState):
    """One Send per planned job: LangGraph runs them in parallel and waits for all before merge_comparisons."""
    jobs = state.get("comparison_jobs") or []
    return [Send("compare_candidate", job) for job in jobs] if jobs else "verify_evidence"


def route_after_remember(state: EnterpriseAgentState) -> str:
    return "await_review" if state.get("review_status") == "pending" else END


def route_after_review(state: EnterpriseAgentState) -> str:
    return "compare_implementations" if state.get("review_status") == "needs_more_analysis" else "format_response"


def traced(name: str, fn):
    """Run a node and add its wall time and model usage to its trace entry.

    Every trace step then shows ms, model calls, input/output tokens and the model used, so a run's cost and
    latency can be read step by step (the UI's "How I got this" and `python -m agent.cli`)."""
    from agent.llm import LLM_CALLS

    def run(state):
        calls: list[dict] = []
        token = LLM_CALLS.set(calls)
        start = time.perf_counter()
        try:
            out = fn(state) or {}
        finally:
            LLM_CALLS.reset(token)
        timing = {"ms": round((time.perf_counter() - start) * 1000, 1)}
        if calls:
            timing |= {"llm_calls": len(calls), "input_tokens": sum(c["input_tokens"] for c in calls),
                       "output_tokens": sum(c["output_tokens"] for c in calls),
                       "model": ", ".join(dict.fromkeys(c["model"] for c in calls)),
                       "calls": calls}  # each model call: model, tokens in/out, latency_ms (and error, if any)
        steps = out.get("trace") or [{"node": name}]
        out["trace"] = [{**steps[0], **timing}, *steps[1:]]
        return out

    run.__name__ = name
    return run


def build_graph(retriever: KnowledgeRetriever | None = None, checkpointer=None, store=None):
    retriever = retriever or NullRetriever()
    g = StateGraph(EnterpriseAgentState)

    def _add(graph, name, fn):
        graph.add_node(name, traced(name, fn))

    _add(g, "guard_input", guard_input)
    _add(g, "understand_query", understand_query)
    _add(g, "classify_intent", classify_intent)
    _add(g, "check_permissions", check_permissions)
    _add(g, "retrieve_policies", make_retrieve_policies(retriever))
    _add(g, "retrieve_projects", make_retrieve_projects(retriever))
    _add(g, "search_github", make_search_github(retriever))
    _add(g, "match_features", match_features)
    _add(g, "compare_implementations", make_compare_implementations(retriever))
    _add(g, "compare_candidate", compare_candidate)
    _add(g, "merge_comparisons", merge_comparisons)
    _add(g, "verify_evidence", verify_evidence)
    _add(g, "generate_recommendation", generate_recommendation)
    _add(g, "human_review", human_review)
    _add(g, "compose_answer", compose_answer)
    _add(g, "ask_clarification", ask_clarification)
    _add(g, "format_response", format_response)
    _add(g, "guard_output", guard_output)
    _add(g, "remember_turn", remember_turn)
    if checkpointer is not None:
        g.add_node("await_review", await_review)  # pauses via interrupt(); not timed

    g.add_edge(START, "guard_input")
    g.add_edge("guard_input", "understand_query")
    g.add_edge("understand_query", "classify_intent")
    g.add_edge("classify_intent", "check_permissions")
    g.add_conditional_edges(
        "check_permissions",
        route_after_permissions,
        ["ask_clarification", "retrieve_policies", "retrieve_projects"],
    )
    g.add_edge("retrieve_policies", "verify_evidence")
    g.add_edge("retrieve_projects", "search_github")
    g.add_conditional_edges("search_github", route_after_github, ["match_features", "verify_evidence"])
    g.add_edge("match_features", "compare_implementations")
    g.add_conditional_edges("compare_implementations", fan_out_comparisons, ["compare_candidate", "verify_evidence"])
    g.add_edge("compare_candidate", "merge_comparisons")
    g.add_edge("merge_comparisons", "verify_evidence")
    g.add_conditional_edges(
        "verify_evidence",
        route_after_verify,
        ["ask_clarification", "generate_recommendation", "compose_answer"],
    )
    g.add_conditional_edges("compose_answer", route_after_answer, ["format_response", "ask_clarification"])
    g.add_edge("generate_recommendation", "human_review")
    g.add_edge("human_review", "format_response")
    g.add_edge("ask_clarification", "guard_output")
    g.add_edge("format_response", "guard_output")
    g.add_edge("guard_output", "remember_turn")
    if checkpointer is not None:
        g.add_conditional_edges("remember_turn", route_after_remember, ["await_review", END])
        g.add_conditional_edges("await_review", route_after_review, ["compare_implementations", "format_response"])
    else:
        g.add_edge("remember_turn", END)

    return g.compile(checkpointer=checkpointer, store=store)
