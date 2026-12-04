"""Controlled capability vocabulary shared by ingestion (feature catalog) and retrieval.

Capabilities are matched by overlap in SQL, so the extractor and the query
understanding must speak the same words. Free-text capabilities from either
side are normalised through these patterns.
"""

from __future__ import annotations

import re

CAPABILITY_PATTERNS: dict[str, str] = {
    "email": r"\be-?mails?\b|\bsmtp\b|mailpost",
    "sms": r"\bsms\b|textrelay|text messag",
    "push": r"\bpush\b|pushbeam",
    "retry": r"\bretr(y|ies|ying)\b|backoff|dead[- ]letter",
    "delivery_tracking": r"delivery[ _-]?(status|tracking|receipts?|report)|\btracking\b|\bdelivered\b",
    "templates": r"\btemplat",
    "authentication": r"\bauth(entication|n)?\b|\bjwt\b|oauth|hmac|\blogin\b|api[ _-]?keys?",
    "checkout": r"checkout|\bcart\b|payments?\b|paylane",
    "approval_workflow": r"approval",
    "onboarding": r"onboarding",
    "queue": r"\bqueues?\b|\bredis\b",
    "multi_tenancy": r"tenan(t|cy)",
    "rate_limiting": r"rate[ _-]?limit",
}
CHANNEL_CAPABILITIES = {"email", "sms", "push"}
_COMPILED = {cap: re.compile(p, re.IGNORECASE) for cap, p in CAPABILITY_PATTERNS.items()}


def detect_capabilities(text: str) -> set[str]:
    """Capabilities mentioned in free text (code, docs, or a user query)."""
    found = {cap for cap, rx in _COMPILED.items() if rx.search(text)}
    if found & CHANNEL_CAPABILITIES or re.search(r"notif", text, re.IGNORECASE):
        found.add("notification")
    return found


NEGATION = re.compile(r"\b(no|not|without|never|lacks?|missing|todo|fixme|n't)\b", re.IGNORECASE)


def affirmative_text(text: str) -> str:
    """Drop lines that negate or defer a capability ("No retry.", "TODO: add retry")."""
    return "\n".join(line for line in text.splitlines() if not NEGATION.search(line))


def normalize_capabilities(values: list[str]) -> list[str]:
    out: set[str] = set()
    for v in values:
        key = v.strip().lower().replace(" ", "_").replace("-", "_")
        if key in CAPABILITY_PATTERNS or key == "notification":
            out.add(key)
        else:
            out |= detect_capabilities(v.replace("_", " "))
    return sorted(out)


# --------------------------------------------------------------------------- per-repo tags
# The vocabulary above was written for the synthetic notification domain. A real repository has its own
# words (slack, pagerduty, incident, jira). The catalog may add short single-word tags to a feature; code
# keeps a tag only if the feature's code contains that word. A tag in a request counts only when the
# catalog actually has it, so words the catalog never uses change nothing.

TAG_STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "that", "this", "our", "new", "via", "using", "based", "each",
    "service", "services", "system", "support", "feature", "features", "api", "apis", "data", "integration",
    "management", "handling", "app", "application", "module", "code", "send", "sending", "get", "set", "update",
    "updates", "create", "list", "user", "users", "request", "requests", "response", "function", "class",
    # generic nouns that would tie unrelated features together
    "status", "message", "messages", "order", "orders", "event", "events", "job", "jobs", "worker", "item", "items",
    "record", "records", "object", "model", "models", "handler", "helper", "util", "utils", "config", "settings",
    "error", "errors", "client", "server", "endpoint", "endpoints", "route", "routes", "mobile", "apps", "web",
}
_WORD = re.compile(r"[a-z][a-z0-9]{2,29}")


def tag_words(values: list[str]) -> set[str]:
    """Candidate tag words in free text: lowercase words of 3+ letters that are not stopwords or core terms."""
    words = {w for v in values for w in _WORD.findall(v.lower().replace("_", " "))}
    # A word the shared vocabulary already covers (template, jwt, redis, smtp) stays a capability, not a tag.
    return {w for w in words - TAG_STOPWORDS if not detect_capabilities(w) and not w.startswith("notif")}


def code_mentions(word: str, text: str) -> bool:
    """The word appears in code, also inside identifiers (dispatch_pagerduty, SlackClient)."""
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text).lower()
    return re.search(rf"(?<![a-z]){re.escape(word.lower())}(?![a-z])", words) is not None
