# Rise Up — Week 1 write-up

**Name:** _you_ **Team:** individual **Track:** Engineering **Week:** 1 **Topic / blip:** Agentic frameworks (LangGraph)

## What I tried

An enterprise knowledge agent. It answers policy questions, and it finds features in other projects that a new requirement could reuse. Every answer cites the file, lines and version or commit it came from.

It runs on one LangGraph graph of 14 nodes, over Postgres with pgvector. The data is synthetic: three projects, three repos and versioned policies, with traps built in.

## What worked

- **Graded by code, not by eye.** I ran 20 golden cases through the full agent. Code grades each one on intent, required citations, correct refusals, and forbidden or deleted sources.
  - Latest run: **20/20 pass**, citation recall **100%**, refusals **100%**, **0 safety violations**, average **20 s** per question.
  - It is not stable at 100%: the four full runs this week scored 85%, 90%, 90% and 100%. The misses came from the LLM's intent varying between runs, which is the Week 3 target.
  - The keyword baseline with no LLM gets 70% intent accuracy; with the LLM it is 90–100% across runs.
- **Search measured separately.** Over the same cases, recall is 97% at k=8 and 87% at k=4, with 0 access or secret leaks. 25 unit and integration tests pass.
- **The traps are handled:**
  - It reports 3 WFH days (v2) and marks the 2-day v1 as superseded.
  - It points out the PRD-vs-code conflict on the retry limit (3 vs 5) and says 5 is right.
  - It says there is no sabbatical policy instead of guessing.
  - It cites the changelog for the deleted `push.py` instead of inventing code.
  - It refuses a user who lacks access before any search runs.
  - It doesn't trust a README that claims "reliable email delivery" when the code has no retry.

## What I'd reuse

- **Code decides trust, the LLM explains.** Code sets evidence status from the type of file (code, test, docs). Sources are given to the model numbered, and code removes any citation id it didn't hand out. Version and effective date in footnotes come from metadata. If the model recommends reuse but there is only documentation, code downgrades it.
- **Access is enforced in the SQL `WHERE` clause.** Rows the user can't read are never fetched, so they can't leak through ranking or counts.
- **The eval scripts** in `evaluations/`: `retrieval_eval.py` and `e2e_eval.py`. Both are graded by code and save JSON reports, so each change shows up as a before-and-after number.
- **A provider-agnostic LLM layer** that works with Arjun's SubAPI, OpenAI or Anthropic. Switching models is a config change, which Week 3 needs.

## What I'd warn others about

- **SubAPI only supports Chat Completions**, not the Responses API, and it leaves schema enforcement to the CLI. Validate every structured output yourself, and set `max_retries=0`, because retry loops burn allowance once the gateway pauses at your limit.
- **Keyword matching sees "no retry" as retry.** My capability check counted "No queue, no retry, no delivery tracking" as evidence of retry until I ignored lines that negate a capability.
- **Secret scanners are easy to make too broad.** Mine flagged `const token = header.slice(...)` and dropped a file one of the golden cases needs.
- **Incremental re-indexing hides chunker changes.** Files whose content hasn't changed are skipped, so put a pipeline version into the content hash.
- **LLM intent flips on vague questions.** "Do we have the notification thing?" split about 50/50 between two intents. A rule-based guard now asks a clarifying question when confidence is low and nothing specific is named.
- **Exact-phrase grading of answers isn't reliable.** Matching must-mention phrases word for word only reaches about 60% even on good answers. Week 3 will use an LLM judge, checked by hand.

## Where is the documentation / repo

- Repo: https://github.com/akbar-techjays/enterprise-intelligence-agent (private — grant access to reviewers or make public)
- Docs in the repo: `README.md` (how to run), `docs/PLAN.md` (plan, decisions, results by day), `docs/DEMO.md` (demo script), `data/README.md` (dataset and its traps)

## What I'll demo

A live UI (Assistant and Feature Discovery screens) using Project B's notification requirement:
- Project A: reuse and extend, with evidence for each capability, specific gaps, and a pending-review banner.
- Project C: build new.
- Clicking a citation opens the exact lines at the commit.
- The WFH, retry-conflict and sabbatical answers.
- An unauthorized user being refused.
- The eval report.

**Next:**
- Week 2 (harness): checkpointed multi-turn threads, real human approval via LangGraph `interrupt()`, an audit log, token and cost tracking, and prompt-injection tests.
- Week 3: a larger golden set and a model-swap comparison (Haiku, Sonnet and Opus, plus the no-LLM baseline).
