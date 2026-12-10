"""Feature matching, comparison, evidence verification and recommendation.

Division of labour:
  code   - which candidates exist, evidence status per capability, ranking, final guards
  LLM    - reading the sources to explain similarities, gaps, risks, and proposing a recommendation
The LLM proposal is checked after the call: unknown source ids are dropped, points without
support are discarded, and a reuse recommendation is downgraded when the evidence is docs only.
Without an LLM, the deterministic path produces the same output shape.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel

from agent.capabilities import normalize_capabilities, tag_words
from agent.confidence import BAND_ORDER, band_for, verdict
from agent.llm import get_llm, llm_available
from agent.projects import display_name
from agent.prompts import COMPARE_SYSTEM, REVIEW_NOTE
from agent.sources import SourcePack, clean_ids, hit_key, valid_ids
from agent.state import FEATURE_INTENTS, EnterpriseAgentState, Intent

REVIEW_DECISIONS = ("approved", "rejected", "needs_more_analysis")
DESIGN_DOC_TYPES = {"prd", "architecture", "adr", "project_document", "readme", "release_notes", "api_spec"}

log = logging.getLogger(__name__)

STATUS_ORDER = ["not_found", "candidate", "documented_only", "implementation_found", "tests_found", "production_verified"]
STATUS_WEIGHT = {"production_verified": 1.0, "tests_found": 1.0, "implementation_found": 0.9,
                 "documented_only": 0.3, "candidate": 0.1, "not_found": 0.0}
MAX_CANDIDATES_FOR_LLM = 3
REUSE = {"reuse_as_is", "extend"}


def status_from_types(types: set[str | None]) -> str:
    if "production" in types:
        return "production_verified"
    if "test" in types:
        return "tests_found"
    if types & {"implementation", "code"}:
        return "implementation_found"
    if types & {"documentation", "decision", "dependency", "readme", "project_document", "policy"}:
        return "documented_only"
    return "candidate"


def _etype(source: dict) -> str | None:
    c = source.get("citation", {})
    return c.get("evidence_type") or c.get("source_type")


# --------------------------------------------------------------------------- match

def match_features(state: EnterpriseAgentState) -> dict:
    """Group catalog features + retrieved hits by project; evidence status per wanted capability."""
    requesting = state.get("requested_project")
    entities = state.get("entities", {})
    asked = entities.get("capabilities", [])
    known = set(normalize_capabilities(asked))
    # Per-repo tags (slack, pagerduty): a word in the request counts only if the retrieved catalog has it.
    catalog_tags = {cap for f in state.get("related_features", []) if f.get("project") != requesting
                    for cap in f.get("capabilities", [])}
    known |= tag_words([*asked, *entities.get("technologies", [])]) & catalog_tags
    # The request names capabilities, but none is in the catalog vocabulary (e.g. "pdf generation"):
    # nothing can be shown to overlap, so every candidate scores 0 instead of matching on whatever it has.
    outside_vocabulary = bool(asked) and not known
    wanted = known - {"notification"}  # umbrella term; the channels carry the meaning
    by_project: dict[str, dict] = defaultdict(lambda: {"features": set(), "rows": [], "sources": [], "records": {}})

    for f in state.get("related_features", []):
        if f.get("project") == requesting:
            continue
        c = by_project[f["project"]]
        c["features"].add(f.get("name"))
        if f.get("record"):
            c["records"][f["name"]] = f["record"]
        c["rows"].append(f)
        c["sources"].append(f)

    for hit in state.get("retrieved_code", []) + state.get("retrieved_documents", []):
        proj = hit.get("citation", {}).get("project")
        if proj and proj != requesting and proj in by_project:
            by_project[proj]["sources"].append(hit)

    candidates = []
    for project, c in by_project.items():
        have = set().union(*(set(r.get("capabilities", [])) for r in c["rows"]))
        caps = set() if outside_vocabulary else wanted or (have - {"notification"})
        cap_evidence = {}
        for cap in sorted(caps):
            rows = [r for r in c["rows"] if cap in r.get("capabilities", [])]
            status = status_from_types({_etype(r) for r in rows}) if rows else "not_found"
            cap_evidence[cap] = {
                "status": status,
                "paths": sorted({r["citation"]["path"] for r in rows if _etype(r) in {"implementation", "test"}})
                or sorted({r["citation"]["path"] for r in rows})[:3],
            }
        score = sum(STATUS_WEIGHT[e["status"]] for e in cap_evidence.values()) / max(len(caps), 1)
        candidates.append(
            {
                "project": project,
                "feature": ", ".join(sorted(n for n in c["features"] if n)) or None,
                "matched_capabilities": sorted(k for k, e in cap_evidence.items() if e["status"] != "not_found"),
                "missing_capabilities": sorted(k for k, e in cap_evidence.items() if e["status"] == "not_found"),
                "capability_evidence": cap_evidence,
                "score": round(score, 3),
                "sources": c["sources"],
                # Feature records that overlap the request, most capability overlap first.
                "features": sorted(
                    c["records"].values(),
                    key=lambda r: (-len(set(r["capabilities"]) & caps), r["location"] is None,
                                   -(r.get("similarity") or 0), r["name"]),
                ),
            }
        )
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return {"candidates": candidates, "trace": [{"node": "match_features", "candidates": len(candidates)}]}


# --------------------------------------------------------------------------- compare (LLM)

class Point(BaseModel):
    point: str
    source_ids: list[str]


class CandidateAssessment(BaseModel):
    project: str
    similarities: list[Point]
    gaps: list[Point]
    risks: list[Point]
    compatibility_questions: list[str]
    recommendation: Literal["reuse_as_is", "extend", "reuse_pattern", "build_new", "investigate"]
    rationale: str
    next_steps: list[str]


class CandidateComparison(BaseModel):
    """One candidate per call: the comparisons run in parallel, one model call each."""

    requirement_summary: str
    assessment: CandidateAssessment


FALLBACK_RATIONALE = {
    "no_llm": "Rule-based match on the feature catalog (no AI model configured).",
    "skipped": "The AI comparison did not cover this project, so this is a rule-based match.",
    "failed": "The AI comparison did not finish (the model gateway returned nothing usable), so this is a "
              "rule-based match. Ask again for a full comparison.",
}


def _deterministic_comparison(candidates: list[dict], why: str = "no_llm") -> list[dict]:
    return [
        {
            "project": c["project"],
            "feature": c["feature"],
            "similarities": [{"point": f"{cap}: {e['status']}", "source_ids": []}
                             for cap, e in c["capability_evidence"].items() if e["status"] != "not_found"],
            "gaps": [{"point": f"{cap}: no evidence found", "source_ids": []} for cap in c["missing_capabilities"]],
            "risks": [],
            "compatibility_questions": ["Stack, auth and data-model compatibility not yet verified"],
            "recommendation": "investigate",
            "rationale": FALLBACK_RATIONALE[why],
            "fallback": True,
            "next_steps": ["Engineering review of the cited modules before any reuse decision"],
        }
        for c in candidates
    ]


def _requirement_hits(state: EnterpriseAgentState) -> list[dict]:
    requesting = state.get("requested_project")
    wanted = {requesting} if requesting else set(state.get("entities", {}).get("projects", []))
    hits = [h for h in state.get("retrieved_documents", []) if h.get("citation", {}).get("project") in wanted]
    # Requirement documents first: they define what is needed.
    return sorted(hits, key=lambda h: h["citation"].get("doc_type") != "requirement")


def make_compare_implementations(retriever=None):
    """Closure over the retriever so the comparison can read each candidate's own evidence files."""

    def node(state: EnterpriseAgentState) -> dict:
        return compare_implementations(state, retriever)

    node.__name__ = "compare_implementations"
    return node


