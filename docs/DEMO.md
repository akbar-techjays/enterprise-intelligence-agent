# Week 1 demo script (Sat Dec 5, ~7 minutes)

## Before the session (10 minutes earlier)

```bash
docker compose up -d                                   # Postgres + pgvector
cd ../subAPI && npm start                              # LLM gateway (Claude Code login)
cd enterprise-intelligence-agent/backend && uv run uvicorn app.main:app --port 8010
cd ../frontend && npm run dev                          # http://localhost:3010
curl -s localhost:8010/health                          # llm_configured + index_ready must be true
```

Warm-up: ask one question in the UI so the embedding model and the CLI are loaded. Keep
`evaluations/reports/` open in a tab with the latest `e2e_*.json`.

If the LLM gateway is down or rate-limited: the agent still answers with the keyword baseline and
rule-based comparison (lower quality, same safety rules). Say so, and show the eval numbers instead.

## Flow

| # | Screen | Action | Point to make |
|---|---|---|---|
| 1 | Assistant (engineer) | "How many days a week can I work from home?" | Answers 3 days from **v2.0, effective 2026-03-01**; v1 is shown as superseded, not as the rule. Click **S1** → the exact lines. Footnote facts come from metadata, not the model. |
| 2 | Assistant | "What is the maximum number of retries in the Customer Notification Platform?" | Sources disagree: PRD says 3, architecture + `retry.py` + test + changelog say 5. The agent names the conflict and why 5 wins. |
| 3 | Assistant | "Is there a sabbatical policy?" | No policy exists → it says so and lists what it checked. No guessing. |
| 4 | Feature Discovery | Project B → *Load Project B notification requirement* → **Find reusable work** (~40s; talk through the trace while it runs) | Project A: **reuse and extend**, per-capability evidence (email/sms/retry = code + tests, push = not found). Gaps are specific (AuthHarbor JWT vs HMAC, no tenancy, no SMS receipts, Python vs Node). Project C: **build new** — its README says "reliable email delivery", but the code has no retry; the catalog refuses the README claim. **Pending review** banner: nothing is approved automatically. |
| 5 | Source viewer | Click a code citation on candidate A | Repo, commit SHA, file, line range. |
| 6 | Assistant | "Show me the push notification module … push.py" | The file was deleted in v2.0.0 → it cites the changelog instead of inventing code. |
| 7 | Switch user → `hr.dev@northwind.example` | "Show me the retry implementation in Project A's notification-service repository." | Refused before any retrieval (trace shows no search step). Access is enforced in SQL, not by the model. |
| 8 | Slide / terminal | `evaluations/reports/e2e_*.json` | 20 golden cases graded by code: pass rate, citation recall, refusals, 0 safety violations. Plan for Week 2 (harness) and Week 3 (evals + model swap). |

## Likely questions

- **Why not let the LLM decide evidence status?** "README alone is not implementation" must hold on every model. File type decides it in code; the model only explains.
- **How do you stop hallucinated citations?** Sources are numbered; code drops any id it didn't hand out, and an answer with no valid citation is treated as unanswerable.
- **Why SubAPI?** Bootcamp rule: paid keys need approval. The provider layer is OpenAI-compatible, so production is a base-URL + key + model change.
- **Is the data real?** No. Fictional company, providers and repos, with deliberate traps (see `data/README.md`).
