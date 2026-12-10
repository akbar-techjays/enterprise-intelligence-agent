"""Run log and answer feedback (Week 2 harness).

Every question is stored as an agent_runs row: who asked, the intent, the outcome, the models used, tokens,
latency, model-call count and the guardrails that fired. The audit_log gets one `query` row and one `retrieve`
row per run, with ids only (chunk ids, never document content).

Feedback: the asker rates an answer up or down, with optional tags and a reason. A rating is written to
answer_feedback and to the chat's memory record for that turn, so the next question in the chat is read with
"the user said this answer was wrong because ...". Down-votes are exported as draft eval cases by
evaluations/feedback_cases.py.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import Connection, Engine, text

from agent.state import AccessScope

log = logging.getLogger(__name__)

MIGRATIONS = Path(__file__).resolve().parents[3] / "database" / "migrations"
FEEDBACK_TAGS = ("wrong", "missing_source", "not_relevant", "outdated", "too_slow")


class FeedbackError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def ensure_schema(engine: Engine) -> None:
    """Apply the idempotent migrations, so an existing dev database gets the Week 2 columns and tables."""
    for path in sorted(MIGRATIONS.glob("*.sql")):
        try:
            with engine.begin() as conn:
                conn.exec_driver_sql(path.read_text())
        except Exception as exc:  # noqa: BLE001 - the API must still start without a database
            log.warning("migration %s not applied: %s", path.name, exc)


def usage(out: dict) -> dict:
    """Totals over the run's trace: model calls, tokens, models, retries and fallbacks."""
    calls = [c for step in out.get("trace", []) for c in step.get("calls", [])]
    notes = [c.get("note", "") for c in calls]
    return {
        "llm_calls": len(calls),
        "input_tokens": sum(c.get("input_tokens", 0) for c in calls),
        "output_tokens": sum(c.get("output_tokens", 0) for c in calls),
        "models": list(dict.fromkeys(c["model"] for c in calls if c.get("model"))),
        "retries": sum(n.startswith("retry") for n in notes),
        "fallbacks": sum(n.startswith("fallback") for n in notes),
        "failed_calls": sum(bool(c.get("error")) for c in calls),
    }


def status_of(out: dict, paused: bool) -> str:
    if paused:
        return "awaiting_review"
    if out.get("clarification_required"):
        return "needs_clarification"
    if not out.get("final_response"):
        return "failed"
    return "completed"


def _chunk_ids(out: dict) -> list[str]:
    hits = [*out.get("retrieved_policies", []), *out.get("retrieved_documents", []), *out.get("retrieved_code", [])]
    return list(dict.fromkeys(str(h["citation"]["chunk_id"]) for h in hits if h.get("citation", {}).get("chunk_id")))


def audit(conn: Connection, access: AccessScope, action: str, run_id: str, detail: dict) -> None:
    conn.execute(
        text("INSERT INTO audit_log (organization_id, user_id, action, resource, detail) "
             "VALUES (:o, :u, :a, :r, CAST(:d AS jsonb))"),
        {"o": access["organization_id"], "u": access["user_id"], "a": action, "r": f"agent_run:{run_id}",
         "d": json.dumps(detail)},
    )


def record(conn: Connection, access: AccessScope, thread_id: str, query: str, out: dict, result: dict,
           latency_ms: int, paused: bool = False) -> str:
    """Store one run. A run paused for review starts with review_status 'not_requested' (see reviews.py)."""
    from agent.guardrails import mask_secrets

    query = mask_secrets(query)[0]  # the run log never stores a secret the user pasted (guard_input masked it too)
    use = usage(out)
    status = status_of(out, paused)
    tid = conn.execute(
        text("INSERT INTO agent_threads (user_id, thread_id, title) VALUES (:u, :t, :title) RETURNING id"),
        {"u": access["user_id"], "t": thread_id, "title": query[:200]},
    ).scalar()
    run_id = str(conn.execute(
        text("""INSERT INTO agent_runs (thread_id, user_id, query, intent, status, model, input_tokens, output_tokens,
                                        latency_ms, llm_calls, guardrails, result, requested_project, review_project,
                                        review_status, conversation_id)
                VALUES (:t, :u, :q, :i, :st, :m, :it, :ot, :ms, :n, CAST(:g AS jsonb), CAST(:r AS jsonb), :rp, :vp,
                        :rs, :c) RETURNING id"""),
        {"t": tid, "u": access["user_id"], "q": query, "i": out.get("intent"), "st": status,
         "m": ", ".join(use["models"]) or None, "it": use["input_tokens"], "ot": use["output_tokens"],
         "ms": latency_ms, "n": use["llm_calls"], "g": json.dumps(out.get("guardrails", [])),
         "r": json.dumps(result, default=str), "rp": out.get("requested_project"),
         "vp": out.get("requested_project") if paused else None, "rs": "not_requested" if paused else None,
         "c": out.get("conversation_id")},
    ).scalar())
    audit(conn, access, "query", run_id, {"intent": out.get("intent"), "status": status,
                                          "guardrails": [g["check"] for g in out.get("guardrails", [])]})
    chunks = _chunk_ids(out)
    if chunks:
        audit(conn, access, "retrieve", run_id, {"chunk_ids": chunks,
                                                 "cited": [str(c["chunk_id"]) for c in out.get("citations", [])
                                                           if c.get("chunk_id")]})
    return run_id


