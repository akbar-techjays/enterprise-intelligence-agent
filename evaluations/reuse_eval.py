"""Reuse eval: two separate scores, graded by code (week-1 decision 5).

Finding  did the right code show up?   recall@8 over pairs labelled use_as_is / use_with_gaps: the
         labelled entry point is among the first 8 reusable pieces the agent lists. Target >= 80%.
Judging  was the call right?             precision of confident picks: a candidate project in the
         "high" band is correct only if one of its pairs is labelled use_as_is / use_with_gaps.
         Target >= 90%. Look-alikes in the high band are also reported on their own (false yes),
         and requirements with nothing to reuse should end in "No strong match".

Scope (decision 6): prove it on one pair of repositories first. By default only the pilot pair is scored:
requirements from Project B (storefront, TypeScript) against Project A (notification-service, Python).
The run can only see those two projects, and only labels on Project A code count. --all-projects scores
every requirement against every project (hr-portal joins after the pilot passes).

Labels file: evaluations/test_cases/reuse_dev.json (provisional dev set) by default; the locked answer
key (decision 4) uses the same format and is passed with --cases.

Run from backend/:  uv run python ../evaluations/reuse_eval.py [--all-projects] [--cases FILE] [--ids RD-01,RD-04]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

POSITIVE = {"use_as_is", "use_with_gaps"}
RANK = {"use_as_is": 0, "use_with_gaps": 1, "looks_related": 2, "nothing": 3}
TOP_K = 8
TARGET_FINDING, TARGET_JUDGING = 0.8, 0.9
PILOT = {"requester": "project-b", "source": "project-a"}  # storefront needs it, notification-service has it
ALL_PROJECTS = ["project-a", "project-b", "project-c"]


def matches(record: dict, pair: dict) -> bool:
    loc = record.get("location") or {}
    if not loc.get("path", "").endswith(pair["entry"]):
        return False
    return not pair.get("symbol") or loc.get("section", "").upper() == pair["symbol"].upper()


def project_of(entry: str) -> str | None:
    return {"notification-service": "project-a", "storefront": "project-b", "hr-portal": "project-c"}.get(entry.split("/")[0])


def grade(req: dict, rec: dict | None) -> dict:
    cands = (rec or {}).get("candidates", [])
    records = [r for c in cands for r in c.get("features", [])][:TOP_K]
    pairs = req["pairs"]

    found = [p for p in pairs if p["label"] in POSITIVE and any(matches(r, p) for r in records)]
    positives = [p for p in pairs if p["label"] in POSITIVE]

    expected: dict[str, str] = {}
    for p in pairs:
        proj = project_of(p["entry"])
        if proj and RANK[p["label"]] < RANK.get(expected.get(proj, "nothing"), 3):
            expected[proj] = p["label"]

    picks = []
    for c in cands:
        band = (c.get("confidence") or {}).get("band", "related")
        exp = expected.get(c["project"], "nothing")
        picks.append({"project": c["project"], "band": band, "expected": exp,
                      "confident": band == "high", "correct": exp in POSITIVE})
    verdict = ((rec or {}).get("verdict") or {}).get("band", "none")
    return {
        "id": req["id"],
        "positives": len(positives), "found": len(found),
        "missed": [p["entry"] + (f" {p['symbol']}" if p.get("symbol") else "") for p in positives if p not in found],
        "picks": picks,
        "verdict": verdict,
        "nothing_case": not positives,
    }


def verify_lock(data: dict) -> str | None:
    """For a locked answer key: check its SHA-256 so an edited key is never scored as the locked one."""
    if not data.get("locked"):
        return None
    import hashlib

    body = json.dumps({k: v for k, v in data.items() if k != "sha256"}, indent=2, sort_keys=True)
    if hashlib.sha256(body.encode()).hexdigest() != data.get("sha256"):
        raise SystemExit(f"answer key {data.get('version')} was edited after it was locked (SHA-256 mismatch)")
    return f"locked answer key {data['version']} (sha256 {data['sha256'][:12]}); do not tune on these results"


def scope(requirements: list[dict], pilot: bool) -> list[dict]:
    """The pilot keeps Project B's requirements and only the labels on Project A code."""
    if not pilot:
        return requirements
    return [{**r, "pairs": [p for p in r["pairs"] if project_of(p["entry"]) == PILOT["source"]]}
            for r in requirements if r["project"] == PILOT["requester"]]


