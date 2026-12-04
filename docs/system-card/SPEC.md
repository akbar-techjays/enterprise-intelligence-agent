# System card format

A system card explains how one system is built and why, for an engineer who has never seen it. It is the
answer to "we built a chatbot" not being enough: it says which framework, how a request flows, which
decisions were made and what they cost.

One card per repository, kept in the repository:

```
<repo>/.knowledge/system-card.json   source of truth (the agent reads this)
<repo>/.knowledge/system-card.md     generated from the JSON for people (diagrams render on GitHub)
```

Reference example: [notification-service card](../../data/github_repos/notification-service/.knowledge/system-card.md).
JSON Schema: [system-card.schema.json](system-card.schema.json). Code: `backend/knowledge/system_card.py`.

## Sections

| Section | What it holds | Typical source |
|---|---|---|
| What it does | One paragraph, plus who calls it | code, docs |
| Diagrams | Architecture, main flow, state machine (Mermaid) | drawn from cited code |
| Components | Each part and its job | code |
| How it works | Each main flow, step by step | code |
| Technology and why | Each framework, provider or store, what it is used for, why it was picked | code + ADR or developer |
| Key decisions | Problem, options considered, choice, why, consequences | ADRs, changelog, developer |
| Configuration | Settings that change behaviour, with defaults | code |
| Limits and gotchas | What surprises people; what not to rely on | code, docs |
| Where docs and code disagree | Each mismatch, with both sides cited | code vs docs |
| Reusable pieces | Modules and endpoints another team can use, with location | feature catalog |
| Open questions | Every "why" nobody has answered yet | generated from not-recorded claims |

## Every statement says where it comes from

| Source | Meaning | Rule |
|---|---|---|
| `code` | Proven by code or config | At least one evidence span |
| `doc` | Stated by an ADR, changelog, README or design doc | At least one evidence span |
| `developer` | Said by a person during capture: the "why" code cannot show | `by` names who said it |
| `not_recorded` | Nobody has said | Becomes an open question; never guessed |

An evidence span is `path`, `lines` and a short `quote` that must appear in those lines.
`python -m knowledge verify` checks every span against the files, so a card cannot cite code that is not there.
`render` refuses to write the Markdown while any span is broken.

## Freshness

The card records the commit and a SHA-256 digest of every file it cites. When the code changes, the digest
changes, and the agent treats the card as possibly stale: it still uses it for the big picture but checks
the code for anything specific (Phase D). The GitHub Action in Phase E updates the card on merge to main.

## What the reference example shows

The notification-service card was written by hand from the code and docs, to fix the format before the
capture skill exists. No developer was interviewed, so it has no `developer` claims: every "why" that is
not in an ADR is marked not recorded and listed as an open question.

Building it surfaced four places where the docs and the code disagree, which is the kind of finding a
plain search index does not give:

- The PRD says 3 retries; the code does 5 (raised in v2.1.0).
- The architecture doc says statuses are stored in PostgreSQL; the code keeps them in memory.
- The changelog and ADR-002 say MailPost webhooks are signature-checked; the code does not check them.
- ADR-001 says retries are picked up every second; the worker does it every 0.5 s.

## Commands

From `backend/`:

```bash
uv run python -m knowledge verify ../data/github_repos/notification-service/.knowledge/system-card.json \
  --root ../data/github_repos/notification-service --root ../data
uv run python -m knowledge render  <same arguments>   # verify, stamp the digest, write system-card.md
uv run python -m knowledge schema ../docs/system-card/system-card.schema.json
```

## Phases

| Phase | Output | Status |
|---|---|---|
| A | This format, a verifier, and a reference card | Done |
| B | `/capture-system` skill (`skills/capture-system/`): reads the repo, asks the developer the "why" questions, writes and verifies the card | Done; tested in `--auto` mode on storefront |
| C | Run the skill on a large public repository (Netflix Dispatch) | Done: [example card](examples/dispatch/system-card.md) |
| D | Index cards; answer "how was X built" from the card first and the code when needed; show diagrams | Done: 7/7 card questions pass (`evaluations/test_cases/system_cards.json`) |
| E | GitHub Action: update the card on merge, open a PR asking the owner about new decisions | Done: [workflow](../../skills/capture-system/ci/), [simulated run](examples/update-kafka/) |

## How the agent uses cards (Phase D)

- **Indexing.** `python -m ingestion` finds `<repo>/.knowledge/system-card.json` for every repository in the
  manifest, validates it, re-checks every evidence span, and indexes it as one document (`doc_type
  system_card`) with a chunk per section. Each chunk is tagged with the card's state:
  - `current`: every span checks out and the cited files are unchanged.
  - `stale`: a cited file changed after the card was rendered.
  - `broken`: some span no longer matches.

  An invalid card is reported and skipped. Cards are not used by the feature catalog.
- **Answering.** For project and technical questions, the agent retrieves card sections first, but at most
  two of them, so the docs and code they summarise still fit. The answer rules say:
  - Use the card for the big picture, design, decisions and limits.
  - Say "the team says" for developer lines.
  - Say "not recorded" instead of guessing.
  - Prefer code for exact values.
  - Warn when a card is stale or broken.
- **Access.** Cards follow project access, like everything else. A user without access to a project gets
  no card sections from it (case SC-07).
- **UI.** The **Systems** page lists the cards a user can see, with state, review status, a source mix bar,
  rendered Mermaid diagrams and every section. A cited card section in an answer links to the full card.
