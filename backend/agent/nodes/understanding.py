"""understand_query + classify_intent.

Uses the LLM when configured; otherwise a deterministic keyword baseline. The
baseline is deliberately kept: it is the Week 3 "no-LLM" comparison row and
lets tests run offline.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field

from agent.capabilities import normalize_capabilities
from agent.llm import get_llm, llm_available
from agent.memory import load_history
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
# A follow-up leans on the previous turn: it opens with a connector, or is short and points back with a pronoun.
FOLLOW_UP_START = re.compile(r"^\s*(and|also|what about|how about|same for|what if|for|but|then)\b", re.IGNORECASE)
POINTS_BACK = re.compile(r"\b(it|its|that|this|those|these|they|them|there|same)\b", re.IGNORECASE)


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
    standalone_question: str | None = Field(
        default=None,
        description="Only for a follow-up that depends on <previous_turns>: the full question on its own. Else null.",
    )


# The product answers questions about code only; HR and policy questions get a fixed out-of-scope reply.
OUT_OF_SCOPE_TERMS = ("leave policy", "annual leave", "sick leave", "work from home", "work-from-home", "wfh",
                      "expense", "reimburs", "handbook", "holiday", "payroll", "salary", "hr policy",
                      "company policy", "company policies", "probation", "maternity", "travel policy")
OUT_OF_SCOPE = ("I answer questions about our code and systems only (projects, repositories, features, reuse). "
                "HR and policy questions are out of scope.")


def _keyword_baseline(query: str) -> QueryUnderstanding:
    q = query.lower()
    projects = {f"project-{m.lower()}" for m in PROJECT_PATTERN.findall(query)}
    projects |= {slug for alias, slug in STATIC_ALIASES.items() if re.search(rf"\b{re.escape(alias)}\b", q)}
    projects = sorted(projects)
    caps = [c for c, terms in CAPABILITY_TERMS.items() if any(t in q for t in terms)]

    out_of_scope = any(w in q for w in OUT_OF_SCOPE_TERMS)
    if out_of_scope:
        intent = Intent.CLARIFICATION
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
            OUT_OF_SCOPE if out_of_scope
            else "Could you say which project or capability you mean?" if intent == Intent.CLARIFICATION else None
        ),
    )


def _baseline_follow_up(query: str, history: list[dict]) -> str | None:
    """Without a model: a short question that leans on the last turn becomes "<last question> Follow-up: <q>"."""
    if not history:
        return None
    words = query.split()
    if FOLLOW_UP_START.search(query) or (len(words) <= 8 and POINTS_BACK.search(query)):
        return f"{history[-1].get('standalone') or history[-1].get('question')} Follow-up: {query}"
    return None


def _named(text: str) -> str:
    """Project ids the model copied into a rewritten question become names: the UI shows this text."""
    from agent.projects import display_name

    for slug in set(re.findall(r"\bproject-[a-z0-9]+\b", text)):
        name = display_name(slug)
        if name != slug and name in text:  # already named: drop the id, and the comma or brackets it leaves
            text = re.sub(rf",\s*{slug}\b|\b{slug},\s*|\s*\({slug}\)|\b{slug}\b", "", text)
        else:
            text = re.sub(rf"\b{slug}\b", name, text)
    return text


def _with_history(query: str, history: list[dict]) -> str:
    if not history:
        return query
    turns = [{k: t.get(k) for k in ("question", "intent", "projects", "capabilities", "answer", "feedback") if t.get(k)}
             for t in history]
    return (f"<previous_turns>\n{json.dumps(turns, ensure_ascii=False)}\n</previous_turns>\n"
            f"<question>\n{query}\n</question>")


def understand_query(state: EnterpriseAgentState) -> dict:
    query = state["query"].strip()
    history = load_history(state)
    if llm_available():
        result = get_llm().structured(system=UNDERSTAND_SYSTEM, user=_with_history(query, history),
                                      schema=QueryUnderstanding, fast=True)
        source = "llm"
        standalone = _named((result.standalone_question or "").strip()) if history else ""
    else:
        standalone = _baseline_follow_up(query, history) or ""
        result = _keyword_baseline(standalone or query)
        if standalone and not result.projects:  # "is it tested?" keeps the project the last turn was about
            result.projects = list(history[-1].get("projects") or [])
        source = "keyword_baseline"

    projects = result.projects or ([state["requested_project"]] if state.get("requested_project") else [])
    # The API's project context wins; otherwise use the requesting side the model identified.
    requested = state.get("requested_project")
    if not requested and result.requesting_project:
        slugs, _ = resolve_projects([result.requesting_project])
        requested = slugs[0] if slugs else None
    memory = {"history": history}
    if standalone and standalone != query:
        memory |= {"query": standalone, "asked": query}
    return {
        **memory,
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
        "trace": [{"node": "understand_query", "source": source, "intent": result.intent.value,
                   **({"earlier_turns": len(history)} if history else {}),
                   **({"follow_up": True, "understood_as": standalone} if "asked" in memory else {}),
                   **({"feedback_seen": True} if any(t.get("feedback") for t in history) else {})}],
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
