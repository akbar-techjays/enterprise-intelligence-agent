"""compose_answer: grounded answer for policy / project / technical questions.

The LLM writes the answer with [S#] markers over numbered sources. Code then:
  - removes ids it never handed out
  - treats an answer with no valid citation as unanswerable
  - lets format_response add footnotes (version, effective date, status, commit) from metadata,
    so those facts never depend on the model copying them correctly
"""

from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from agent.guardrails import neutralize
from agent.llm import get_llm, llm_available
from agent.prompts import ANSWER_SYSTEM
from agent.sources import SourcePack, cited_in
from agent.state import EnterpriseAgentState, Intent

log = logging.getLogger(__name__)
MAX_CARD_SOURCES = 2
MAX_SOURCES = 12 + MAX_CARD_SOURCES


class Conflict(BaseModel):
    topic: str
    positions: list[str] = Field(description='One per source, e.g. "S1 (PRD v1.2): max 3 retries"')
    source_ids: list[str]
    resolution: str = Field(description="Which source the code / newer document supports, or 'unresolved'")


class GroundedAnswer(BaseModel):
    answerable: bool
    answer: str = Field(description="Answer with [S#] markers; if not answerable, what is missing")
    conflicts: list[Conflict] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


def _hits(state: EnterpriseAgentState) -> list[dict]:
    if Intent(state["intent"]) == Intent.POLICY_SEARCH:
        return state.get("retrieved_policies", [])
    # System card sections come first but in their own small budget, so they never push out the documents and
    # code they summarise. Then docs and code are interleaved so both kinds make it under the source cap.
    every = state.get("retrieved_documents", [])
    cards = [h for h in every if h.get("citation", {}).get("doc_type") == "system_card"][:MAX_CARD_SOURCES]
    docs = [h for h in every if h.get("citation", {}).get("doc_type") != "system_card"]
    code = state.get("retrieved_code", [])
    mixed = []
    for i in range(max(len(docs), len(code))):
        mixed += docs[i : i + 1] + code[i : i + 1]
    return cards + state.get("retrieved_policies", []) + mixed


def _rules_answer(pack: SourcePack, ids: list[str]) -> dict:
    """No model: quote the best current source, then list every source. Nothing is paraphrased or invented."""
    lines = [f"- {pack.citation(s).get('title')} [{s}]" for s in ids]
    best = next((s for s in ids if pack.citation(s).get("status") != "superseded"), None)
    quote = ""
    if best:
        body = pack.hit(best)["content"].split("\n", 1)[-1].strip()  # drop the "Title (path)" header line
        body, _ = neutralize(body)
        excerpt = " ".join(ln.strip() for ln in body.splitlines() if ln.strip())[:400]
        quote = f"From the best current source [{best}]: \"{excerpt}\"\n\n"
    return {"answerable": bool(ids), "text": quote + "Relevant sources:\n" + "\n".join(lines), "cited": ids,
            "conflicts": [], "open_questions": [], "source": "rules"}


def _feedback_note(state: EnterpriseAgentState) -> str:
    """For a follow-up in a chat where the user marked the previous answer as wrong: what they said, so the new
    answer can fix it. It is the user's own note about the earlier answer, never a source of facts."""
    last = (state.get("history") or [None])[-1]
    fb = (last or {}).get("feedback") or {}
    if not state.get("asked") or fb.get("rating") != "down":
        return ""
    said = "; ".join(filter(None, [", ".join(fb.get("tags") or []), (fb.get("reason") or "").replace("<", " ")]))
    return (f"<user_feedback>The user marked the previous answer as not good"
            f"{': ' + said if said else ''}. Address that if the sources allow; it adds no facts.</user_feedback>\n")


def compose_answer(state: EnterpriseAgentState) -> dict:
    pack = SourcePack()
    ids = pack.add_all(_hits(state), limit=MAX_SOURCES)

    if not ids or not llm_available():
        ans = _rules_answer(pack, ids)
        errors = []
    else:
        prompt = (f"<question>\n{state['query']}\n</question>\n{_feedback_note(state)}"
                  f"\n<sources>\n{pack.render()}\n</sources>")
        try:
            out = get_llm().structured(system=ANSWER_SYSTEM, user=prompt, schema=GroundedAnswer)
            text = pack.clean_text(out.answer)
            conflicts = [
                {"topic": c.topic, "positions": [pack.clean_text(p) for p in c.positions],
                 "source_ids": pack.valid(c.source_ids), "resolution": pack.clean_text(c.resolution)}
                for c in out.conflicts
                if len(pack.valid(c.source_ids)) >= 2  # a conflict needs two cited sides
                # current vs its own superseded version is history, not disagreement (shown as a superseded note)
                and sum(pack.citation(i).get("status") != "superseded" for i in pack.valid(c.source_ids)) >= 2
            ]
            cited = pack.valid(cited_in(text) + [s for c in conflicts for s in c["source_ids"]])
            ans = {"answerable": out.answerable and bool(cited), "text": text, "cited": cited,
                   "conflicts": conflicts, "open_questions": out.open_questions, "source": "llm"}
            errors = []
        except Exception as exc:
            log.warning("compose_answer LLM failed: %s", exc)
            ans = _rules_answer(pack, ids)
            errors = [f"compose_answer: {type(exc).__name__}: {exc}"[:300]]

    ans["citations"] = [pack.citation(s) for s in ans["cited"]]
    ans["searched"] = sorted({pack.citation(s).get("title") for s in ids})
    if ans["source"] == "rules":
        pack.render()  # the rules answer quotes sources too: count what the guardrail would remove
    guarded = {"guarded_lines": sum(pack.guarded.values())} if pack.guarded else {}
    return {
        "answer": ans,
        "errors": errors,
        "guardrails": [{"check": "source_injection", "action": "removed_lines", "sources": sorted(pack.guarded),
                        "lines": sum(pack.guarded.values())}] if pack.guarded else [],
        "trace": [{"node": "compose_answer", "source": ans["source"], "sources": len(ids),
                   "cited": len(ans["cited"]), "answerable": ans["answerable"], "conflicts": len(ans["conflicts"]),
                   **guarded}],
    }
