#!/usr/bin/env python3
"""What changed since the system card was written, and does the card need an update? Standard library only.

  changes.py plan    REPO [--card PATH] [--base SHA] [--head REF] [--out plan.json]
  changes.py pr-body REPO --plan plan.json [--card PATH] [--out body.md]

`plan` compares the commit the card was written at (source.commit_sha, or --base) with HEAD:
  - which files changed, grouped as code, tests, docs, manifests, migrations, other
  - which of them the card cites
  - new decisions: dependencies, infrastructure signals, HTTP routes and environment variables that exist
    at HEAD but not at the base. Each becomes a "why" question for the owner.
and decides:
  none    the card is fresh and nothing it cites changed
  skip    only tests, docs or files the card does not describe changed
  update  code, manifests or cited files changed: re-run /capture-system --update --auto

`pr-body` writes the pull request description: what changed, what the card now says (counts, drift, state)
and a checklist of the owner's "why" questions. No LLM is involved in either command.

In GitHub Actions, `plan` also writes action=... and questions=N to $GITHUB_OUTPUT.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import card as cardlib
import scan as scanlib

CARD_REL = ".knowledge/system-card.json"
MANIFESTS = ("pyproject.toml", "package.json", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "Gemfile",
             "Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def kind_of(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    if name in MANIFESTS or name.startswith("requirements") and name.endswith(".txt"):
        return "manifests"
    if scanlib.MIGRATION_RX.search(path):
        return "migrations"
    if scanlib.TEST_RX.search(path):
        return "tests"
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix in scanlib.DOC_SUFFIXES:
        return "docs"
    if suffix in scanlib.LANG:
        return "code"
    return "other"


def snapshot(repo: Path, ref: str, dest: Path) -> Path:
    """The repository as it was at `ref`, unpacked into dest (git archive, so nothing touches the work tree)."""
    data = subprocess.run(["git", "-C", str(repo), "archive", ref], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")
    return dest


def _deps(facts: dict) -> set[str]:
    """Declared dependency names, without versions or extras."""
    names = (re.split(r"[<>=~^;\[\s!]", str(d).strip(), maxsplit=1)[0].lower()
             for m in facts["manifests"] for d in m.get("dependencies", []))
    return {n for n in names if n}


def plan(repo: Path, card_path: Path, base: str | None, head: str) -> dict:
    card = json.loads(card_path.read_text()) if card_path.is_file() else None
    base = base or (card or {}).get("source", {}).get("commit_sha")
    if card is None:
        return {"action": "update", "reason": "no system card yet: run /capture-system", "base": None, "head": head,
                "changed": {}, "cited_changed": [], "new": {}, "questions": []}
    if not base:
        return {"action": "update", "reason": "the card has no commit to compare with", "base": None, "head": head,
                "changed": {}, "cited_changed": [], "new": {}, "questions": []}

    changed_files = [p for p in git(repo, "diff", "--name-only", f"{base}..{head}").splitlines()
                     if p and not p.startswith(".knowledge/")]
    changed: dict[str, list[str]] = {}
    for p in changed_files:
        changed.setdefault(kind_of(p), []).append(p)
    cited = {e["path"] for _, e in cardlib.evidence(card) if isinstance(e, dict) and e.get("path")}
    cited_changed = sorted(cited & set(changed_files))

    with tempfile.TemporaryDirectory() as tmp:
        before = scanlib.scan(snapshot(repo, base, Path(tmp) / "base"))
        after = scanlib.scan(snapshot(repo, head, Path(tmp) / "head"))
    routes = lambda f: {f"{r['method']} {r['path']}" for r in f["routes"]}
    declared = lambda f: {k for k, v in f["signals"].items() if v["declared"]}
    new = {
        "dependencies": sorted(_deps(after) - _deps(before)),
        "infrastructure": sorted(declared(after) - declared(before)),
        "routes": sorted(routes(after) - routes(before)),
        "env_vars": sorted(set(after["env_vars"]) - set(before["env_vars"])),
        "removed_routes": sorted(routes(before) - routes(after)),
    }
    questions = [f"New dependency `{d}`: what is it for, and why this one over what the system already uses?"
                 for d in new["dependencies"]]
    questions += [f"New infrastructure `{s}` ({after['signals'][s]['category']}): why was it added, and what "
                  f"does it replace or depend on?" for s in new["infrastructure"] if s not in new["dependencies"]]
    questions += [f"New endpoint `{r}`: who calls it, and how is it authenticated?" for r in new["routes"]]
    questions += [f"Endpoint `{r}` was removed: what replaced it, and who used it?" for r in new["removed_routes"]]
    questions += [f"New setting `{v}`: what does it control, and what is a safe default?" for v in new["env_vars"]]

    describes_code = bool(changed.get("code") or changed.get("manifests") or cited_changed)
    if describes_code or any(new.values()):
        action, reason = "update", f"{len(changed_files)} files changed, {len(cited_changed)} of them cited by the card"
    elif changed_files:
        action, reason = "skip", "only tests, docs or files the card does not describe changed"
    else:
        action, reason = "none", "nothing changed since the card was written"
    return {"action": action, "reason": reason, "base": base, "head": git(repo, "rev-parse", head).strip(),
            "changed": changed, "cited_changed": cited_changed, "new": new, "questions": questions}


def base_card(repo: Path, base: str | None) -> dict:
    """The card as it was at the base commit, or {} when there is none."""
    if not base:
        return {}
    try:
        return json.loads(git(repo, "show", f"{base}:{CARD_REL}"))
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        return {}


def pr_body(p: dict, card_path: Path, roots: list[Path]) -> str:
    card = json.loads(card_path.read_text())
    old = base_card(roots[0], p.get("base")) if roots else {}
    cov = cardlib.coverage(card)
    problems = cardlib.validate(card) or cardlib.verify(card, roots)
    lines = [
        "## System card update",
        "",
        (f"The code changed since the system card was written (`{(p['base'] or 'none')[:10]}` → `{p['head'][:10]}`). "
        "This pull request refreshes `.knowledge/system-card.json` and `.md`. Nothing here is merged until the "
        "owner reviews it."),
        "",
        f"- **Why it ran:** {p['reason']}",
        f"- **Card check:** {'✓ every evidence span still matches' if not problems else f'✗ {len(problems)} problems'}",
        (f"- **Statements:** {cov['code']} from code, {cov['doc']} from docs, {cov['developer']} from the team, "
        f"{cov['not_recorded']} not recorded"),
        f"- **Docs vs code mismatches:** {len(card.get('drift', []))}",
        "",
    ]
    if p["changed"]:
        lines += ["### What changed", ""]
        for kind in ("code", "manifests", "migrations", "tests", "docs", "other"):
            files = p["changed"].get(kind, [])
            if files:
                shown = ", ".join(f"`{f}`" for f in files[:8]) + (f" and {len(files) - 8} more" if len(files) > 8 else "")
                lines.append(f"- **{kind}** ({len(files)}): {shown}")
        if p["cited_changed"]:
            lines.append(f"- **Cited by the card:** {', '.join(f'`{f}`' for f in p['cited_changed'])}")
        lines.append("")
    gained = {
        "New decisions": [d["title"] for d in card.get("decisions", [])
                          if d["title"] not in {x["title"] for x in old.get("decisions", [])}],
        "New docs-vs-code mismatches": [d["topic"] for d in card.get("drift", [])
                                        if d["topic"] not in {x["topic"] for x in old.get("drift", [])}],
        "New limits": [c["text"] for c in card.get("limits", [])
                       if c["text"] not in {x["text"] for x in old.get("limits", [])}],
    }
    if old and any(gained.values()):
        lines += ["### What the card now says", ""]
        for title, items in gained.items():
            lines += [f"**{title}**", *[f"- {i}" for i in items], ""] if items else []
    card_questions = [q for q in card.get("open_questions", []) if q not in set(old.get("open_questions", []))]
    if p["questions"] or card_questions:
        p = {**p, "questions": [*card_questions, *p["questions"]]}
        lines += ["### Questions for the owner", "",
                  ("The code shows what changed, not why. Answer in a review comment, or edit the card's `why` with "
                  "`\"source\": \"developer\"` and your name in `by`. Unanswered items stay *not recorded*."), ""]
        lines += [f"- [ ] {q}" for q in p["questions"]]
        lines.append("")
    if problems:
        lines += ["### Evidence that no longer checks out", "", *[f"- {x}" for x in problems[:20]], ""]
    lines += ["<sub>Generated by the capture-system skill. The card is marked draft until the owner sets it to reviewed.</sub>"]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("plan", "pr-body"))
    ap.add_argument("repo", type=Path)
    ap.add_argument("--card", type=Path)
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--plan", type=Path)
    ap.add_argument("--root", type=Path, action="append", default=[])
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    repo = args.repo.resolve()
    card_path = args.card or repo / CARD_REL

    if args.cmd == "plan":
        result = plan(repo, card_path, args.base, args.head)
        text = json.dumps(result, indent=1)
        if gh := os.environ.get("GITHUB_OUTPUT"):
            with open(gh, "a") as f:
                f.write(f"action={result['action']}\nquestions={len(result['questions'])}\n")
        print(f"{result['action']}: {result['reason']}; {len(result['questions'])} questions for the owner")
    else:
        if not args.plan:
            ap.error("pr-body needs --plan")
        text = pr_body(json.loads(args.plan.read_text()), card_path, [repo, *args.root])
    if args.out:
        args.out.write_text(text if text.endswith("\n") else text + "\n")
    elif args.cmd == "pr-body":
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
