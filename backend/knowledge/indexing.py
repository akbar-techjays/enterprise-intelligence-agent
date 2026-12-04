"""Turning a system card into searchable chunks, and deciding whether it can still be trusted (Phase D).

A card is indexed as one document (doc_type "system_card") with one chunk per section, so a question about
"why Redis" retrieves the decision, not the whole card. Each chunk keeps its source tags and evidence refs,
written as data-relative paths, so the model can see what backs each line and cite the code too.

Card state, worked out at indexing time and repeated on every chunk:
  current   every evidence span checks out and the cited files are unchanged since the card was rendered
  stale     a cited file changed since the card was rendered: the big picture probably holds, specifics may not
  broken    some evidence no longer checks out: the card points at code that moved or disappeared
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from knowledge.system_card import Claim, SystemCard, files_digest, verify_card

TAG = {"code": "code", "doc": "doc", "developer": "developer", "not_recorded": "not recorded"}


def card_state(card: SystemCard, roots: list[Path]) -> dict:
    problems = verify_card(card, roots)
    digest_now = files_digest(card, roots)
    if problems:
        state = "broken"
    elif card.source.files_digest and card.source.files_digest != digest_now:
        state = "stale"
    elif not card.source.files_digest:
        state = "stale"  # never rendered, so there is nothing to compare against
    else:
        state = "current"
    return {"state": state, "problems": problems, "digest_now": digest_now}


def _ref_paths(card: SystemCard, repo_prefix: str, roots: list[Path]) -> dict[str, str]:
    """Card paths are relative to the repository; the index uses data-relative paths."""
    repo_root = roots[0]
    return {e.path: (f"{repo_prefix}/{e.path}" if (repo_root / e.path).is_file() else e.path) for e in card.evidence()}


def _line(c: Claim, paths: dict[str, str]) -> str:
    if c.source == "not_recorded":
        return "NOT RECORDED" + (f": {c.text}" if c.text else "")
    refs = ", ".join(f"{paths.get(e.path, e.path)}:{e.lines}" for e in c.evidence)
    who = f" ({c.by})" if c.by else ""
    return f"{c.text} [{TAG[c.source]}{who}{': ' + refs if refs else ''}]"


def card_chunks(card: SystemCard, repo_prefix: str, roots: list[Path], state: str) -> list[tuple[str, str]]:
    """(section, text) pairs. Every chunk starts with a header naming the system, its review status and state."""
    p = _ref_paths(card, repo_prefix, roots)
    s = card.system
    head = (f"System card: {s.name} ({s.repo}, {s.project_id}). Review status: {card.source.status}. "
            f"Card state: {state}. Lines tagged [code]/[doc] cite evidence, [developer] is what the team said, "
            f"NOT RECORDED means nobody has said.")
    out: list[tuple[str, str]] = []

    def add(section: str, lines: list[str]) -> None:
        if lines:
            out.append((section, "\n".join([head, f"Section: {section}", *lines])))

    add("Overview", [f"What it does: {_line(s.summary, p)}", *[f"Used by: {_line(c, p)}" for c in s.consumers],
                     *[f"Component {c.name}: {_line(c.responsibility, p)}" for c in card.components],
                     *[f"Runs as {r.name}: {_line(r.what, p)}" for r in card.runtime]])
    for f in card.flows:
        add(f"How it works: {f.name}", [f"{i}. {_line(st.step, p)}" for i, st in enumerate(f.steps, 1)])
    add("Technology and why", [f"{t.tech}: used for {_line(t.used_for, p)} Why: {_line(t.why, p)}" for t in card.stack])
    for d in card.decisions:
        lines = [f"Problem: {_line(d.problem, p)}"]
        if d.options:
            lines.append("Options considered: " + "; ".join(d.options))
        lines += [f"Chosen: {_line(d.choice, p)}", f"Why: {_line(d.why, p)}",
                  *[f"Consequence: {_line(c, p)}" for c in d.consequences], f"Decision status: {d.status}"]
        add(f"Decision: {d.title}", lines)
    add("Configuration", [f"{c.name} (default {c.value or 'none'}): {_line(c.meaning, p)}" for c in card.configuration])
    add("Limits and security", [*[f"Limit: {_line(c, p)}" for c in card.limits],
                                *[f"Security: {_line(c, p)}" for c in card.security]])
    for d in card.drift:
        add(f"Docs vs code: {d.topic}", [f"Docs say: {_line(d.docs_say, p)}", f"Code says: {_line(d.code_says, p)}",
                                         f"Impact: {d.impact}"])
    add("Reusable pieces", [f"{r.name} ({r.unit}, {r.reuse_type}): {r.usage} at "
                            f"{p.get(r.location.path, r.location.path)}:{r.location.lines}" for r in card.reusable_pieces])
    add("Open questions", [*[f"Open question: {q}" for q in card.open_questions],
                           *[f"Not covered by the card: {n}" for n in card.not_covered]])
    return out


def card_hash(card_json: str, state: dict) -> str:
    """Changes when the card changes or its state changes, so the index is refreshed in either case."""
    return hashlib.sha256(f"card-v1\n{state['state']}\n{state['digest_now']}\n{card_json}".encode()).hexdigest()