def _evidence_reads(candidate: dict, state: EnterpriseAgentState, retriever) -> list[dict]:
    """Code/test chunks for the capability evidence files, so the model reads the implementation
    instead of judging it from search snippets or a README."""
    if retriever is None:
        return []
    paths = list(dict.fromkeys(p for e in candidate["capability_evidence"].values() for p in e["paths"]))[:5]
    return retriever.read_files(paths, state["access"], max_chunks_per_file=2)


def compare_implementations(state: EnterpriseAgentState, retriever=None) -> dict:
    """Plan the comparison: one job per top candidate, run in parallel by `compare_candidate` (LangGraph Send).

    Code builds every prompt here, numbering all sources in one pack so ids stay unique across the parallel
    calls (S1... for the requirement, then each candidate's own). Without a model the rule-based comparison
    is returned directly and no job is planned."""
    candidates = state.get("candidates", [])
    if candidates and not llm_available() and retriever is not None:
        # No model to read code: give each candidate its own best-matching project documents as evidence.
        for c in candidates:
            seen = {hit_key(h) for h in c["sources"]}
            c["sources"] += [h for h in retriever.search_project_docs(state["query"], state["access"], [c["project"]], k=3)
                             if hit_key(h) not in seen]
    if not candidates or not llm_available():
        return {"comparison_results": _deterministic_comparison(candidates), "candidates": candidates,
                "comparison_jobs": [],
                "trace": [{"node": "compare_implementations", "source": "rules", "results": len(candidates)}]}

    pack = SourcePack()
    req_ids = pack.add_all(_requirement_hits(state), limit=5)
    note = (state.get("human_feedback") or "").strip()
    head = (f"<requirement>\n{state['query']}\n</requirement>\n"
            + (REVIEW_NOTE.format(note=note.replace("</reviewer_note>", "")) if note else "")
            + f"Requirement source ids: {', '.join(req_ids) or 'none (use the requirement text only)'}\n\n")
    round_ = state.get("compare_round", 0) + 1
    jobs = []
    for c in candidates[:MAX_CANDIDATES_FOR_LLM]:
        reads = _evidence_reads(c, state, retriever)
        ids = pack.add_all(reads, limit=5) + pack.add_all([s for s in c["sources"] if s.get("content")], limit=5)
        ids = list(dict.fromkeys(ids))
        facts = {cap: e["status"] for cap, e in c["capability_evidence"].items()}
        records = [{k: r.get(k) for k in ("name", "unit", "reuse_type", "usage", "dependencies")} | {
                    "location": f'{r["location"]["path"]}:{r["location"]["lines"]}' if r["location"] else None}
                   for r in c.get("features", [])]
        block = (f'<candidate project="{c["project"]}" name="{display_name(c["project"])}" features="{c["feature"]}" '
                 f'source_ids="{",".join(ids)}">\n'
                 f"capability_evidence: {json.dumps(facts)}\n"
                 f"feature_records: {json.dumps(records)}\n</candidate>")
        allowed = list(dict.fromkeys(req_ids + ids))
        jobs.append({"round": round_, "project": c["project"], "allowed_ids": allowed,
                     "prompt": head + block + f"\n\n<sources>\n{pack.render(allowed)}\n</sources>"})
    return {
        "comparison_jobs": jobs, "compare_round": round_,
        "source_index": {sid: pack.citation(sid) for sid in [f"S{i}" for i in range(1, len(pack) + 1)]},
        "guardrails": [{"check": "source_injection", "action": "removed_lines", "sources": sorted(pack.guarded),
                        "lines": sum(pack.guarded.values())}] if pack.guarded else [],
        "trace": [{"node": "compare_implementations", "source": "plan", "parallel_jobs": len(jobs),
                   "sources": len(pack), "round": round_,
                   **({"guarded_lines": sum(pack.guarded.values())} if pack.guarded else {})}],
    }


