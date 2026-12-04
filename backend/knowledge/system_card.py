"""System card format (Phase A of the "white box" direction).

A system card describes one system the way a new engineer needs it: what it does, how it is put together,
how a request flows through it, which technologies it uses and WHY, the decisions behind it, its limits,
where the docs and the code disagree, and what can be reused. Diagrams are part of the card.

Every statement is a Claim that says where it comes from:
  code          proven by code: at least one evidence span in a code or config file
  doc           stated by a document (ADR, changelog, README, architecture doc): at least one evidence span
  developer     answered by a person during capture (name or role in `by`); the "why" that code cannot show
  not_recorded  nobody has said; listed so it becomes an open question instead of a guess

An evidence span is a file, a line range, and a short quote that must appear in those lines. verify_card()
checks every span against the files on disk, so a card cannot point at code that is not there. The card
records the commit and a digest of the files it cites; when they change, the card is stale and the agent
falls back to the code (Phase D).

The JSON form (system-card.json) is the source of truth; render_markdown() produces system-card.md for people.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

CARD_VERSION = "1.0"
Source = Literal["code", "doc", "developer", "not_recorded"]


class Evidence(BaseModel):
    path: str = Field(description="File path, relative to one of the roots the card is verified against")
    lines: str = Field(pattern=r"^\d+(-\d+)?$", description='"12" or "12-48"')
    quote: str = Field(min_length=3, max_length=200, description="Text that must appear in those lines")

    def span(self) -> tuple[int, int]:
        a, _, b = self.lines.partition("-")
        return int(a), int(b or a)

    def ref(self) -> str:
        return f"{self.path}:{self.lines}"


class Claim(BaseModel):
    text: str = ""
    source: Source
    evidence: list[Evidence] = Field(default_factory=list)
    by: str | None = Field(default=None, description="Who said it, for source=developer")

    @model_validator(mode="after")
    def _sourced(self) -> Claim:
        if self.source in ("code", "doc") and not self.evidence:
            raise ValueError(f"a {self.source} claim needs evidence: {self.text[:60]!r}")
        if self.source == "developer" and not self.by:
            raise ValueError(f"a developer claim needs `by`: {self.text[:60]!r}")
        if self.source != "not_recorded" and not self.text.strip():
            raise ValueError("a claim needs text unless it is not_recorded")
        return self


class CardSource(BaseModel):
    commit_sha: str | None = None
    files_digest: str | None = Field(default=None, description="sha256 over the cited files, for freshness")
    generated_at: str
    generator: str
    status: Literal["draft", "reviewed"] = "draft"
    reviewed_by: str | None = None
    reviewed_at: str | None = None


class SystemInfo(BaseModel):
    name: str
    repo: str
    project_id: str
    owner: str | None = None
    summary: Claim
    consumers: list[Claim] = Field(default_factory=list)


class Component(BaseModel):
    name: str
    responsibility: Claim


class FlowStep(BaseModel):
    step: Claim


class RuntimePart(BaseModel):
    """A process or deployable that runs: the web server, a scheduler, a consumer, a CLI job."""

    name: str
    what: Claim


class Flow(BaseModel):
    name: str
    steps: list[FlowStep]


class Diagram(BaseModel):
    title: str
    kind: Literal["mermaid"] = "mermaid"
    source: str
    derived_from: list[Evidence] = Field(default_factory=list, description="What the diagram was drawn from")


class StackItem(BaseModel):
    tech: str
    used_for: Claim
    why: Claim


class Decision(BaseModel):
    title: str
    problem: Claim
    options: list[str] = Field(default_factory=list)
    choice: Claim
    why: Claim
    consequences: list[Claim] = Field(default_factory=list)
    status: Literal["active", "superseded", "reverted"] = "active"


class Setting(BaseModel):
    name: str
    value: str | None = None
    meaning: Claim


class ReusablePiece(BaseModel):
    name: str
    unit: Literal["module", "endpoint"]
    reuse_type: Literal["import", "copy", "call_endpoint"]
    usage: str
    location: Evidence


class Drift(BaseModel):
    """A place where the docs and the code disagree. Code wins for how it works today."""

    topic: str
    docs_say: Claim
    code_says: Claim
    impact: str


class SystemCard(BaseModel):
    card_version: str = CARD_VERSION
    source: CardSource
    system: SystemInfo
    components: list[Component]
    runtime: list[RuntimePart] = Field(default_factory=list)
    flows: list[Flow]
    diagrams: list[Diagram] = Field(default_factory=list)
    stack: list[StackItem]
    decisions: list[Decision]
    configuration: list[Setting] = Field(default_factory=list)
    limits: list[Claim] = Field(default_factory=list)
    security: list[Claim] = Field(default_factory=list)
    drift: list[Drift] = Field(default_factory=list)
    reusable_pieces: list[ReusablePiece] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    not_covered: list[str] = Field(default_factory=list, description="Parts deliberately left out, so readers know")

    def claims(self) -> list[Claim]:
        """Every claim in the card, for verification and counting."""
        out: list[Claim] = [self.system.summary, *self.system.consumers]
        out += [c.responsibility for c in self.components]
        out += [r.what for r in self.runtime]
        out += [s.step for f in self.flows for s in f.steps]
        out += [c for s in self.stack for c in (s.used_for, s.why)]
        out += [c for d in self.decisions for c in (d.problem, d.choice, d.why, *d.consequences)]
        out += [s.meaning for s in self.configuration]
        out += self.limits
        out += self.security
        out += [c for d in self.drift for c in (d.docs_say, d.code_says)]
        return out

    def evidence(self) -> list[Evidence]:
        spans = [e for c in self.claims() for e in c.evidence]
        spans += [e for d in self.diagrams for e in d.derived_from]
        spans += [p.location for p in self.reusable_pieces]
        return spans


# --------------------------------------------------------------------------- verification

def _resolve(path: str, roots: list[Path]) -> Path | None:
    for root in roots:
        p = (root / path).resolve()
        if p.is_file() and root.resolve() in p.parents:
            return p
    return None


def verify_card(card: SystemCard, roots: list[Path]) -> list[str]:
    """Problems with the card's evidence. An empty list means every span exists and contains its quote."""
    problems = []
    cache: dict[Path, list[str]] = {}
    for ev in card.evidence():
        f = _resolve(ev.path, roots)
        if f is None:
            problems.append(f"{ev.ref()}: file not found")
            continue
        lines = cache.setdefault(f, f.read_text(errors="replace").splitlines())
        a, b = ev.span()
        if a < 1 or b < a or b > len(lines):
            problems.append(f"{ev.ref()}: lines out of range (file has {len(lines)})")
            continue
        if ev.quote not in "\n".join(lines[a - 1 : b]):
            problems.append(f"{ev.ref()}: quote not found: {ev.quote!r}")
    return problems


