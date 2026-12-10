from __future__ import annotations

import json
import logging
import time
import uuid
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from sqlalchemy import text

from agent.graph import build_graph, describe
from agent.memory import make_store
from agent.state import AccessScope
from agent.tools.pg_retriever import PgRetriever
from app.core.auth import DEV_USERS, current_access
from app.core.checkpoint import make_checkpointer
from app.core.db import get_engine, index_ready
from app.schemas.api import (AgentResponse, AssistantQuery, FeatureDiscoveryRequest, Feedback, ReviewDecision,
                             ReviewRequest)
from app.services import reviews, runs

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

FALLBACK_PROJECTS = [
    {"id": "project-a", "name": "Customer Notification Platform", "domain": "Customer Platform"},
    {"id": "project-b", "name": "E-commerce Platform", "domain": "E-commerce"},
    {"id": "project-c", "name": "HR Platform", "domain": "HR"},
]


@lru_cache
def get_graph():
    # Postgres retriever when the index is populated (`uv run python -m ingestion`), else the
    # empty retriever so the API still starts. The checkpointer lets a reuse run pause for review.
    runs.ensure_schema(get_engine())
    if index_ready():
        return build_graph(PgRetriever(get_engine()), checkpointer=make_checkpointer(), store=make_store())
    log.warning("No indexed knowledge found; run `uv run python -m ingestion`. Using NullRetriever.")
    return build_graph(store=make_store())


def _details(out: dict) -> dict:
    """Structured answer parts so the UI can render callouts instead of parsing text."""
    ents = out.get("entities", {})
    answer = out.get("answer") or {}
    if ents.get("denied_projects") and out.get("clarification_required"):
        kind = "refusal"
    elif out.get("clarification_required"):
        kind = "clarification" if out.get("intent") == "CLARIFICATION" else "no_evidence"
    elif out.get("recommendation"):
        kind = "recommendation"
    else:
        kind = "answer"
    return {
        "kind": kind,
        "text": answer.get("text") if kind == "answer" else out.get("final_response", ""),
        "conflicts": answer.get("conflicts", []) if kind == "answer" else [],
        "open_questions": answer.get("open_questions", []) if kind == "answer" else [],
        "searched": answer.get("searched", []),
        "denied_projects": ents.get("denied_projects", []),
        "understood_as": out.get("query") if out.get("asked") else None,  # a follow-up, read with the earlier turns
        "unresolved_projects": ents.get("unresolved_projects", []),
    }


def _response(out: dict, latency_ms: int, review: dict | None = None) -> AgentResponse:
    return AgentResponse(
        review=review,
        intent=out.get("intent", "UNKNOWN"),
        answer=out.get("final_response", ""),
        clarification_required=out.get("clarification_required", False),
        review_status=out.get("review_status", "not_required"),
        citations=out.get("citations", []),
        recommendation=out.get("recommendation"),
        requested_project=out.get("requested_project"),
        errors=out.get("errors", []),
        latency_ms=latency_ms,
        details=_details(out),
        trace=out.get("trace", []),
        guardrails=out.get("guardrails", []),
    )


def _state(query: str, access: AccessScope, project: str | None, conversation: str | None = None) -> dict:
    return {"query": query, "access": access, "requested_project": project, "conversation_id": conversation,
            "trace": []}


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _paused(thread_id: str) -> bool:
    graph = get_graph()
    return graph.checkpointer is not None and bool(graph.get_state(_config(thread_id)).next)


def _finish(query: str, access: AccessScope, thread_id: str, out: dict, latency_ms: int) -> AgentResponse:
    """Build the response and log the run (cost, outcome, guardrails). A run paused for review is recorded so
    the requester's lead can decide. Logging never fails the answer: without a database the run is not logged."""
    res = _response(out, latency_ms)
    paused = out.get("review_status") == "pending" and _paused(thread_id)
    result = res.model_dump(exclude={"review", "run_id"})
    try:
        with get_engine().begin() as conn:
            if paused:
                res.run_id = reviews.record_run(conn, access, thread_id, query, out, result, latency_ms)
                res.review = reviews.get_run(conn, access, res.run_id)["review"]
            else:
                res.run_id = runs.record(conn, access, thread_id, query, out, result, latency_ms)
    except Exception:  # noqa: BLE001
        if paused:
            raise
        log.warning("run not logged", exc_info=True)
    return res