def compare_candidate(job: dict) -> dict:
    """One model call for one candidate. Runs in parallel with the other candidates' calls (LangGraph Send);
    results meet in `merge_comparisons` through the `candidate_assessments` reducer."""
    base = {"round": job["round"], "project": job["project"], "allowed_ids": job["allowed_ids"]}
    error = None
    # The gateway occasionally returns a schema-valid stub or fails; retry once, then report the failure.
    for _attempt in range(2):
        try:
            result = get_llm().structured(system=COMPARE_SYSTEM, user=job["prompt"], schema=CandidateComparison)
            if result.assessment.similarities or result.assessment.gaps or result.assessment.rationale.strip():
                return {"candidate_assessments": [{**base, "ok": True, "summary": result.requirement_summary,
                                                   "assessment": result.assessment.model_dump()}],
                        "trace": [{"node": "compare_candidate", "project": job["project"], "source": "llm"}]}
            error = "LLMRefusal: empty assessment"
        except Exception as exc:  # noqa: BLE001 - one candidate's failure must not lose the others
            error = f"{type(exc).__name__}: {exc}"[:300]
        log.warning("compare_candidate %s attempt %d failed: %s", job["project"], _attempt + 1, error)
    return {"candidate_assessments": [{**base, "ok": False, "error": error}],
            "errors": [f"compare_candidate {job['project']}: {error}"],
            "trace": [{"node": "compare_candidate", "project": job["project"], "source": "failed"}]}


