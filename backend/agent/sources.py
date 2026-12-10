"""Source packing and citation checks shared by the LLM nodes.

Retrieved text goes to the model as numbered, attribute-tagged <source> blocks.
The model may only refer to sources by id ([S1]); after the call, code drops any
id it did not hand out, so a citation can't point at something never retrieved.
"""

from __future__ import annotations

import html
import re

from agent.guardrails import neutralize

SOURCE_CHARS = 1600
MARKER = re.compile(r"\[(S\d+(?:\s*,\s*S\d+)*)\]")

_ATTRS = ("path", "project", "doc_type", "evidence_type", "section", "lines", "version", "effective_date",
          "status", "superseded_by", "commit_sha", "card_state", "card_status")


def hit_key(hit: dict) -> tuple:
    c = hit.get("citation", {})
    return c.get("chunk_id") or (c.get("path"), c.get("section"), c.get("lines"))


class SourcePack:
    """Numbered sources for one prompt. `render()` -> prompt text, `citation(id)` -> citation dict."""

    def __init__(self) -> None:
        self._by_id: dict[str, dict] = {}
        self._keys: dict[tuple, str] = {}
        self.guarded: dict[str, int] = {}  # source id -> lines the injection guardrail removed (agent/guardrails.py)

    def add(self, hit: dict) -> str:
        key = hit_key(hit)
        if key in self._keys:
            return self._keys[key]
        sid = f"S{len(self._by_id) + 1}"
        self._keys[key] = sid
        self._by_id[sid] = hit
        return sid

    def add_all(self, hits: list[dict], limit: int | None = None) -> list[str]:
        ids = []
        for h in hits:
            if limit is not None and len(ids) >= limit:
                break
            if h.get("content") and h.get("citation", {}).get("path"):
                ids.append(self.add(h))
        return ids

    def render(self, ids: list[str] | None = None) -> str:
        out = []
        for sid in ids or list(self._by_id):
            h = self._by_id[sid]
            c = h["citation"]
            attrs = " ".join(f'{a}="{html.escape(str(c[a]))}"' for a in _ATTRS if c.get(a) is not None)
            body, removed = neutralize(h["content"][:SOURCE_CHARS])
            if removed:
                self.guarded[sid] = removed
            body = body.replace("</source>", "</ source>")
            out.append(f'<source id="{sid}" {attrs}>\n{body}\n</source>')
        return "\n".join(out)

    def hit(self, sid: str) -> dict:
        return self._by_id[sid]

    def __contains__(self, sid: str) -> bool:
        return sid in self._by_id

    def __len__(self) -> int:
        return len(self._by_id)

    def citation(self, sid: str) -> dict:
        return {**self._by_id[sid]["citation"], "source_id": sid}

    def valid(self, ids: list[str]) -> list[str]:
        return valid_ids(ids, self._by_id)

    def clean_text(self, text: str) -> str:
        return clean_ids(text, self._by_id)


def valid_ids(ids: list[str], allowed) -> list[str]:
    """The ids that were handed out, in order, without repeats."""
    return [i for i in dict.fromkeys(ids) if i in allowed]


def clean_ids(text: str, allowed) -> str:
    """Remove ids the model invented from [S..] markers; drop markers left empty."""

    def fix(m: re.Match) -> str:
        ids = valid_ids([s.strip() for s in m.group(1).split(",")], allowed)
        return f"[{', '.join(ids)}]" if ids else ""

    return MARKER.sub(fix, text)


def cited_in(text: str) -> list[str]:
    ids: list[str] = []
    for m in MARKER.finditer(text):
        ids.extend(s.strip() for s in m.group(1).split(","))
    return list(dict.fromkeys(ids))


def footnote(c: dict) -> str:
    """Deterministic footnote: version/effective date/status/commit always come from metadata."""
    where = c["path"]
    if c.get("section"):
        where += f" § {c['section']}"
    if c.get("lines"):
        where += f" (lines {c['lines']})"
    facts = []
    if c.get("version"):
        facts.append(f"v{c['version']}")
    if c.get("effective_date"):
        facts.append(f"effective {c['effective_date']}")
    if c.get("status") and c.get("status") != "current":
        facts.append(c["status"].upper() + (f" by {c['superseded_by']}" if c.get("superseded_by") else ""))
    if c.get("commit_sha"):
        facts.append(f"commit {c['commit_sha'][:10]}")
    return f"[{c['source_id']}] {where}" + (f" — {', '.join(facts)}" if facts else "")
