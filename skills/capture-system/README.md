# capture-system skill

A Claude Code skill that writes a verified **system card** for a repository: how the system is built and
why, with file-and-line evidence for every statement, Mermaid diagrams, and a list of places where the docs
and the code disagree. The knowledge agent answers "how was this built?" from these cards.

## Install

For yourself, in every repository:
```bash
mkdir -p ~/.claude/skills && cp -R skills/capture-system ~/.claude/skills/
```
For one repository only, copy it into that repository's `.claude/skills/` folder instead.

Needs Python 3.11 (standard library only).

## Use

In the repository you want to capture, start Claude Code and run:
```
/capture-system            # reads the code, then asks you 5–8 "why" questions (about 10 minutes)
/capture-system --auto     # no questions; unanswered "why" stays "not recorded"
/capture-system --update   # refresh an existing card after code changes
```
The card is written to `.knowledge/system-card.json` and `.knowledge/system-card.md`. Review it, then commit it.

## Files

| File | Purpose |
|---|---|
| `SKILL.md` | The steps Claude follows |
| `scripts/scan.py` | Lists routes, definitions, dependencies, signals, env vars, docs and tests with line numbers |
| `scripts/card.py` | `check` (structure + every evidence span), `render` (Markdown + freshness digest), `stale`, `gaps` |
| `reference/format.md` | Every field of the card |
| `reference/example-card.json` | A complete card for a small notification service |

The format and the checker match `backend/knowledge/system_card.py` in the agent; a test keeps them in step.
