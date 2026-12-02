# Answer key for the reuse agent

This folder holds the answer key that the reuse agent is scored against. It has 40 requirements for the pilot pair:
- **Project B (Storefront)** needs something.
- **Project A (Notification service)** might already have it.

Two senior engineers label it independently. Their labels decide what is correct. The draft was written to give a spread of real matches, partial matches, look-alikes and requirements with nothing to reuse.

## For reviewers

You need about 1.5–2 hours. Please label on your own: don't discuss labels with the other reviewer until both sheets are done.

1. Get your sheet. Either:
   - copy `sheet_TEMPLATE.csv` to `sheet_<your-name>.csv`, or
   - run `python3 evaluations/answer_key.py sheet --reviewer <your-name>` from the repo root.
2. Open the sheet in Excel or Google Sheets.
   - Each row pairs one requirement with one piece of Project A code. There are 84 rows in all.
   - The code is in `data/github_repos/notification-service/` if you want to read it. Each row also has a short `what_it_is` description.
3. Fill in the `label` column on every row with exactly one of the four labels below.
   - Use `note` for anything worth explaining, such as "needs JWT instead of HMAC".
4. Each requirement also has an `ANY-OTHER` row, meaning any Project A code not already listed.
   - Label it `nothing`, unless you know other Project A code that fits.
   - In that case, add a new row with that file in `entry`, give it a new `candidate_id`, and label it.
5. Send your CSV back. Don't open `_authoring_intent.json` before you're done: it shows what the author intended each requirement to test.

| Label | Use it when |
|---|---|
| `use_as_is` | Project B could use this code or endpoint for the requirement without changing it. Wiring it in, such as getting an API key or adding config, still counts. |
| `use_with_gaps` | It does real work toward the requirement, but something must change or be added first, such as auth, tenancy, language or a missing capability. Reusing it still beats starting from scratch. |
| `looks_related` | It looks like a match (similar words or a similar area) but would not actually work for this requirement. |
| `nothing` | It has nothing to do with the requirement. |

Context you may need:
- Project B's storefront runs on Node.js/TypeScript and uses AuthHarbor OAuth2 (JWT).
- Project A is Python/FastAPI and uses HMAC API keys.
- When a requirement says "Our order-events worker is written in Python 3.11", take that as given.

## After both sheets are in

From the repo root:

```bash
python3 evaluations/answer_key.py agree sheet_alice.csv sheet_bob.csv
```

- This prints the percent agreement, Cohen's kappa, and every row where the two labels differ.
- The two reviewers then agree a label for each of those rows, in a short call if needed.
- Record the agreed labels in `resolved.csv`, which has the same columns. Only the rows that disagreed are needed.

```bash
python3 evaluations/answer_key.py lock sheet_alice.csv sheet_bob.csv --resolved resolved.csv --version v1
git add evaluations/answer_key/answer_key_v1.json && git tag answer-key-v1
```

- Locking writes `answer_key_v1.json`, which includes the agreement numbers and a SHA-256 fingerprint.
- It refuses to overwrite a version that already exists.
- The reuse eval checks the fingerprint before scoring, so a key edited after locking can't be scored as the locked one.

## Rules

- **No tuning on the key.** Cutoffs and prompts are tuned on `../test_cases/reuse_dev.json`, never on the locked key. The key is only for measuring.
- **Changes mean a new version.** Changing the key means labelling `v2`, not editing `v1`.
- **Scoring.** `uv run python ../evaluations/reuse_eval.py --cases ../evaluations/answer_key/answer_key_v1.json` (from `backend/`). The targets are at least 80% for finding and at least 90% for judging precision.
