"""Final response assembly. Rendering is deterministic: the LLM supplies structured content,
code supplies footnotes, status labels and warnings from source metadata."""

from __future__ import annotations

from agent.projects import display_name
from agent.sources import footnote
from agent.state import EnterpriseAgentState

RECO_LABEL = {
    "reuse_as_is": "Reuse as-is",
    "extend": "Reuse and extend",
    "reuse_pattern": "Reuse the design pattern, not the code",
    "build_new": "Build new",
    "investigate": "Investigate before deciding",
}


def ask_clarification(state: EnterpriseAgentState) -> dict:
    denied = state.get("entities", {}).get("denied_projects", [])
    answer = state.get("answer") or {}
    if denied:
        msg = (
            f"You don't have access to {', '.join(display_name(d) for d in denied)}, so I can't search it. "
            "Ask the project owner for access, or rephrase for a project you can read."
        )
    elif state.get("intent") == "CLARIFICATION":
        msg = state.get("clarification_question") or "Could you clarify which project or capability you mean?"
    else:
        msg = (
            "I couldn't find enough evidence in the sources you can access to answer this reliably. "
            "No matching documentation or implementation was found."
        )
        if answer.get("searched"):
            msg += "\nSources checked: " + "; ".join(answer["searched"]) + "."
    return {
        "clarification_required": True,
        "final_response": msg,
        "citations": [],
        "review_status": "not_required",
        "trace": [{"node": "ask_clarification"}],
    }


def _points(points: list) -> list[str]:
    out = []
    for p in points:
        if isinstance(p, str):
            out.append(p)
        else:
            ids = f" [{', '.join(p['source_ids'])}]" if p.get("source_ids") else ""
            out.append(p["point"] + ids)
    return out


def review_line(state: EnterpriseAgentState) -> str:
    """The status line under a recommendation, from the review state."""
    status = state.get("review_status")
    review = state.get("review") or {}
    owner = f"the lead of {display_name(review.get('project'))}" if review.get("project") else "your team's lead"
    by = review.get("reviewer") or owner
    reason = f" Reason: {review['reason']}" if review.get("reason") else ""
    if status == "approved":
        return f"Status: approved for reuse by {by}.{reason}"
    if status == "rejected":
        return f"Status: rejected by {by}. Do not reuse this.{reason}"
    if status == "not_required":
        return "Status: no reuse suggested, so no review is needed."
    again = f" (round {review['round']}, after the reviewer asked for more analysis)" if review.get("round", 1) > 1 else ""
    if again:
        return f"Status: draft{again}, waiting for your lead's decision. Nothing here is approved for reuse yet."
    return "Status: draft. Before your team builds on this, request approval from your lead."


def _render_recommendation(rec: dict, index: dict, status_line: str) -> tuple[str, list[dict]]:
    lines = []
    if rec.get("requirement_summary"):
        lines += [f"Requirement: {rec['requirement_summary']}", ""]
    v = rec.get("verdict")
    if v:
        lines += [f"Verdict: {v['label']}" + (f" ({display_name(v['project'])})" if v.get("project") else ""), ""]
    for i, c in enumerate(rec["candidates"], start=1):
        lines.append(f"{i}. {display_name(c['project'])} — {c['feature']}")
        if c.get("confidence"):
            conf = c["confidence"]
            lines.append(f"   Confidence: {conf['label']}" + (f" — {' '.join(conf['reasons'])}" if conf["reasons"] else ""))
        lines.append(f"   Recommendation: {RECO_LABEL.get(c['recommendation'], c['recommendation'])} "
                     f"(evidence: {c['evidence_status']}, match score {c['score']:.2f})")
        for note in c.get("guard_notes", []):
            lines.append(f"   Guard: {note}")
        caps = c.get("capability_evidence", {})
        if caps:
            lines.append("   Capabilities: " + ", ".join(f"{k}={v['status']}" for k, v in caps.items()))
        if c.get("rationale"):
            lines.append(f"   Why: {c['rationale']}")
        for label, key in (("Similar", "similarities"), ("Gaps", "gaps"), ("Risks", "risks")):
            pts = _points(c.get(key, []))
            if pts:
                lines.append(f"   {label}:")
                lines += [f"     - {p}" for p in pts]
        if c.get("compatibility_questions"):
            lines.append("   Open questions:")
            lines += [f"     - {q}" for q in c["compatibility_questions"]]
        lines.append("")
    lines.append(status_line)

    used = sorted({s for c in rec["candidates"] for k in ("similarities", "gaps", "risks")
                   for p in c.get(k, []) if isinstance(p, dict) for s in p.get("source_ids", [])},
                  key=lambda s: int(s[1:]))
    cites = [index[s] for s in used if s in index]
    if cites:
        lines += ["", "Sources:"] + [footnote(c) for c in cites]
    return "\n".join(lines), cites


def format_response(state: EnterpriseAgentState) -> dict:
    rec = state.get("recommendation")
    answer = state.get("answer")
    if rec:
        text, cites = _render_recommendation(rec, state.get("source_index", {}), review_line(state))
        # catalog evidence (file-level) is also returned so the UI can link every candidate's files
        catalog = [e for c in rec["candidates"] for e in c.get("evidence", []) if "source_id" not in e]
        catalog += rec.get("requirement_sources", [])
        citations = cites + list({(e["path"], e.get("lines")): e for e in catalog}.values())
    elif answer:
        parts = [answer["text"]]
        for c in answer.get("conflicts", []):
            parts.append(f"\nConflict — {c['topic']}:")
            parts += [f"  - {p}" for p in c["positions"]]
            parts.append(f"  Resolution: {c['resolution']}")
        if answer.get("open_questions"):
            parts.append("\nOpen questions:")
            parts += [f"  - {q}" for q in answer["open_questions"]]
        superseded = [c for c in answer["citations"] if c.get("status") == "superseded"]
        for c in superseded:
            parts.append(f"\nNote: [{c['source_id']}] {c.get('title')} is superseded"
                         f"{' by ' + c['superseded_by'] if c.get('superseded_by') else ''}; it is not the current rule.")
        if answer["citations"]:
            parts += ["\nSources:"] + [footnote(c) for c in answer["citations"]]
        text, citations = "\n".join(parts), answer["citations"]
    else:
        text, citations = "No answer was produced.", []
    return {
        "final_response": text,
        "citations": citations,
        "clarification_required": False,
        "review_status": state.get("review_status", "not_required"),
        "trace": [{"node": "format_response"}],
    }
