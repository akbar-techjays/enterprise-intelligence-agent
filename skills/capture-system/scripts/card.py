#!/usr/bin/env python3
"""System card checker and renderer for the capture-system skill. Standard library only (Python 3.11+).

  card.py check   CARD [--root DIR ...]   validate the structure and verify every evidence span
  card.py render  CARD [--root DIR ...]   check, stamp the files digest, write system-card.md next to CARD
  card.py stale   CARD [--root DIR ...]   say whether the cited files changed since the card was rendered
  card.py gaps    CARD                    list the "why" that nobody has answered (interview material)

Roots: evidence paths are relative to the repository root (the default root is the folder that contains
.knowledge/). Extra --root folders are tried in order, for docs kept outside the repository.

Rules (same as backend/knowledge/system_card.py, which the agent uses):
  - a code or doc claim needs at least one evidence span: {path, lines "12" or "12-48", quote}
  - the quote must appear in those lines of that file
  - a developer claim needs `by`; a not_recorded claim may have empty text
Exit code 1 when anything fails, with one line per problem.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SOURCES = ("code", "doc", "developer", "not_recorded")
LINES = re.compile(r"^\d+(-\d+)?$")
SOURCE_TAG = {"code": "code", "doc": "doc", "developer": "developer", "not_recorded": "not recorded"}


# --------------------------------------------------------------------------- walking the card

def claims(card: dict) -> list[tuple[str, dict]]:
    """(where, claim) for every claim in the card."""
    s = card.get("system", {})
    out = [("system.summary", s.get("summary"))]
    out += [(f"system.consumers[{i}]", c) for i, c in enumerate(s.get("consumers", []))]
    out += [(f"components[{c.get('name')}]", c.get("responsibility")) for c in card.get("components", [])]
    out += [(f"runtime[{r.get('name')}]", r.get("what")) for r in card.get("runtime", [])]
    out += [(f"flows[{f.get('name')}].step {i}", st.get("step"))
            for f in card.get("flows", []) for i, st in enumerate(f.get("steps", []), 1)]
    for t in card.get("stack", []):
        out += [(f"stack[{t.get('tech')}].used_for", t.get("used_for")), (f"stack[{t.get('tech')}].why", t.get("why"))]
    for d in card.get("decisions", []):
        k = f"decisions[{d.get('title')}]"
        out += [(f"{k}.problem", d.get("problem")), (f"{k}.choice", d.get("choice")), (f"{k}.why", d.get("why"))]
        out += [(f"{k}.consequence {i}", c) for i, c in enumerate(d.get("consequences", []), 1)]
    out += [(f"configuration[{c.get('name')}]", c.get("meaning")) for c in card.get("configuration", [])]
    out += [(f"limits[{i}]", c) for i, c in enumerate(card.get("limits", []))]
    out += [(f"security[{i}]", c) for i, c in enumerate(card.get("security", []))]
    for d in card.get("drift", []):
        out += [(f"drift[{d.get('topic')}].docs_say", d.get("docs_say")), (f"drift[{d.get('topic')}].code_says", d.get("code_says"))]
    return out


def evidence(card: dict) -> list[tuple[str, dict]]:
    out = [(where, e) for where, c in claims(card) if isinstance(c, dict) for e in c.get("evidence", [])]
    out += [(f"diagrams[{d.get('title')}]", e) for d in card.get("diagrams", []) for e in d.get("derived_from", [])]
    out += [(f"reusable_pieces[{p.get('name')}]", p.get("location")) for p in card.get("reusable_pieces", [])]
    return out


def ref(e: dict) -> str:
    return f"{e.get('path')}:{e.get('lines')}"


# --------------------------------------------------------------------------- checks

REQUIRED = ("source", "system", "components", "flows", "stack", "decisions")
MERMAID_TYPES = ("flowchart", "graph", "sequenceDiagram", "stateDiagram-v2", "stateDiagram", "classDiagram", "erDiagram")


def validate(card: dict) -> list[str]:
    problems = [f"missing section: {k}" for k in REQUIRED if k not in card]
    src = card.get("source", {})
    for k in ("generated_at", "generator"):
        if not src.get(k):
            problems.append(f"source.{k} is required")
    if src.get("status", "draft") not in ("draft", "reviewed"):
        problems.append("source.status must be draft or reviewed")
    for k in ("name", "repo", "project_id", "summary"):
        if not card.get("system", {}).get(k):
            problems.append(f"system.{k} is required")
    for where, c in claims(card):
        if not isinstance(c, dict):
            problems.append(f"{where}: missing claim")
            continue
        source, text = c.get("source"), (c.get("text") or "").strip()
        if source not in SOURCES:
            problems.append(f"{where}: source must be one of {', '.join(SOURCES)}")
        elif source in ("code", "doc") and not c.get("evidence"):
            problems.append(f"{where}: a {source} claim needs evidence")
        elif source == "developer" and not c.get("by"):
            problems.append(f"{where}: a developer claim needs `by`")
        if source != "not_recorded" and not text:
            problems.append(f"{where}: needs text")
    for where, e in evidence(card):
        if not isinstance(e, dict) or not e.get("path") or not LINES.match(str(e.get("lines", ""))) \
                or len(e.get("quote") or "") < 3:
            problems.append(f"{where}: evidence needs path, lines like 12 or 12-48, and a quote of 3+ characters")
    for p in card.get("reusable_pieces", []):
        if p.get("unit") not in ("module", "endpoint") or p.get("reuse_type") not in ("import", "copy", "call_endpoint"):
            problems.append(f"reusable_pieces[{p.get('name')}]: unit module|endpoint, reuse_type import|copy|call_endpoint")
    for d in card.get("diagrams", []):
        first = next((ln.strip() for ln in (d.get("source") or "").splitlines() if ln.strip()), "")
        if d.get("kind", "mermaid") != "mermaid" or not first:
            problems.append(f"diagrams[{d.get('title')}]: needs Mermaid source")
        elif first.split()[0] not in MERMAID_TYPES:
            problems.append(f"diagrams[{d.get('title')}]: first line must start with one of {', '.join(MERMAID_TYPES)}")
    return problems


def resolve(path: str, roots: list[Path]) -> Path | None:
    for root in roots:
        p = (root / path).resolve()
        if p.is_file() and root.resolve() in p.parents:
            return p
    return None


def verify(card: dict, roots: list[Path]) -> list[str]:
    problems, cache = [], {}
    for where, e in evidence(card):
        if not isinstance(e, dict) or not LINES.match(str(e.get("lines", ""))):
            continue  # reported by validate()
        f = resolve(e["path"], roots)
        if f is None:
            problems.append(f"{where}: {ref(e)}: file not found")
            continue
        lines = cache.setdefault(f, f.read_text(errors="replace").splitlines())
        a, _, b = str(e["lines"]).partition("-")
        a, b = int(a), int(b or a)
        if a < 1 or b < a or b > len(lines):
            problems.append(f"{where}: {ref(e)}: lines out of range (file has {len(lines)})")
        elif e["quote"] not in "\n".join(lines[a - 1 : b]):
            problems.append(f"{where}: {ref(e)}: quote not found: {e['quote']!r}")
    return problems


def digest(card: dict, roots: list[Path]) -> str:
    h = hashlib.sha256()
    for path in sorted({e["path"] for _, e in evidence(card) if isinstance(e, dict) and e.get("path")}):
        f = resolve(path, roots)
        h.update(path.encode() + b"\0" + (f.read_bytes() if f else b"<missing>") + b"\0")
    return h.hexdigest()


def coverage(card: dict) -> dict[str, int]:
    out = dict.fromkeys(SOURCES, 0)
    for _, c in claims(card):
        if isinstance(c, dict) and c.get("source") in out:
            out[c["source"]] += 1
    return out


# --------------------------------------------------------------------------- markdown

def _claim(c: dict) -> str:
    if c["source"] == "not_recorded":
        return "_Not recorded._" + (f" {c['text']}" if c.get("text") else "")
    refs = ", ".join(f"`{ref(e)}`" for e in c.get("evidence", []))
    who = f" ({c['by']})" if c.get("by") else ""
    return f"{c['text']} <sub>[{SOURCE_TAG[c['source']]}{who}{': ' + refs if refs else ''}]</sub>"


def render(card: dict) -> str:
    s, src, cov = card["system"], card["source"], coverage(card)
    out = [
        f"# {s['name']}: system card",
        "",
        f"Repository `{s['repo']}` · project `{s['project_id']}`" + (f" · owner {s['owner']}" if s.get("owner") else ""),
        f"Commit `{(src.get('commit_sha') or 'unknown')[:12]}` · generated {src['generated_at']} by {src['generator']} · "
        f"status **{src.get('status', 'draft')}**"
        + (f", reviewed by {src['reviewed_by']} on {src.get('reviewed_at')}" if src.get("reviewed_by") else ""),
        "",
        (f"> Every line says where it comes from: **code**, **doc**, **developer**, or **not recorded**. "
         f"This card has {cov['code']} code-backed, {cov['doc']} doc-backed, {cov['developer']} developer and "
         f"{cov['not_recorded']} not-recorded statements."),
        "",
        "## What it does",
        _claim(s["summary"]),
        "",
    ]
    if s.get("consumers"):
        out += ["**Used by**", *[f"- {_claim(c)}" for c in s["consumers"]], ""]
    if card.get("diagrams"):
        out += ["## Diagrams"]
        for d in card["diagrams"]:
            out += ["", f"### {d['title']}", "", "```mermaid", d["source"].strip(), "```"]
            if d.get("derived_from"):
                out.append(f"<sub>Drawn from {', '.join(f'`{ref(e)}`' for e in d['derived_from'])}</sub>")
        out.append("")
    out += ["## Components", "", "| Component | Responsibility |", "|---|---|"]
    out += [f"| {c['name']} | {_claim(c['responsibility'])} |" for c in card["components"]]
    out.append("")
    if card.get("runtime"):
        out += ["## What runs", "", "| Process | What it does |", "|---|---|"]
        out += [f"| {r['name']} | {_claim(r['what'])} |" for r in card["runtime"]]
        out.append("")
    out.append("## How it works")
    for f in card["flows"]:
        out += ["", f"### {f['name']}", *[f"{i}. {_claim(st['step'])}" for i, st in enumerate(f["steps"], 1)]]
    out += ["", "## Technology and why", "", "| Technology | Used for | Why |", "|---|---|---|"]
    out += [f"| {t['tech']} | {_claim(t['used_for'])} | {_claim(t['why'])} |" for t in card["stack"]]
    out += ["", "## Key decisions"]
    for d in card["decisions"]:
        status = d.get("status", "active")
        out += ["", f"### {d['title']}" + ("" if status == "active" else f" ({status})"), f"- **Problem:** {_claim(d['problem'])}"]
        if d.get("options"):
            out.append(f"- **Options considered:** {'; '.join(d['options'])}")
        out += [f"- **Chosen:** {_claim(d['choice'])}", f"- **Why:** {_claim(d['why'])}"]
        out += [f"- **Consequence:** {_claim(c)}" for c in d.get("consequences", [])]
    if card.get("configuration"):
        out += ["", "## Configuration", "", "| Setting | Value | Meaning |", "|---|---|---|"]
        out += [f"| `{c['name']}` | {('`' + c['value'] + '`') if c.get('value') else ''} | {_claim(c['meaning'])} |"
                for c in card["configuration"]]
    if card.get("limits"):
        out += ["", "## Limits and gotchas", *[f"- {_claim(c)}" for c in card["limits"]]]
    if card.get("security"):
        out += ["", "## Security model", *[f"- {_claim(c)}" for c in card["security"]]]
    if card.get("drift"):
        out += ["", "## Where the docs and the code disagree", "",
                "The code is what runs today. Fix the doc or the code, then update this card.", ""]
        for d in card["drift"]:
            out += [f"### {d['topic']}", f"- **Docs say:** {_claim(d['docs_say'])}", f"- **Code says:** {_claim(d['code_says'])}",
                    f"- **Impact:** {d['impact']}", ""]
    if card.get("reusable_pieces"):
        out += ["## Reusable pieces", "", "| Piece | Unit | How to reuse | Where |", "|---|---|---|---|"]
        out += [f"| {p['name']} | {p['unit']} | {p['reuse_type']}: `{p['usage']}` | `{ref(p['location'])}` |"
                for p in card["reusable_pieces"]]
        out.append("")
    if card.get("open_questions"):
        out += ["## Open questions for the team", *[f"- [ ] {q}" for q in card["open_questions"]], ""]
    if card.get("not_covered"):
        out += ["## Not covered by this card", *[f"- {n}" for n in card["not_covered"]], ""]
    return "\n".join(out).rstrip() + "\n"


def gaps(card: dict) -> list[str]:
    """Every not-recorded claim, phrased as where it sits; the skill turns these into interview questions."""
    return [f"{where}: {c.get('text') or '(empty)'}" for where, c in claims(card)
            if isinstance(c, dict) and c.get("source") == "not_recorded"]


# --------------------------------------------------------------------------- CLI

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("check", "render", "stale", "gaps"))
    ap.add_argument("card", type=Path)
    ap.add_argument("--root", type=Path, action="append", default=[])
    args = ap.parse_args()
    try:
        card = json.loads(args.card.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        print(f"✗ cannot read {args.card}: {exc}")
        return 1
    repo = args.card.resolve().parent.parent if args.card.resolve().parent.name == ".knowledge" else Path.cwd()
    roots = [repo, *args.root]

    if args.cmd == "gaps":
        for g in gaps(card):
            print(g)
        return 0
    if args.cmd == "stale":
        old, new = card.get("source", {}).get("files_digest"), digest(card, roots)
        print("fresh" if old == new else f"stale: cited files changed since the card was rendered ({(old or 'none')[:12]} -> {new[:12]})")
        return 0 if old == new else 1

    problems = validate(card)
    problems += verify(card, roots) if not problems else []
    cov = coverage(card)
    print(f"{len(evidence(card))} evidence spans, {len(claims(card))} claims "
          f"(code {cov['code']}, doc {cov['doc']}, developer {cov['developer']}, not recorded {cov['not_recorded']})")
    for p in problems:
        print(f"  ✗ {p}")
    if problems:
        return 1
    print("  ✓ structure valid; every span exists and contains its quote")
    if args.cmd == "render":
        card["source"]["files_digest"] = digest(card, roots)
        args.card.write_text(json.dumps(card, indent=2, ensure_ascii=False) + "\n")
        md = args.card.with_name("system-card.md")
        md.write_text(render(card))
        print(f"  wrote {md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
