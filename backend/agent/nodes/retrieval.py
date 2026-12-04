"""Retrieval nodes. Built as closures over a KnowledgeRetriever so tests and
evals can inject fixtures and Day 2 can swap in the Postgres retriever."""

from __future__ import annotations

from agent.sources import hit_key
from agent.state import FEATURE_INTENTS, EnterpriseAgentState, Intent
from agent.tools.retriever import KnowledgeRetriever


def _search_text(state: EnterpriseAgentState) -> str:
    caps = state.get("entities", {}).get("capabilities", [])
    return state["query"] + (" " + " ".join(caps) if caps else "")


def make_retrieve_policies(retriever: KnowledgeRetriever):
    def retrieve_policies(state: EnterpriseAgentState) -> dict:
        access = state["access"]
        hits = retriever.search_policies(state["query"], access) if access["can_read_policies"] else []
        # Superseded versions stay retrievable (for "what changed?") but are tagged, never presented as current.
        return {"retrieved_policies": hits, "trace": [{"node": "retrieve_policies", "hits": len(hits)}]}

    return retrieve_policies


def make_retrieve_projects(retriever: KnowledgeRetriever):
    def retrieve_projects(state: EnterpriseAgentState) -> dict:
        access = state["access"]
        projects = state.get("entities", {}).get("projects") or None
        # System cards first: they say how each system is built and why, and point at the code that proves it.
        cards = retriever.search_cards(_search_text(state), access, projects)
        docs = cards + retriever.search_project_docs(_search_text(state), access, projects)
        entities = state.get("entities", {})
        features = retriever.find_features(entities.get("capabilities", []), access, query=_search_text(state),
                                           terms=entities.get("technologies", []))
        return {
            "retrieved_documents": docs,
            "related_features": features,
            "trace": [{"node": "retrieve_projects", "cards": len(cards), "docs": len(docs) - len(cards),
                       "features": len(features)}],
        }

    return retrieve_projects


def make_search_github(retriever: KnowledgeRetriever):
    def search_github(state: EnterpriseAgentState) -> dict:
        access = state["access"]
        text = _search_text(state)
        if Intent(state["intent"]) in FEATURE_INTENTS:
            # Prior art lives in OTHER projects: search code and docs across everything the user may read.
            code = retriever.search_code(text, access)
            seen = {hit_key(h) for h in state.get("retrieved_documents", [])}
            extra = [h for h in retriever.search_project_docs(text, access) if hit_key(h) not in seen]
            docs = state.get("retrieved_documents", []) + extra
        else:
            # Technical questions about a named system: stay within the named projects.
            code = retriever.search_code(text, access, state.get("entities", {}).get("projects") or None)
            docs, extra = state.get("retrieved_documents", []), []
        return {"retrieved_code": code, "retrieved_documents": docs,
                "trace": [{"node": "search_github", "hits": len(code), "extra_docs": len(extra)}]}

    return search_github