def merge_comparisons(state: EnterpriseAgentState) -> dict:
    """Join the parallel comparisons, in candidate order. Code checks each one: unknown source ids are
    dropped, points with no valid id are discarded, and a candidate whose call failed gets the rule-based
    comparison, labelled as such."""
    candidates = state.get("candidates", [])
    round_ = state.get("compare_round")
    got = {e["project"]: e for e in state.get("candidate_assessments", []) if e.get("round") == round_}
    results, dropped, summary, failed = [], 0, None, []
    for c in candidates[:MAX_CANDIDATES_FOR_LLM]:
        e = got.get(c["project"])
        if not e or not e.get("ok"):
            failed.append(c)
            continue
        allowed = set(e["allowed_ids"])
        a = e["assessment"]
        summary = summary or e.get("summary")

        def keep(points: list[dict], require_ids: bool = True, allowed: set = allowed) -> list[dict]:
            nonlocal dropped
            out = []
            for p in points:
                ids = valid_ids(p.get("source_ids", []), allowed)
                if ids or not require_ids:
                    out.append({"point": clean_ids(p["point"], allowed), "source_ids": ids})
                else:
                    dropped += 1
            return out

        results.append({
            "project": c["project"],  # the job's id, whatever name the model wrote back
            "feature": c["feature"],
            "similarities": keep(a["similarities"]),
            "gaps": keep(a["gaps"], require_ids=False),  # "no evidence of X" may have nothing to cite
            "risks": keep(a["risks"]),
            "compatibility_questions": a["compatibility_questions"],
            "recommendation": a["recommendation"],
            "rationale": clean_ids(a["rationale"], allowed),
            "next_steps": a["next_steps"],
        })
    results += _deterministic_comparison(failed, "failed")
    results += _deterministic_comparison(candidates[MAX_CANDIDATES_FOR_LLM:], "skipped")
    out = {"comparison_results": results,
           "trace": [{"node": "merge_comparisons", "source": "llm" if results and not results[0].get("fallback") else "rules_fallback",
                      "parallel_calls": len(got), "failed": len(failed), "results": len(results),
                      "dropped_unsupported_points": dropped}]}
    if summary:
        out["requirement_summary"] = summary
    return out


# --------------------------------------------------------------------------- verify (rules only)

def verify_evidence(state: EnterpriseAgentState) -> dict:
    """Assign evidence-based status per candidate and decide sufficiency.

    Rules (enforced here, not by the LLM):
      - status comes only from evidence types actually retrieved
      - every evidence item must carry a path; uncited hits are dropped
      - superseded documents are flagged, not used as current
    """
    intent = Intent(state["intent"])
    evidence: list[dict] = []

    if intent in FEATURE_INTENTS:
        for cand in state.get("candidates", []):
            cited = [s for s in cand["sources"] if s.get("citation", {}).get("path")]
            cand["evidence_status"] = status_from_types({_etype(s) for s in cited}) if cited else "candidate"
            evidence.extend(s["citation"] for s in cited)
        sufficient = any(c["evidence_status"] != "candidate" for c in state.get("candidates", []))
    else:
        hits = state.get("retrieved_policies", []) + state.get("retrieved_documents", []) + state.get("retrieved_code", [])
        evidence = [h["citation"] for h in hits if h.get("citation", {}).get("path")]
        sufficient = bool(evidence)

    for e in evidence:
        if e.get("status") == "superseded":
            e["warning"] = "superseded — do not present as current"

    return {
        "evidence": evidence,
        "evidence_sufficient": sufficient,
        "trace": [{"node": "verify_evidence", "evidence": len(evidence), "sufficient": sufficient}],
    }


# --------------------------------------------------------------------------- recommend (rules over LLM output)

