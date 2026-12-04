# System card fields

The card is one JSON object. `card.py check` enforces the rules below. `example-card.json` in this folder
is a complete card for a small notification service. Its doc evidence points at `project_documents/...`
because that project keeps its ADRs outside the repository; in a normal repository every path is
relative to the repository root.

## Building blocks

**Evidence**: `{"path": "src/app/retry.py", "lines": "33-42", "quote": "def schedule_retry"}`
- `path` is relative to the repository root.
- `lines` is `"12"` or `"12-48"`; the range must exist in the file.
- `quote` must appear, character for character, within those lines (3+ characters). Use a short,
  distinctive fragment of one line.

**Claim**: `{"text": "...", "source": "code" | "doc" | "developer" | "not_recorded", "evidence": [...], "by": "..."}`
- `code` and `doc` need evidence. `developer` needs `by`. `not_recorded` may have empty `text`, or a short
  note saying what is missing.

## Sections

```jsonc
{
  "card_version": "1.0",
  "source": {
    "commit_sha": "abc123… or null",
    "files_digest": null,              // filled by card.py render
    "generated_at": "2026-12-04",
    "generator": "capture-system skill",
    "status": "draft",                 // "reviewed" after the owner confirms
    "reviewed_by": null, "reviewed_at": null
  },
  "system": {
    "name": "Human name of the system", "repo": "repo-folder-name", "project_id": "project slug",
    "owner": "team or role, or null",
    "summary": Claim,                  // what it does, for whom, in 1–3 sentences
    "consumers": [Claim]               // who calls or uses it
  },
  "components":  [{"name": "API (api.py)", "responsibility": Claim}],
  "runtime":     [{"name": "Web server", "what": Claim}],   // optional: each process and how it starts
  "flows":       [{"name": "Sending a message", "steps": [{"step": Claim}]}],
  "diagrams":    [{"title": "Architecture", "kind": "mermaid", "source": "flowchart LR\n ...", "derived_from": [Evidence]}],
  "stack":       [{"tech": "Redis 7", "used_for": Claim, "why": Claim}],
  "decisions":   [{"title": "...", "problem": Claim, "options": ["..."], "choice": Claim, "why": Claim,
                   "consequences": [Claim], "status": "active" | "superseded" | "reverted"}],
  "configuration": [{"name": "REDIS_URL", "value": "default from code or null", "meaning": Claim}],
  "limits":      [Claim],             // gotchas, what breaks, what is not supported
  "security":    [Claim],             // optional: auth, authorisation, open routes, secrets
  "drift":       [{"topic": "...", "docs_say": Claim, "code_says": Claim, "impact": "why it matters"}],
  "reusable_pieces": [{"name": "...", "unit": "module" | "endpoint",
                       "reuse_type": "import" | "copy" | "call_endpoint",
                       "usage": "schedule_retry(r, job)" , "location": Evidence}],
  "open_questions": ["Plain questions for the team, one per unanswered gap that matters"],
  "not_covered": ["Parts deliberately left out, e.g. 'The Vue frontend internals'"]   // optional
}
```

Required: `source`, `system` (with `name`, `repo`, `project_id`, `summary`), `components`, `flows`,
`stack`, `decisions`. The rest may be empty lists.

## What good looks like

| Section | Good | Not good |
|---|---|---|
| summary | "Sends transactional email and SMS for internal services, retries failures through Redis, and tracks delivery." | "A robust, scalable notification microservice." |
| flow step | "Records the message as queued, then pushes the job onto notifications:pending" + span | "Handles the request" |
| why | ADR citation, or a developer's words with `by`, or `not_recorded` | "Probably chosen for performance" |
| limit | "Statuses live in memory: a restart loses them" + span | "Could be improved" |
| drift | PRD says 3 retries (span) vs `MAX_RETRIES = 5` (span) | A doc that is less detailed than the code |
