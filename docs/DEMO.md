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
| 1 | Ask (Sample Engineer) | "How many days a week can I work from home?" | Answers 3 days from **v2.0, effective 2026-03-01**; v1 is shown as superseded, not as the rule. Click citation **1** (or its source card) → the exact lines. Footnote facts come from metadata, not the model. |
| 2 | Ask | "What is the maximum number of retries in the Customer Notification Platform?" | Sources disagree: PRD says 3, architecture + `retry.py` + test + changelog say 5. The agent names the conflict and why 5 wins. |
| 3 | Ask | "Is there a sabbatical policy?" | No policy exists → it says so and lists what it checked. No guessing. |
| 4 | Find reusable work | E-commerce Platform → example *Order notifications (Project B)* → **Find reusable work** (~30–45s; the live progress list shows each step) | The headline is a confidence band set by code: **Confident match** (Reuse this / Reuse with gaps), **No confident match → Might be related, check it**, or **No strong match**; each card says why it is not more confident (match score under 0.60, no verified piece, the model did not recommend reuse). Best match Project A: **reuse and extend** or **reuse the design** (the model's call varies with how much weight it gives the TypeScript constraint; say so). The capability table shows the evidence for each capability (email/sms/retry = code + tests, push = not found). Gaps are specific (AuthHarbor JWT vs HMAC, no tenancy, no SMS receipts, Python vs Node). **Reusable pieces** lists each feature record, endpoints first: the unit (**Endpoint** = one HTTP route such as `POST /v1/notifications`, **Module** = code in one file), reuse type (call the endpoint / copy it / import it), how to use it, the verified file and lines, and what it needs (e.g. `schedule_retry(r, job)`, retry.py, needs redis + REDIS_URL). Project C: **build new** — its README says "reliable email delivery", but the code has no retry; the catalog refuses the README claim. **Pending review** banner: nothing is approved automatically. |
| 5 | Source viewer | Click a code citation on candidate A | Repo, commit SHA, file, line range. |
| 6 | Ask | "Show me the push notification module … push.py" | The file was deleted in v2.0.0 → it cites the changelog instead of inventing code. |
| 7 | Account menu (bottom left) → *HR Developer* | "Show me the retry implementation in Project A's notification-service repository." | Refused before any retrieval (trace shows no search step). Access is enforced in SQL, not by the model. |
| 8 | Slide / terminal | `evaluations/reports/e2e_*.json` | 20 golden cases graded by code: pass rate, citation recall, refusals, 0 safety violations. Plan for Week 2 (harness) and Week 3 (evals + model swap). |

## Likely questions

- **Why not let the LLM decide evidence status?** "README alone is not implementation" must hold on every model. File type decides it in code; the model only explains.
- **How do you stop hallucinated citations?** Sources are numbered; code drops any id it didn't hand out, and an answer with no valid citation is treated as unanswerable.
- **Why SubAPI?** Bootcamp rule: paid keys need approval. The provider layer is OpenAI-compatible, so production is a base-URL + key + model change.
- **Is the data real?** No. Fictional company, providers and repos, with deliberate traps (see `data/README.md`).