def generate_recommendation(state: EnterpriseAgentState) -> dict:
    comps = {c["project"]: c for c in state.get("comparison_results", [])}
    index = state.get("source_index", {})
    items, guards = [], []
    for cand in state.get("candidates", []):
        comp = comps.get(cand["project"], {})
        status = cand.get("evidence_status", "candidate")
        reco = comp.get("recommendation", "investigate")
        notes = []
        if reco in REUSE and STATUS_ORDER.index(status) < STATUS_ORDER.index("implementation_found"):
            notes.append(f"Downgraded from {reco}: only {status} evidence, no implementation found.")
            reco = "investigate"
        if reco == "reuse_as_is" and cand.get("missing_capabilities"):
            notes.append(f"Downgraded from reuse_as_is: no evidence for {', '.join(cand['missing_capabilities'])}.")
            reco = "extend"
        guards.extend(f"{cand['project']}: {n}" for n in notes)

        used = {sid for key in ("similarities", "gaps", "risks") for p in comp.get(key, []) for sid in p["source_ids"]}
        evidence = [index[s] for s in sorted(used, key=lambda s: int(s[1:])) if s in index]
        evidence += [s["citation"] for s in cand["sources"]
                     if s.get("citation", {}).get("path") and "capabilities" in s]  # catalog evidence files
        if comp.get("fallback"):  # no model wrote cited points: show the candidate's top documents instead
            docs = [s["citation"] for s in cand["sources"]
                    if "capabilities" not in s and s.get("citation", {}).get("path")
                    and s["citation"].get("doc_type") in DESIGN_DOC_TYPES]
            evidence += list({c["path"]: c for c in docs}.values())[:4]
        items.append(
            {
                "project": cand["project"],
                "feature": cand["feature"],
                "score": cand["score"],
                "evidence_status": status,
                "capability_evidence": cand.get("capability_evidence", {}),
                "features": cand.get("features", []),
                "recommendation": reco,
                "rationale": comp.get("rationale"),
                "guard_notes": notes,
                "similarities": comp.get("similarities", []),
                "gaps": comp.get("gaps", []),
                "risks": comp.get("risks", []),
                "compatibility_questions": comp.get("compatibility_questions", []),
                "evidence": list({(e["path"], e.get("lines")): e for e in evidence}.values()),
                "next_steps": comp.get("next_steps") or ["Engineering review of the cited modules before any reuse decision"],
            }
        )
        items[-1]["confidence"] = band_for(items[-1])
    # Confident picks first; a weak match never heads the list above a confident one.
    items.sort(key=lambda c: (BAND_ORDER[c["confidence"]["band"]], -c["score"]))
    rec = {"requirement": state["query"], "requirement_summary": state.get("requirement_summary"),
           "verdict": verdict(items), "candidates": items}
    if any(comps.get(i["project"], {}).get("fallback") for i in items):
        # Without a model, also cite the requirement documents the match was made against.
        rec["requirement_sources"] = [h["citation"] for h in _requirement_hits(state)[:2]]
    return {"recommendation": rec,
            "trace": [{"node": "generate_recommendation", "candidates": len(items), "guards_applied": len(guards),
                       "verdict": rec["verdict"]["band"]}]}


def human_review(state: EnterpriseAgentState) -> dict:
    """Assign the review to the requester's lead: the lead of the project that wants to reuse the code.

    The lead decides whether their team builds on the suggestion; the other team is not asked. When the
    requesting project is unknown (a question that names none), the lead of the project whose code would be
    reused decides instead. The requester sees the recommendation straight away, marked as a draft.
    "No strong match" suggests no reuse, so nothing needs approving."""
    verdict_ = (state.get("recommendation") or {}).get("verdict") or {}
    previous = state.get("review") or {}
    if not verdict_.get("project"):
        review = {"required": False, "reason": "No reuse was suggested, so there is nothing to approve."}
        return {"review_status": "not_required", "review": review,
                "trace": [{"node": "human_review", "status": "not_required"}]}
    requester = state.get("requested_project")
    approver_project = requester or verdict_["project"]
    review = {"required": True, "project": approver_project, "source_project": verdict_["project"],
              "verdict": verdict_.get("label"), "round": previous.get("round", 0) + 1}
    return {"review_status": "pending", "review": review,
            "trace": [{"node": "human_review", "status": "pending", "reviewer": f"lead of {approver_project}",
                       "round": review["round"]}]}


def await_review(state: EnterpriseAgentState) -> dict:
    """Pause the run until the requester's lead decides (LangGraph interrupt; the state is checkpointed).

    The API resumes it with {"decision", "reason", "reviewer"}; who may decide is checked there, before resuming.
    approved / rejected end the run; needs_more_analysis sends the reviewer's note back to the comparison."""
    from langgraph.types import interrupt

    review = state.get("review") or {}
    answer = interrupt({"project": review.get("project"), "verdict": review.get("verdict"), "round": review.get("round")})
    decision = answer.get("decision")
    if decision not in REVIEW_DECISIONS:
        raise ValueError(f"unknown review decision {decision!r}")
    reason = (answer.get("reason") or "").strip() or None
    entry = {"round": review.get("round"), "decision": decision, "reason": reason, "reviewer": answer.get("reviewer")}
    out = {"review_status": decision, "review": {**review, **entry}, "review_history": [entry],
           "trace": [{"node": "await_review", "decision": decision, "round": review.get("round")}]}
    if decision == "needs_more_analysis":
        out["human_feedback"] = reason
    return out