def _run(query: str, access: AccessScope, project: str | None, conversation: str | None = None) -> AgentResponse:
    start = time.perf_counter()
    thread_id = uuid.uuid4().hex
    out = get_graph().invoke(_state(query, access, project, conversation), _config(thread_id))
    return _finish(query, access, thread_id, out, int((time.perf_counter() - start) * 1000))


def _sse(event: str, data: dict | str) -> str:
    payload = data if isinstance(data, str) else json.dumps(data, default=str)
    return f"event: {event}\ndata: {payload}\n\n"


def _stream(query: str, access: AccessScope, project: str | None, conversation: str | None = None):
    """Server-sent events: one `step` per graph node as it finishes, then `result` (or `error`)."""
    start = time.perf_counter()
    final: dict = {}
    thread_id = uuid.uuid4().hex
    try:
        for mode, chunk in get_graph().stream(_state(query, access, project, conversation), _config(thread_id),
                                              stream_mode=["updates", "values"]):
            if mode == "updates":
                for node, update in chunk.items():
                    if node == "__interrupt__":  # paused for review; reported in the result
                        continue
                    info = (update or {}).get("trace", [{}])
                    yield _sse("step", {"node": node, "info": info[-1] if info else {},
                                        "elapsed_ms": int((time.perf_counter() - start) * 1000)})
            else:
                final = chunk
        yield _sse("result", _finish(query, access, thread_id, final,
                                     int((time.perf_counter() - start) * 1000)).model_dump())
    except Exception as exc:  # surface the failure to the UI instead of a dropped connection
        log.exception("stream failed")
        yield _sse("error", {"message": f"{type(exc).__name__}: {exc}"[:500]})


SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


@router.get("/users")
def list_dev_users():
    """Dev-only user switcher. Real auth replaces this (Week 2)."""
    try:
        with get_engine().connect() as conn:
            rows = conn.execute(text(
                """SELECT u.email, u.display_name, u.role,
                          COALESCE(array_agg(p.slug ORDER BY p.slug) FILTER (WHERE p.slug IS NOT NULL), '{}') AS projects
                   FROM users u LEFT JOIN project_members m ON m.user_id = u.id
                   LEFT JOIN projects p ON p.id = m.project_id
                   GROUP BY u.id ORDER BY u.email""")).mappings().all()
        return [{"email": r["email"], "name": r["display_name"], "role": r["role"], "projects": list(r["projects"])}
                for r in rows]
    except Exception:
        return [{"email": e, "name": None, "role": s["role"], "projects": s["project_ids"]} for e, s in DEV_USERS.items()]


@router.get("/me")
def me(access: AccessScope = Depends(current_access)):
    return {"user_id": access["user_id"], "role": access["role"], "projects": access["project_ids"],
            "can_read_policies": access["can_read_policies"]}


@router.get("/projects")
def list_projects(access: AccessScope = Depends(current_access)):
    try:
        with get_engine().connect() as conn:
            rows = conn.execute(
                text("SELECT slug, name, domain, description FROM projects "
                     "WHERE organization_id = :o AND slug = ANY(:s) ORDER BY slug"),
                {"o": access["organization_id"], "s": access["project_ids"]},
            ).mappings().all()
        return [{"id": r["slug"], "name": r["name"], "domain": r["domain"], "description": r["description"]}
                for r in rows]
    except Exception:
        return [p for p in FALLBACK_PROJECTS if p["id"] in access["project_ids"]]