def files_digest(card: SystemCard, roots: list[Path]) -> str:
    """sha256 over the content of every cited file. A different digest means the card may be stale."""
    h = hashlib.sha256()
    for path in sorted({e.path for e in card.evidence()}):
        f = _resolve(path, roots)
        h.update(path.encode() + b"\0" + (f.read_bytes() if f else b"<missing>") + b"\0")
    return h.hexdigest()


def coverage(card: SystemCard) -> dict[str, int]:
    """How many claims come from each source. A high not_recorded count means the 'why' is missing."""
    out = {"code": 0, "doc": 0, "developer": 0, "not_recorded": 0}
    for c in card.claims():
        out[c.source] += 1
    return out


# --------------------------------------------------------------------------- markdown

SOURCE_TAG = {"code": "code", "doc": "doc", "developer": "developer", "not_recorded": "not recorded"}


def _claim(c: Claim) -> str:
    if c.source == "not_recorded":
        return "_Not recorded._" + (f" {c.text}" if c.text else "")
    refs = ", ".join(f"`{e.ref()}`" for e in c.evidence)
    who = f" ({c.by})" if c.by else ""
    return f"{c.text} <sub>[{SOURCE_TAG[c.source]}{who}{': ' + refs if refs else ''}]</sub>"


def render_markdown(card: SystemCard) -> str:
    s = card.system
    src = card.source
    cov = coverage(card)
    out = [
        f"# {s.name}: system card",
        "",
        f"Repository `{s.repo}` · project `{s.project_id}`" + (f" · owner {s.owner}" if s.owner else ""),
        f"Commit `{(src.commit_sha or 'unknown')[:12]}` · generated {src.generated_at} by {src.generator} · "
        f"status **{src.status}**" + (f", reviewed by {src.reviewed_by} on {src.reviewed_at}" if src.reviewed_by else ""),
        "",
        (f"> Every line says where it comes from: **code**, **doc**, **developer**, or **not recorded**. "
        f"This card has {cov['code']} code-backed, {cov['doc']} doc-backed, {cov['developer']} developer and "
        f"{cov['not_recorded']} not-recorded statements."),
        "",
        "## What it does",
        _claim(s.summary),
        "",
    ]
    if s.consumers:
        out += ["**Used by**", *[f"- {_claim(c)}" for c in s.consumers], ""]
    if card.diagrams:
        out += ["## Diagrams"]
        for d in card.diagrams:
            out += ["", f"### {d.title}", "", "```mermaid", d.source.strip(), "```"]
            if d.derived_from:
                out.append(f"<sub>Drawn from {', '.join(f'`{e.ref()}`' for e in d.derived_from)}</sub>")
        out.append("")
    out += ["## Components", "", "| Component | Responsibility |", "|---|---|"]
    out += [f"| {c.name} | {_claim(c.responsibility)} |" for c in card.components]
    out.append("")
    if card.runtime:
        out += ["## What runs", "", "| Process | What it does |", "|---|---|"]
        out += [f"| {r.name} | {_claim(r.what)} |" for r in card.runtime]
        out.append("")
    out.append("## How it works")
    for f in card.flows:
        out += ["", f"### {f.name}", *[f"{i}. {_claim(st.step)}" for i, st in enumerate(f.steps, 1)]]
    out += ["", "## Technology and why", "", "| Technology | Used for | Why |", "|---|---|---|"]
    out += [f"| {t.tech} | {_claim(t.used_for)} | {_claim(t.why)} |" for t in card.stack]
    out += ["", "## Key decisions"]
    for d in card.decisions:
        out += ["", f"### {d.title}" + ("" if d.status == "active" else f" ({d.status})"),
                f"- **Problem:** {_claim(d.problem)}"]
        if d.options:
            out.append(f"- **Options considered:** {'; '.join(d.options)}")
        out += [f"- **Chosen:** {_claim(d.choice)}", f"- **Why:** {_claim(d.why)}"]
        out += [f"- **Consequence:** {_claim(c)}" for c in d.consequences]
    if card.configuration:
        out += ["", "## Configuration", "", "| Setting | Value | Meaning |", "|---|---|---|"]
        out += [f"| `{c.name}` | {('`' + c.value + '`') if c.value else ''} | {_claim(c.meaning)} |" for c in card.configuration]
    if card.limits:
        out += ["", "## Limits and gotchas", *[f"- {_claim(c)}" for c in card.limits]]
    if card.security:
        out += ["", "## Security model", *[f"- {_claim(c)}" for c in card.security]]
    if card.drift:
        out += ["", "## Where the docs and the code disagree", "",
                "The code is what runs today. Fix the doc or the code, then update this card.", ""]
        for d in card.drift:
            out += [f"### {d.topic}", f"- **Docs say:** {_claim(d.docs_say)}", f"- **Code says:** {_claim(d.code_says)}",
                    f"- **Impact:** {d.impact}", ""]
    if card.reusable_pieces:
        out += ["## Reusable pieces", "", "| Piece | Unit | How to reuse | Where |", "|---|---|---|---|"]
        out += [f"| {p.name} | {p.unit} | {p.reuse_type}: `{p.usage}` | `{p.location.ref()}` |" for p in card.reusable_pieces]
        out.append("")
    if card.open_questions:
        out += ["## Open questions for the team", *[f"- [ ] {q}" for q in card.open_questions], ""]
    if card.not_covered:
        out += ["## Not covered by this card", *[f"- {n}" for n in card.not_covered], ""]
    return "\n".join(out).rstrip() + "\n"


def load_card(path: Path) -> SystemCard:
    return SystemCard.model_validate_json(path.read_text())
