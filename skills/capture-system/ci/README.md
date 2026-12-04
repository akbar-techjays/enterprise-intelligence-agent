# Keeping the system card current (Phase E)

`update-system-card.yml` runs on every push to `main`:

1. **Plan:** `scripts/changes.py plan`. No model is used. It compares the commit the card was written at with
   `HEAD` and decides:
   - **none:** nothing changed.
   - **skip:** only tests or docs changed.
   - **update:** code, manifests or cited files changed.

   It also lists new dependencies, infrastructure, endpoints and settings. Each one becomes a "why"
   question for the owner.
2. **Update:** only on `update`. Claude Code runs `/capture-system --update --auto` and rewrites only the
   sections the changed files feed. Answers the team gave earlier are kept while their evidence still
   checks out. New decisions are recorded as *not recorded*.
3. **Check:** `scripts/card.py render` fails the job if any evidence span is broken.
4. **Pull request:** never a direct commit. The description, from `changes.py pr-body`, lists:
   - what changed
   - which cited files moved
   - the card's statement counts and its docs-vs-code mismatches
   - a checklist of the owner's questions

   The card stays *draft* until the owner reviews it.

Merging the pull request changes only `.knowledge/`, so the next run plans **none** and does not loop.

## Set up in a repository

1. Copy the skill to `.claude/skills/capture-system/`. Create and review the first card with
   `/capture-system`, then commit `.knowledge/`.
2. Copy `ci/update-system-card.yml` to `.github/workflows/`.
3. Add the repository secret `ANTHROPIC_API_KEY`. This needs your organisation's approval: the update step
   sends the repository's code to Claude.
4. Optional: add `.knowledge/ @your-team` to `CODEOWNERS`, so the owners are asked to review automatically.

Running costs: **none** and **skip** cost nothing. An **update** usually takes a few minutes of Claude time,
because it only revisits the sections the changed files feed.

## Try it without GitHub

```bash
python3 .claude/skills/capture-system/scripts/changes.py plan . --out /tmp/plan.json
claude -p "/capture-system --update --auto"            # or run /capture-system --update in an interactive session
python3 .claude/skills/capture-system/scripts/card.py render .knowledge/system-card.json
python3 .claude/skills/capture-system/scripts/changes.py pr-body . --plan /tmp/plan.json
```

The workflow has not run on GitHub yet. The `claude` command-line flags (`--allowedTools`, `--max-turns`)
need checking on the first real run.