@router.get("/chunks/{chunk_id}")
def get_chunk(chunk_id: str, access: AccessScope = Depends(current_access)):
    """Source viewer for a citation. Same access rule as retrieval: 404 when not readable,
    so the response does not reveal whether the chunk exists."""
    sql = text(
        """SELECT c.content, c.section, c.start_line, c.end_line, d.path, d.title, d.doc_type, d.version,
                  d.effective_date, d.status, d.commit_sha, d.metadata->>'repo_url' AS repo_url,
                  d.metadata->>'path_in_repo' AS path_in_repo, d.metadata->>'branch' AS branch, p.slug AS project
           FROM document_chunks c JOIN documents d ON d.id = c.document_id
           LEFT JOIN projects p ON p.id = d.project_id
           WHERE c.id = CAST(:id AS uuid) AND c.organization_id = :o AND d.status <> 'deleted'
             AND ((d.project_id IS NULL AND d.doc_type = 'policy' AND :pol) OR p.slug = ANY(:s))"""
    )
    try:
        with get_engine().connect() as conn:
            row = conn.execute(sql, {"id": chunk_id, "o": access["organization_id"],
                                     "pol": access["can_read_policies"], "s": access["project_ids"]}).mappings().first()
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Source not found") from exc
    if row is None:
        raise HTTPException(status_code=404, detail="Source not found")
    r = dict(row)
    # Strip the "Title (path)" header the indexer adds for retrieval.
    lines = r["content"].split("\n", 1)
    r["content"] = lines[1] if len(lines) > 1 and lines[0].endswith(f"({r['path']})") else r["content"]
    r["effective_date"] = r["effective_date"].isoformat() if r["effective_date"] else None
    if r["repo_url"] and r["commit_sha"] and r["path_in_repo"]:
        anchor = f"#L{r['start_line']}-L{r['end_line']}" if r["start_line"] else ""
        r["web_url"] = f"{r['repo_url']}/blob/{r['commit_sha']}/{r['path_in_repo']}{anchor}"
    return r


@router.post("/assistant/query", response_model=AgentResponse)
def assistant_query(body: AssistantQuery, access: AccessScope = Depends(current_access)):
    return _run(body.query, access, body.project_id, body.conversation_id)


@router.post("/assistant/stream")
def assistant_stream(body: AssistantQuery, access: AccessScope = Depends(current_access)):
    return StreamingResponse(_stream(body.query, access, body.project_id, body.conversation_id),
                             media_type="text/event-stream",
                             headers=SSE_HEADERS)


@router.post("/features/discover/stream")
def discover_stream(body: FeatureDiscoveryRequest, access: AccessScope = Depends(current_access)):
    if body.project_id not in access["project_ids"]:
        raise HTTPException(status_code=403, detail=f"No access to {body.project_id}")
    return StreamingResponse(_stream(_discover_query(body.requirement), access, body.project_id),
                             media_type="text/event-stream", headers=SSE_HEADERS)


def _discover_query(requirement: str) -> str:
    return f"Have we built this before, and can we reuse it? {requirement}"


@router.post("/features/discover", response_model=AgentResponse)
def discover_features(body: FeatureDiscoveryRequest, access: AccessScope = Depends(current_access)):
    if body.project_id not in access["project_ids"]:
        raise HTTPException(status_code=403, detail=f"No access to {body.project_id}")
    return _run(_discover_query(body.requirement), access, body.project_id)


# --------------------------------------------------------------------------- run log and feedback (Week 2)

@router.get("/runs")
def list_runs(access: AccessScope = Depends(current_access)):
    """The user's own recent runs: outcome, models, tokens, latency, guardrails fired and their rating."""
    with get_engine().connect() as conn:
        return runs.list_runs(conn, access)


@router.post("/runs/{run_id}/feedback")
def rate_answer(run_id: str, body: Feedback, access: AccessScope = Depends(current_access)):
    """Thumbs up / down on an answer. Also written to the chat's memory, so the next question is read with it."""
    from agent.memory import remember_feedback

    try:
        uuid.UUID(run_id)
        with get_engine().begin() as conn:
            saved = runs.save_feedback(conn, access, run_id, body.rating, body.tags, body.reason)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc
    except runs.FeedbackError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    remember_feedback(get_graph().store, access, saved.pop("conversation_id"), saved.pop("thread_id"),
                      {"rating": saved["rating"], "tags": saved["tags"], "reason": saved["reason"]})
    return saved


# --------------------------------------------------------------------------- reuse reviews (option B)

def _review_call(fn):
    try:
        return fn()
    except reviews.ReviewError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@router.get("/reviews")
def list_reviews(access: AccessScope = Depends(current_access)):
    """Reuse reviews this user requested, and those waiting for them as a project owner."""
    with get_engine().connect() as conn:
        return reviews.list_runs(conn, access)


@router.get("/reviews/{run_id}")
def get_review(run_id: str, access: AccessScope = Depends(current_access)):
    with get_engine().connect() as conn:
        return _review_call(lambda: reviews.get_run(conn, access, run_id))


