from __future__ import annotations

import logging
import time
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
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


def _run(query: str, access: AccessScope, project: str | None) -> AgentResponse:
    start = time.perf_counter()
    out = get_graph().invoke({"query": query, "access": access, "requested_project": project, "trace": []})
    return AgentResponse(
        intent=out.get("intent", "UNKNOWN"),
        answer=out.get("final_response", ""),
        clarification_required=out.get("clarification_required", False),
        review_status=out.get("review_status", "not_required"),
        citations=out.get("citations", []),
        recommendation=out.get("recommendation"),
        requested_project=out.get("requested_project"),
        errors=out.get("errors", []),
        latency_ms=int((time.perf_counter() - start) * 1000),
        trace=out.get("trace", []),
    )


@router.get("/users")
def list_dev_users():
    """Dev-only user switcher. Real auth replaces this (Week 2)."""
    return [{"email": e, "role": s["role"]} for e, s in DEV_USERS.items()]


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


@router.post("/features/discover", response_model=AgentResponse)
def discover_features(body: FeatureDiscoveryRequest, access: AccessScope = Depends(current_access)):
    if body.project_id not in access["project_ids"]:
        raise HTTPException(status_code=403, detail=f"No access to {body.project_id}")
    return _run(f"Have we built this before, and can we reuse it? {body.requirement}", access, body.project_id)