def list_runs(conn: Connection, access: AccessScope, limit: int = 50) -> dict:
    """The user's own recent runs with cost, outcome, guardrails and their rating, plus totals."""
    rows = conn.execute(
        text("""SELECT r.id, r.query, r.intent, r.status, r.model, r.input_tokens, r.output_tokens, r.latency_ms,
                       r.llm_calls, r.guardrails, r.created_at, f.rating, f.tags, f.reason,
                       (SELECT count(*) FROM jsonb_array_elements(COALESCE(r.result->'trace', '[]')) s,
                               jsonb_array_elements(COALESCE(s->'calls', '[]')) c
                         WHERE c->>'note' LIKE 'retry%' OR c->>'note' LIKE 'fallback%') AS recovered
                FROM agent_runs r LEFT JOIN answer_feedback f ON f.run_id = r.id AND f.user_id = r.user_id
                WHERE r.user_id = :u ORDER BY r.created_at DESC LIMIT :n"""),
        {"u": access["user_id"], "n": limit},
    ).mappings().all()
    items = [{
        "run_id": str(r["id"]), "query": r["query"], "intent": r["intent"], "status": r["status"],
        "model": r["model"], "input_tokens": r["input_tokens"] or 0, "output_tokens": r["output_tokens"] or 0,
        "latency_ms": r["latency_ms"] or 0, "llm_calls": r["llm_calls"] or 0, "recovered_calls": r["recovered"] or 0,
        "logged": r["llm_calls"] is not None,  # False: a review run stored before the Week 2 run log
        "guardrails": r["guardrails"] or [], "created_at": r["created_at"].isoformat(),
        "feedback": {"rating": r["rating"], "tags": list(r["tags"] or []), "reason": r["reason"]} if r["rating"] else None,
    } for r in rows]
    logged = [i for i in items if i["logged"]]
    rated = [i for i in items if i["feedback"]]
    totals = {
        "runs": len(items),
        "avg_latency_ms": round(sum(i["latency_ms"] for i in logged) / (len(logged) or 1)),
        "input_tokens": sum(i["input_tokens"] for i in items),
        "output_tokens": sum(i["output_tokens"] for i in items),
        "guardrail_events": sum(len(i["guardrails"]) for i in items),
        "recovered_calls": sum(i["recovered_calls"] for i in items),
        "rated": len(rated),
        "thumbs_up": sum(i["feedback"]["rating"] == "up" for i in rated),
        "thumbs_down": sum(i["feedback"]["rating"] == "down" for i in rated),
    }
    return {"items": items, "totals": totals}


def save_feedback(conn: Connection, access: AccessScope, run_id: str, rating: str, tags: list[str],
                  reason: str | None) -> dict:
    """Only the person who asked can rate the answer. Rating again replaces the earlier rating."""
    if rating not in ("up", "down"):
        raise FeedbackError(422, "Rating must be up or down")
    bad = [t for t in tags if t not in FEEDBACK_TAGS]
    if bad:
        raise FeedbackError(422, f"Unknown tags: {', '.join(bad)}")
    row = conn.execute(
        text("""SELECT r.id, r.user_id, r.conversation_id, t.thread_id FROM agent_runs r
                JOIN agent_threads t ON t.id = r.thread_id WHERE r.id = CAST(:id AS uuid)"""),
        {"id": run_id},
    ).mappings().first()
    if row is None or str(row["user_id"]) != access["user_id"]:
        raise FeedbackError(404, "Run not found")
    reason = (reason or "").strip()[:2000] or None
    conn.execute(
        text("""INSERT INTO answer_feedback (run_id, user_id, rating, tags, reason) VALUES (CAST(:r AS uuid), :u, :g, :t, :why)
                ON CONFLICT (run_id, user_id) DO UPDATE SET rating = EXCLUDED.rating, tags = EXCLUDED.tags,
                    reason = EXCLUDED.reason, updated_at = NOW()"""),
        {"r": run_id, "u": access["user_id"], "g": rating, "t": tags, "why": reason},
    )
    audit(conn, access, "feedback", run_id, {"rating": rating, "tags": tags})
    return {"run_id": run_id, "rating": rating, "tags": tags, "reason": reason,
            "conversation_id": row["conversation_id"], "thread_id": row["thread_id"]}