@router.post("/reviews/{run_id}/request")
def request_review(run_id: str, body: ReviewRequest, access: AccessScope = Depends(current_access)):
    """The requester asks their lead to approve a reuse suggestion (nothing is sent before this)."""
    with get_engine().begin() as conn:
        _review_call(lambda: reviews.request_review(conn, access, run_id, body.project))
        return reviews.get_run(conn, access, run_id)


@router.post("/reviews/{run_id}/decision")
def decide_review(run_id: str, body: ReviewDecision, access: AccessScope = Depends(current_access)):
    """The source project's owner decides. The paused graph resumes: approved / rejected finish the run,
    needs_more_analysis re-runs the comparison with the owner's note and waits for review again."""
    with get_engine().begin() as conn:
        row = _review_call(lambda: reviews.claim(conn, access, run_id, body.decision, body.reason))
        reviewer = conn.execute(text("SELECT display_name FROM users WHERE id = :u"), {"u": access["user_id"]}).scalar()
    start = time.perf_counter()
    try:
        out = get_graph().invoke(
            Command(resume={"decision": body.decision, "reason": body.reason, "reviewer": reviewer}),
            _config(row["thread_id"]),
        )
    except Exception as exc:
        with get_engine().begin() as conn:
            reviews.release(conn, run_id)
        log.exception("resuming review %s failed", run_id)
        raise HTTPException(status_code=502, detail=f"The agent could not continue: {type(exc).__name__}") from exc
    paused = _paused(row["thread_id"])
    res = _response(out, int((time.perf_counter() - start) * 1000))
    with get_engine().begin() as conn:
        reviews.save_decision(conn, access, run_id, body.decision, body.reason, out,
                              res.model_dump(exclude={"review"}), paused)
        return reviews.get_run(conn, access, run_id)


# --------------------------------------------------------------------------- system cards (Phase D)

def _card_rows(access: AccessScope, project: str | None = None):
    with get_engine().connect() as conn:
        return conn.execute(
            text("""SELECT p.slug, p.name AS project_name, d.title, d.commit_sha, d.indexed_at, d.metadata
                    FROM documents d JOIN projects p ON p.id = d.project_id
                    WHERE d.organization_id = :o AND d.doc_type = 'system_card' AND d.status = 'current'
                      AND p.slug = ANY(:s) AND (CAST(:p AS text) IS NULL OR p.slug = :p)
                    ORDER BY p.slug"""),
            {"o": access["organization_id"], "s": access["project_ids"], "p": project},
        ).mappings().all()


def _coverage(card: dict) -> dict:
    from knowledge.system_card import SystemCard, coverage

    return coverage(SystemCard.model_validate(card))


@router.get("/graph")
def agent_graph():
    """The agent's LangGraph graph (nodes and edges), for the UI's live view of a run."""
    return describe(get_graph())


@router.get("/systems")
def list_systems(access: AccessScope = Depends(current_access)):
    """System cards for the projects this user can read."""
    out = []
    for r in _card_rows(access):
        m = r["metadata"]
        card = m["card"]
        out.append({"project": r["slug"], "project_name": r["project_name"], "name": card["system"]["name"],
                    "repo": m.get("repo"), "summary": card["system"]["summary"].get("text"),
                    "state": m.get("card_state"), "status": m.get("card_status"),
                    "generated_at": m.get("card_generated_at"), "coverage": _coverage(card),
                    "drift": len(card.get("drift", [])), "open_questions": len(card.get("open_questions", [])),
                    "diagrams": len(card.get("diagrams", []))})
    return out


@router.get("/systems/{project}")
def get_system(project: str, access: AccessScope = Depends(current_access)):
    """One project's system card with its state at the last indexing. 404 when missing or not readable."""
    rows = _card_rows(access, project)
    if not rows:
        raise HTTPException(status_code=404, detail="No system card for this project")
    r = rows[0]
    m = r["metadata"]
    return {"project": r["slug"], "project_name": r["project_name"], "state": m.get("card_state"),
            "problems": m.get("card_problems", []), "repo_url": m.get("repo_url"),
            "indexed_at": r["indexed_at"].isoformat() if r["indexed_at"] else None,
            "coverage": _coverage(m["card"]), "card": m["card"]}