def summarize(rows: list[dict]) -> dict:
    positives = sum(r["positives"] for r in rows)
    confident = [p for r in rows for p in r["picks"] if p["confident"]]
    lookalikes = [p for r in rows for p in r["picks"] if p["expected"] == "looks_related"]
    should = [p for r in rows for p in r["picks"] if p["correct"]]
    nothing = [r for r in rows if r["nothing_case"]]
    return {
        "requirements": len(rows),
        "finding_recall_at_8": sum(r["found"] for r in rows) / positives if positives else None,
        "judging_precision": sum(p["correct"] for p in confident) / len(confident) if confident else None,
        "confident_picks": len(confident),
        "confident_coverage": sum(p["confident"] for p in should) / len(should) if should else None,
        "lookalike_false_yes": sum(p["confident"] for p in lookalikes) / len(lookalikes) if lookalikes else None,
        "lookalikes": len(lookalikes),
        "nothing_said_no_strong_match": sum(r["verdict"] == "none" for r in nothing) / len(nothing) if nothing else None,
    }


def main() -> None:
    from agent.graph import build_graph
    from agent.tools.pg_retriever import PgRetriever
    from app.core.auth import ORG_ID
    from app.core.db import get_engine

    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "evaluations" / "test_cases" / "reuse_dev.json"))
    ap.add_argument("--ids", default="")
    ap.add_argument("--all-projects", action="store_true", help="score every project, not just the pilot pair")
    args = ap.parse_args()
    pilot = not args.all_projects
    data = json.loads(Path(args.cases).read_text())
    if note := verify_lock(data):
        print(note)
    wanted = set(filter(None, args.ids.split(",")))
    graph = build_graph(PgRetriever(get_engine()))
    access = {"organization_id": ORG_ID, "user_id": "eval", "role": "engineering_manager",
              "project_ids": [PILOT["requester"], PILOT["source"]] if pilot else ALL_PROJECTS, "can_read_policies": True}
    print(f"scope: {'pilot ' + PILOT['requester'] + ' <- ' + PILOT['source'] if pilot else 'all projects'}")

    rows = []
    for req in scope(data["requirements"], pilot):
        if wanted and req["id"] not in wanted:
            continue
        t = time.perf_counter()
        try:
            out = graph.invoke({"query": f"Have we built this before, and can we reuse it? {req['text']}",
                                "access": access, "requested_project": req["project"], "trace": []})
        except Exception as exc:
            out = {"errors": [f"{type(exc).__name__}: {exc}"]}
        r = grade(req, out.get("recommendation"))
        r["seconds"] = round(time.perf_counter() - t, 1)
        r["intent"] = out.get("intent")
        r["errors"] = out.get("errors", [])
        rows.append(r)
        picks = ", ".join(f"{p['project']}={p['band']}({p['expected']})" for p in r["picks"]) or "no candidates"
        print(f"{r['id']}  found {r['found']}/{r['positives']}  verdict={r['verdict']:<7}  {picks}  {r['seconds']:.0f}s"
              + (f"  missed: {', '.join(r['missed'])}" if r["missed"] else "") + ("  ERR" if r["errors"] else ""))

    s = summarize(rows)
    fmt = lambda v: "n/a" if v is None else f"{v:.0%}"
    print(f"\nfinding recall@8 = {fmt(s['finding_recall_at_8'])} (target {TARGET_FINDING:.0%})"
          f"   judging precision = {fmt(s['judging_precision'])} on {s['confident_picks']} confident picks (target {TARGET_JUDGING:.0%})"
          f"\nlook-alike false yes = {fmt(s['lookalike_false_yes'])} of {s['lookalikes']}"
          f"   confident when it should be = {fmt(s['confident_coverage'])}"
          f"   nothing-cases ending in 'No strong match' = {fmt(s['nothing_said_no_strong_match'])}")
    out = ROOT / "evaluations" / "reports" / f"reuse_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps({"cases": args.cases, "version": data.get("version"),
                               "scope": "pilot" if pilot else "all_projects", "summary": s, "rows": rows}, indent=2))
    print(f"report: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
