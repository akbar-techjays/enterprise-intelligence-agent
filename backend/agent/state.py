from __future__ import annotations

import operator
from enum import Enum
from typing import Annotated, Any, TypedDict


class Intent(str, Enum):
    POLICY_SEARCH = "POLICY_SEARCH"
    PROJECT_SEARCH = "PROJECT_SEARCH"
    FEATURE_DISCOVERY = "FEATURE_DISCOVERY"
    FEATURE_COMPARISON = "FEATURE_COMPARISON"
    REUSE_ANALYSIS = "REUSE_ANALYSIS"
    IMPACT_ANALYSIS = "IMPACT_ANALYSIS"
    TECHNICAL_KNOWLEDGE = "TECHNICAL_KNOWLEDGE"
    CLARIFICATION = "CLARIFICATION"


# Intents that run the cross-project feature pipeline (match -> compare -> verify)
FEATURE_INTENTS = {
    Intent.FEATURE_DISCOVERY,
    Intent.FEATURE_COMPARISON,
    Intent.REUSE_ANALYSIS,
    Intent.IMPACT_ANALYSIS,
}


class AccessScope(TypedDict):
    """Built by trusted backend auth — never from user input or retrieved text."""

    organization_id: str
    user_id: str
    role: str
    project_ids: list[str]  # project slugs the user may read
    can_read_policies: bool


class EnterpriseAgentState(TypedDict, total=False):
    # --- set by the API layer (trusted) ---
    query: str  # the question as asked; understand_query rewrites a follow-up into a standalone question
    access: AccessScope
    requested_project: str | None
    conversation_id: str | None  # chat id: earlier turns are read from the LangGraph store under this id

    # --- conversation memory ---
    asked: str  # the user's own words, when `query` was rewritten from a follow-up
    history: list[dict]  # earlier turns of this conversation (question, intent, projects, short answer)

    # --- understanding ---
    intent: str
    intent_confidence: float
    entities: dict[str, Any]  # projects, capabilities, technologies, constraints

    # --- retrieval (all items carry a `citation` dict) ---
    retrieved_policies: list[dict]
    retrieved_documents: list[dict]
    retrieved_code: list[dict]
    related_features: list[dict]

    # --- analysis ---
    candidates: list[dict]
    comparison_jobs: list[dict]  # one per candidate; sent to compare_candidate in parallel (Send)
    compare_round: int  # increases when a reviewer asks for more analysis
    candidate_assessments: Annotated[list[dict], operator.add]  # parallel results meet here, tagged by round
    comparison_results: list[dict]
    evidence: list[dict]
    evidence_sufficient: bool
    requirement_summary: str
    source_index: dict[str, dict]  # S# -> citation, for ids used in comparison_results
    answer: dict  # compose_answer output: answerable, text, cited, citations, conflicts, open_questions

    # --- output ---
    recommendation: dict
    clarification_required: bool
    clarification_question: str | None
    review_status: str  # not_required | pending | approved | rejected | needs_more_analysis
    review: dict  # {required, project (whose owner reviews), round, decision, reason, reviewer}
    human_feedback: str | None  # the reviewer's note when they ask for more analysis
    final_response: str
    citations: list[dict]

    # --- harness / observability ---
    guardrails: Annotated[list[dict], operator.add]  # every guardrail that fired (agent/guardrails.py)
    trace: Annotated[list[dict], operator.add]
    errors: Annotated[list[str], operator.add]
    review_history: Annotated[list[dict], operator.add]  # every review decision, in order
