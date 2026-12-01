from __future__ import annotations

import json
import logging
import time
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import text

from agent.graph import build_graph
from agent.state import AccessScope
from agent.tools.pg_retriever import PgRetriever
from app.core.auth import DEV_USERS, current_access
from app.core.db import get_engine, index_ready
from app.schemas.api import AgentResponse, AssistantQuery, FeatureDiscoveryRequest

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
    # empty retriever so the API still starts. Week 2: pass a Postgres checkpointer.
    if index_ready():
        return build_graph(PgRetriever(get_engine()))
    log.warning("No indexed knowledge found; run `uv run python -m ingestion`. Using NullRetriever.")
    return build_graph()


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
        "unresolved_projects": ents.get("unresolved_projects", []),
    }


def _response(out: dict, latency_ms: int) -> AgentResponse:
    return AgentResponse(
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
    )


def _state(query: str, access: AccessScope, project: str | None) -> dict:
    return {"query": query, "access": access, "requested_project": project, "trace": []}


def _run(query: str, access: AccessScope, project: str | None) -> AgentResponse:
    start = time.perf_counter()
    out = get_graph().invoke(_state(query, access, project))
    return _response(out, int((time.perf_counter() - start) * 1000))


def _sse(event: str, data: dict | str) -> str:
    payload = data if isinstance(data, str) else json.dumps(data, default=str)
    return f"event: {event}\ndata: {payload}\n\n"


def _stream(query: str, access: AccessScope, project: str | None):
    """Server-sent events: one `step` per graph node as it finishes, then `result` (or `error`)."""
    start = time.perf_counter()
    final: dict = {}
    try:
        for mode, chunk in get_graph().stream(_state(query, access, project), stream_mode=["updates", "values"]):
            if mode == "updates":
                for node, update in chunk.items():
                    info = (update or {}).get("trace", [{}])
                    yield _sse("step", {"node": node, "info": info[-1] if info else {},
                                        "elapsed_ms": int((time.perf_counter() - start) * 1000)})
            else:
                final = chunk
        yield _sse("result", _response(final, int((time.perf_counter() - start) * 1000)).model_dump())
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
    return _run(body.query, access, body.project_id)


@router.post("/assistant/stream")
def assistant_stream(body: AssistantQuery, access: AccessScope = Depends(current_access)):
    return StreamingResponse(_stream(body.query, access, body.project_id), media_type="text/event-stream",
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
