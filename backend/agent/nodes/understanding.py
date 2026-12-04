"""understand_query + classify_intent.

Uses the LLM when configured; otherwise a deterministic keyword baseline. The
baseline is deliberately kept: it is the Week 3 "no-LLM" comparison row and
lets tests run offline.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from agent.capabilities import normalize_capabilities
from agent.llm import get_llm, llm_available
from agent.projects import STATIC_ALIASES, resolve_projects
from agent.prompts import UNDERSTAND_SYSTEM
from agent.state import FEATURE_INTENTS, EnterpriseAgentState, Intent

VAGUE_FEATURE_CONFIDENCE = 0.75
UMBRELLA_CAPABILITIES = {"notification"}

CAPABILITY_TERMS = {
    "email": ["email", "e-mail", "smtp"],
    "sms": ["sms", "text message"],
    "push": ["push notification", "push"],
    "retry": ["retry", "retries", "backoff"],
    "delivery_tracking": ["delivery tracking", "delivery status", "tracking"],
    "templates": ["template"],
    "authentication": ["auth", "authentication", "login", "jwt", "oauth"],
    "checkout": ["checkout", "payment"],
    "approval_workflow": ["approval"],
    "onboarding": ["onboarding"],
    "notification": ["notification", "notify"],
}
PROJECT_PATTERN = re.compile(r"\bproject[\s-]?([abc])\b", re.IGNORECASE)


class QueryUnderstanding(BaseModel):
    intent: Intent
    confidence: float = Field(ge=0, le=1)
    projects: list[str] = Field(description="Projects mentioned: slug, product name or repository name")
    requesting_project: str | None = Field(
        default=None,
        description="For reuse/comparison requests: the project that HAS the new requirement or wants to reuse "
        "(e.g. 'Can Project B reuse Project A's X' -> Project B). Null otherwise.",
    )
    capabilities: list[str] = Field(description="Capabilities requested or asked about")
    technologies: list[str]
    constraints: list[str]
    clarification_question: str | None = Field(
        default=None, description="Only when intent is CLARIFICATION: the single question to ask"
    )


def _keyword_baseline(query: str) -> QueryUnderstanding:
    q = query.lower()
    projects = {f"project-{m.lower()}" for m in PROJECT_PATTERN.findall(query)}
    projects |= {slug for alias, slug in STATIC_ALIASES.items() if re.search(rf"\b{re.escape(alias)}\b", q)}
    projects = sorted(projects)
    caps = [c for c, terms in CAPABILITY_TERMS.items() if any(t in q for t in terms)]

    if any(w in q for w in ["policy", "leave", "work from home", "work-from-home", "wfh", "expense", "reimburse", "handbook", "holiday"]):
        intent = Intent.POLICY_SEARCH
    elif any(w in q for w in ["depend", "affected", "impact"]):
        intent = Intent.IMPACT_ANALYSIS
    elif any(w in q for w in ["reuse", "reusable", "can we use"]):
        intent = Intent.REUSE_ANALYSIS
    elif "compare" in q or " vs " in q or "versus" in q:
        intent = Intent.FEATURE_COMPARISON
    elif any(w in q for w in ["why did", "why do", "why was", "why is", "decision", "chose", "choose"]):
        intent = Intent.TECHNICAL_KNOWLEDGE
    # Questions about one named system's internals: show me, where exactly, how does it work, what is the value.
    elif re.search(r"\b(show me|where exactly|where does|where is .* implemented|how does|how do .* work|what is the "
                   r"(maximum|minimum|default|limit)|how many times|exactly|is .* tested|what should i watch)\b", q):
        intent = Intent.TECHNICAL_KNOWLEDGE
    elif any(w in q for w in ["built", "implemented", "build a", "have we", "existing", "already"]) and caps:
        intent = Intent.FEATURE_DISCOVERY
    elif any(w in q for w in ["which project", "projects", "where is"]):
        intent = Intent.PROJECT_SEARCH
    elif caps:
        intent = Intent.FEATURE_DISCOVERY
    else:
        intent = Intent.CLARIFICATION

    # An explicit "have we built X before" names what to match on, so it is trusted more than a bare keyword.
    explicit = intent == Intent.FEATURE_DISCOVERY and re.search(r"\b(have we|did we) (built|build|implemented)\b", q)
    return QueryUnderstanding(
        intent=intent,
        confidence=0.85 if explicit else 0.6 if intent != Intent.CLARIFICATION else 0.3,
        projects=projects,
        capabilities=caps,
        technologies=[],
        constraints=[],
        clarification_question=(
            "Could you say which project or capability you mean?" if intent == Intent.CLARIFICATION else None
        ),
    )


def understand_query(state: EnterpriseAgentState) -> dict:
    query = state["query"].strip()
    if llm_available():
        result = get_llm().structured(system=UNDERSTAND_SYSTEM, user=query, schema=QueryUnderstanding, fast=True)
        source = "llm"
    else:
        result = _keyword_baseline(query)
        source = "keyword_baseline"

    projects = result.projects or ([state["requested_project"]] if state.get("requested_project") else [])
    # The API's project context wins; otherwise use the requesting side the model identified.
    requested = state.get("requested_project")
    if not requested and result.requesting_project:
        slugs, _ = resolve_projects([result.requesting_project])
        requested = slugs[0] if slugs else None
    return {
        "requested_project": requested,
        "intent": result.intent.value,
        "intent_confidence": result.confidence,
        "entities": {
            "projects": projects,
            "capabilities": result.capabilities,
            "technologies": result.technologies,
            "constraints": result.constraints,
        },
        "clarification_question": result.clarification_question,
        "trace": [{"node": "understand_query", "source": source, "intent": result.intent.value}],
    }


def classify_intent(state: EnterpriseAgentState) -> dict:
    """Confidence gate: low-confidence classifications fall back to clarification."""
    intent = state["intent"]
    confidence = state.get("intent_confidence", 0)
    ents = state.get("entities", {})
    out: dict = {}
    reason = None
    if confidence < 0.4 and intent != Intent.CLARIFICATION.value:
        reason = "low confidence"
    # A feature search needs something to match on. "Do we have the notification thing?" names no
    # channel, capability or project; a confident-looking reuse answer to that would be a guess.
    elif (
        Intent(intent) in FEATURE_INTENTS
        and confidence < VAGUE_FEATURE_CONFIDENCE
        and not (set(normalize_capabilities(ents.get("capabilities", []))) - UMBRELLA_CAPABILITIES)
        and not ents.get("projects")
        and not state.get("requested_project")
    ):
        reason = "vague feature request"
    if reason:
        intent = Intent.CLARIFICATION.value
        if not state.get("clarification_question"):
            out["clarification_question"] = (
                "Which capability do you mean (for example email, SMS, push, retries or delivery tracking), "
                "and which project or use case is it for?"
            )
    return {
        **out,
        "intent": intent,
        "trace": [{"node": "classify_intent", "intent": intent, **({"override": reason} if reason else {})}],
    }
