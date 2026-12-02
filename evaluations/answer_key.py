"""Answer key workflow (week-1 decision 4): label independently, measure agreement, then lock.

  sheet   write a blank labelling sheet (CSV) for one reviewer
  agree   compare two filled sheets: percent agreement, Cohen's kappa, every disagreement
  lock    build the locked answer key from two sheets plus a resolution sheet for disagreements;
          refuses to overwrite an existing version and records the agreement and a SHA-256

Run from the repo root:
  python3 evaluations/answer_key.py sheet --reviewer alice
  python3 evaluations/answer_key.py agree alice.csv bob.csv
  python3 evaluations/answer_key.py lock alice.csv bob.csv --resolved resolved.csv --version v1

Labels: use_as_is | use_with_gaps | looks_related | nothing. A blank label is an error, so every row is
judged. Reviewers may add rows (any Project A file they think fits) with a new candidate_id.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent / "answer_key"
DRAFT = HERE / "requirements_v1_draft.json"
LABELS = ("use_as_is", "use_with_gaps", "looks_related", "nothing")
COLUMNS = ["requirement_id", "requirement", "candidate_id", "entry", "symbol", "what_it_is", "label", "note"]


def load_draft(path: Path = DRAFT) -> dict:
    return json.loads(path.read_text())


def sheet_rows(draft: dict) -> list[dict]:
    rows = []
    for r in draft["requirements"]:
        for c in r["candidates"]:
            rows.append({"requirement_id": r["id"], "requirement": r["text"], "candidate_id": c["id"],
                         "entry": c["entry"], "symbol": c["symbol"], "what_it_is": c["what"], "label": "", "note": ""})
        # One open row per requirement: "anything else in Project A?" Answer nothing unless something fits.
        rows.append({"requirement_id": r["id"], "requirement": r["text"], "candidate_id": "ANY-OTHER",
                     "entry": "(any other Project A code)", "symbol": "", "label": "",
                     "what_it_is": "Anything in Project A not listed above. Label nothing, or add a row naming the file.",
                     "note": ""})
    return rows


def read_sheet(path: Path) -> dict[tuple[str, str], dict]:
    """{(requirement_id, candidate_id): row}. Every row must carry a valid label."""
    out = {}
    with path.open(newline="") as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            label = (row.get("label") or "").strip().lower()
            if label not in LABELS:
                raise SystemExit(f"{path.name} line {n}: label {label!r} is not one of {', '.join(LABELS)}")
            out[(row["requirement_id"], row["candidate_id"])] = {**row, "label": label}
    return out


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if not n:
        return None
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in LABELS) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def agreement(s1: dict, s2: dict) -> dict:
    keys = sorted(set(s1) | set(s2))
    # A row only one reviewer added counts as "nothing" for the other.
    a = [s1[k]["label"] if k in s1 else "nothing" for k in keys]
    b = [s2[k]["label"] if k in s2 else "nothing" for k in keys]
    disagreements = [{"requirement_id": k[0], "candidate_id": k[1], "reviewer_1": x, "reviewer_2": y}
                     for k, x, y in zip(keys, a, b, strict=True) if x != y]
    kappa = cohen_kappa(a, b)
    return {"rows": len(keys), "agreed": len(keys) - len(disagreements),
            "percent_agreement": round((len(keys) - len(disagreements)) / len(keys), 4) if keys else None,
            "cohen_kappa": round(kappa, 4) if kappa is not None else None,
            "label_counts": {"reviewer_1": dict(Counter(a)), "reviewer_2": dict(Counter(b))},
            "disagreements": disagreements}


def build_key(draft: dict, s1: dict, s2: dict, resolved: dict, version: str) -> dict:
    stats = agreement(s1, s2)
    open_rows = [d for d in stats["disagreements"] if (d["requirement_id"], d["candidate_id"]) not in resolved]
    if open_rows:
        ids = ", ".join(f"{d['requirement_id']}/{d['candidate_id']}" for d in open_rows)
        raise SystemExit(f"{len(open_rows)} disagreement(s) have no resolution: {ids}")
    texts = {r["id"]: r["text"] for r in draft["requirements"]}
    entries = {**{c["id"]: c for r in draft["requirements"] for c in r["candidates"]}}
    reqs = []
    for r in draft["requirements"]:
        pairs = []
        for k in sorted({k for k in (*s1, *s2) if k[0] == r["id"]}):
            label = resolved[k]["label"] if k in resolved else (s1.get(k) or s2.get(k))["label"]
            if k[1] == "ANY-OTHER" or label == "nothing":
                continue  # unlisted code is "nothing" by default
            row = s1.get(k) or s2.get(k)
            cand = entries.get(k[1], {"entry": row["entry"], "symbol": row.get("symbol", "")})
            pair = {"entry": cand["entry"], "label": label, "candidate_id": k[1]}
            if cand.get("symbol", "").split(" ")[0] in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                pair["symbol"] = cand["symbol"]  # several endpoints share api.py; modules match by file
            pairs.append(pair)
        reqs.append({"id": r["id"], "project": r["project"], "text": texts[r["id"]], "pairs": pairs})
    key = {"version": version, "locked": True, "locked_at": datetime.now(UTC).isoformat(timespec="seconds"),
           "status": "LOCKED answer key. Do not tune cutoffs or prompts on it; tune on test_cases/reuse_dev.json.",
           "scope": draft.get("scope"),
           "agreement": {k: v for k, v in stats.items() if k != "disagreements"},
           "resolved_disagreements": len(stats["disagreements"]),
           "requirements": reqs}
    body = json.dumps(key, indent=2, sort_keys=True)
    key["sha256"] = hashlib.sha256(body.encode()).hexdigest()
    return key


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sheet")
    p.add_argument("--reviewer", required=True)
    p = sub.add_parser("agree")
    p.add_argument("sheet1", type=Path)
    p.add_argument("sheet2", type=Path)
    p = sub.add_parser("lock")
    p.add_argument("sheet1", type=Path)
    p.add_argument("sheet2", type=Path)
    p.add_argument("--resolved", type=Path, help="CSV of the agreed label for each disagreement")
    p.add_argument("--version", required=True)
    args = ap.parse_args()
    draft = load_draft()

    if args.cmd == "sheet":
        out = HERE / f"sheet_{args.reviewer}.csv"
        with out.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(sheet_rows(draft))
        print(f"wrote {out} ({len(draft['requirements'])} requirements)")
    elif args.cmd == "agree":
        stats = agreement(read_sheet(args.sheet1), read_sheet(args.sheet2))
        print(f"{stats['agreed']}/{stats['rows']} rows agree ({stats['percent_agreement']:.0%}), "
              f"Cohen's kappa {stats['cohen_kappa']}")
        for d in stats["disagreements"]:
            print(f"  {d['requirement_id']} {d['candidate_id']}: {d['reviewer_1']} vs {d['reviewer_2']}")
    else:
        out = HERE / f"answer_key_{args.version}.json"
        if out.exists():
            raise SystemExit(f"{out.name} is locked already; make a new version instead of overwriting it")
        resolved = read_sheet(args.resolved) if args.resolved else {}
        key = build_key(draft, read_sheet(args.sheet1), read_sheet(args.sheet2), resolved, args.version)
        out.write_text(json.dumps(key, indent=2) + "\n")
        print(f"locked {out.name}: agreement {key['agreement']['percent_agreement']:.0%}, "
              f"kappa {key['agreement']['cohen_kappa']}, sha256 {key['sha256'][:12]}")
        print(f"next: git add {out.relative_to(HERE.parents[1])} && git tag answer-key-{args.version}")


if __name__ == "__main__":
    main()
