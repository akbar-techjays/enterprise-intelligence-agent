"""Confidence bands for reuse recommendations (week-1 decision 5).

A wrong "reuse this" costs more than a missed match, so the agent only says it when code backs it.
Every candidate lands in one of three bands, decided by code after the LLM's proposal:

  high     "Reuse this" / "Reuse with gaps": the (guarded) recommendation is reuse_as_is or extend,
           implementation was found, the match score is at least HIGH_CUTOFF, and at least one
           reusable piece has a verified location and reuse type.
  related  "Might be related, check it": some code overlaps, but one of the high conditions fails.
  none     "No strong match": build_new, a match score under LOW_CUTOFF, or no requested capability
           has code behind it.

The cutoffs are tuned on the dev set (evaluations/test_cases/reuse_dev.json), never on the locked
answer key, and reuse_eval.py reports judging precision on the high band against the >= 90% target.
"""

from __future__ import annotations

HIGH_CUTOFF = 0.6
LOW_CUTOFF = 0.25
CODE_STATUSES = {"implementation_found", "tests_found", "production_verified"}
REUSE = {"reuse_as_is", "extend"}

BAND_ORDER = {"high": 0, "related": 1, "none": 2}
RELATED_LABEL = "Might be related, check it"
NONE_LABEL = "No strong match"


def band_for(candidate: dict) -> dict:
    """{"band", "label", "reasons"} for one candidate. Reasons say why it is not in a higher band."""
    reco = candidate.get("recommendation")
    score = candidate.get("score", 0.0)
    caps = candidate.get("capability_evidence", {})
    coded = [c for c, e in caps.items() if e.get("status") in CODE_STATUSES]

    if reco == "build_new":
        return {"band": "none", "label": NONE_LABEL, "reasons": ["The comparison recommends building new."]}
    if not coded:
        return {"band": "none", "label": NONE_LABEL, "reasons": ["No requested capability has code behind it."]}
    if score < LOW_CUTOFF:
        return {"band": "none", "label": NONE_LABEL,
                "reasons": [f"Match score {score:.2f} is below the {LOW_CUTOFF:.2f} cutoff."]}

    reasons = []
    if reco not in REUSE:
        reasons.append("The comparison does not recommend reusing the code.")
    if candidate.get("evidence_status") not in CODE_STATUSES:
        reasons.append("No implementation was found.")
    if score < HIGH_CUTOFF:
        reasons.append(f"Match score {score:.2f} is below the {HIGH_CUTOFF:.2f} needed for a confident pick.")
    if not any(f.get("location") and f.get("reuse_type") for f in candidate.get("features", [])):
        reasons.append("No reusable piece has a verified location and reuse type.")
    if reasons:
        return {"band": "related", "label": RELATED_LABEL, "reasons": reasons}
    label = "Reuse this" if reco == "reuse_as_is" else "Reuse with gaps"
    return {"band": "high", "label": label, "reasons": []}


def verdict(candidates: list[dict]) -> dict:
    """The answer's headline: the best band any candidate reached, and which project reached it."""
    if not candidates:
        return {"band": "none", "label": NONE_LABEL, "project": None}
    best = min(candidates, key=lambda c: (BAND_ORDER[c["confidence"]["band"]], -c.get("score", 0)))
    return {"band": best["confidence"]["band"], "label": best["confidence"]["label"],
            "project": best["project"] if best["confidence"]["band"] != "none" else None}
