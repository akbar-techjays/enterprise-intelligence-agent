"""Reuse reviews: the requester's lead approves, rejects or asks for more analysis.
review_project is the requesting project; its leads are the users with access 'admin' on it.

A reuse run that ends with review_status "pending" is paused in LangGraph (await_review) and recorded here:
agent_threads holds the LangGraph thread id, agent_runs the requester, the stored result and whose project
is under review. Owners are the users with access 'admin' on that project (project_members).

Rules enforced here, before the graph is resumed:
  - nobody is asked until the requester requests approval and picks which of their projects' lead decides
  - only a lead of that project may decide; the requester may view but not decide
  - a run can be decided once per round: the row is claimed (awaiting_review -> running) atomically
  - rejecting or asking for more analysis needs a reason
Every decision is written to approvals and audit_log (ids only, never document content).
"""

from __future__ import annotations

import json

from sqlalchemy import Connection, text

from agent.state import AccessScope

DECISIONS = ("approved", "rejected", "needs_more_analysis")
QUERY_PREFIX = "Have we built this before, and can we reuse it? "


class ReviewError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def owners(conn: Connection, org_id: str, project: str) -> list[dict]:
    rows = conn.execute(
        text("""SELECT u.id, u.email, u.display_name FROM project_members m
                JOIN users u ON u.id = m.user_id JOIN projects p ON p.id = m.project_id
                WHERE p.organization_id = :o AND p.slug = :s AND m.access = 'admin' ORDER BY u.display_name"""),
        {"o": org_id, "s": project},
    ).mappings().all()
    return [{"id": str(r["id"]), "email": r["email"], "name": r["display_name"] or r["email"]} for r in rows]


def is_owner(conn: Connection, access: AccessScope, project: str | None) -> bool:
    return bool(project) and any(o["id"] == access["user_id"] for o in owners(conn, access["organization_id"], project))


def _audit(conn: Connection, access: AccessScope, action: str, run_id: str, detail: dict) -> None:
    conn.execute(
        text("INSERT INTO audit_log (organization_id, user_id, action, resource, detail) "
             "VALUES (:o, :u, :a, :r, CAST(:d AS jsonb))"),
        {"o": access["organization_id"], "u": access["user_id"], "a": action, "r": f"agent_run:{run_id}",
         "d": json.dumps(detail)},
    )


def record_run(conn: Connection, access: AccessScope, thread_id: str, query: str, out: dict, result: dict) -> str:
    """Store a run that is waiting for review. Returns the run id."""
    review = out.get("review") or {}
    tid = conn.execute(
        text("INSERT INTO agent_threads (user_id, thread_id, title) VALUES (:u, :t, :title) RETURNING id"),
        {"u": access["user_id"], "t": thread_id, "title": query[:200]},
    ).scalar()
    run_id = str(conn.execute(
        text("""INSERT INTO agent_runs (thread_id, user_id, query, intent, status, result, requested_project,
                                        review_project, review_status)
                VALUES (:t, :u, :q, :i, 'awaiting_review', CAST(:r AS jsonb), :rp, :vp, 'not_requested') RETURNING id"""),
        {"t": tid, "u": access["user_id"], "q": query, "i": out.get("intent"), "r": json.dumps(result, default=str),
         "rp": out.get("requested_project"), "vp": out.get("requested_project")},
    ).scalar())
    _audit(conn, access, "reuse_suggested", run_id, {"source_project": review.get("source_project")})
    return run_id


def _run_row(conn: Connection, run_id: str, org_id: str) -> dict | None:
    row = conn.execute(
        text("""SELECT r.id, r.user_id, r.query, r.status, r.result, r.requested_project, r.review_project,
                       r.review_status, r.created_at, t.thread_id, u.display_name AS requester, u.email AS requester_email
                FROM agent_runs r JOIN agent_threads t ON t.id = r.thread_id JOIN users u ON u.id = r.user_id
                WHERE r.id = CAST(:id AS uuid) AND u.organization_id = :o"""),
        {"id": run_id, "o": org_id},
    ).mappings().first()
    return dict(row) if row else None


def _history(conn: Connection, run_id: str) -> list[dict]:
    rows = conn.execute(
        text("""SELECT a.decision, a.reason, a.created_at, u.display_name FROM approvals a
                JOIN users u ON u.id = a.reviewer_id WHERE a.run_id = CAST(:id AS uuid) ORDER BY a.created_at"""),
        {"id": run_id},
    ).mappings().all()
    return [{"decision": r["decision"], "reason": r["reason"], "reviewer": r["display_name"],
             "at": r["created_at"].isoformat()} for r in rows]


def requestable(conn: Connection, access: AccessScope) -> list[dict]:
    """The requester's projects that have a lead: where they can send a reuse suggestion for approval."""
    out = []
    for slug in access["project_ids"]:
        leads = owners(conn, access["organization_id"], slug)
        if leads and not any(lead["id"] == access["user_id"] for lead in leads):
            name = conn.execute(text("SELECT name FROM projects WHERE organization_id = :o AND slug = :s"),
                                {"o": access["organization_id"], "s": slug}).scalar()
            out.append({"id": slug, "name": name or slug, "leads": [lead["name"] for lead in leads]})
    return out


def review_info(conn: Connection, access: AccessScope, row: dict) -> dict:
    status = row["review_status"] if row["status"] != "running" else "deciding"
    mine = str(row["user_id"]) == access["user_id"]
    return {
        "can_request": mine and status == "not_requested",
        "requestable": requestable(conn, access) if mine and status == "not_requested" else [],
        "run_id": str(row["id"]),
        "status": status,
        "project": row["review_project"],
        "owners": [{"name": o["name"], "email": o["email"]}
                   for o in owners(conn, access["organization_id"], row["review_project"])] if row["review_project"] else [],
        "requester": row["requester"],
        "requested_project": row["requested_project"],
        "can_review": status == "pending" and is_owner(conn, access, row["review_project"]),
        "history": _history(conn, str(row["id"])),
        "created_at": row["created_at"].isoformat(),
    }


def get_run(conn: Connection, access: AccessScope, run_id: str) -> dict:
    """The stored result plus review info. Visible to the requester and to the review project's owners."""
    row = _run_row(conn, run_id, access["organization_id"])
    lead_can_see = row is not None and row["review_status"] != "not_requested" and is_owner(conn, access, row["review_project"])
    if row is None or not (str(row["user_id"]) == access["user_id"] or lead_can_see):
        raise ReviewError(404, "Review not found")
    result = row["result"]
    if str(row["user_id"]) != access["user_id"]:
        result = _lead_view(result, access)
    return {**result, "review": review_info(conn, access, row)}


def _lead_view(result: dict, access: AccessScope) -> dict:
    """What the lead sees: the full recommendation the requester asks to act on (files, gaps, risks), shared
    by the requester, but only the source excerpts the lead may open themselves. The run used the requester's
    access, which can be wider than the lead's."""
    readable = set(access["project_ids"])
    return {**result, "citations": [c for c in result.get("citations", []) if c.get("project") in readable]}


def list_runs(conn: Connection, access: AccessScope) -> dict:
    owned = conn.execute(
        text("""SELECT p.slug FROM project_members m JOIN projects p ON p.id = m.project_id
                WHERE m.user_id = :u AND m.access = 'admin'"""),
        {"u": access["user_id"]},
    ).scalars().all()
    rows = conn.execute(
        text("""SELECT r.id, r.user_id, r.query, r.status, r.review_status, r.review_project, r.requested_project,
                       r.created_at, r.result->'recommendation'->'verdict'->>'label' AS verdict,
                       u.display_name AS requester
                FROM agent_runs r JOIN users u ON u.id = r.user_id
                WHERE u.organization_id = :o AND r.review_status <> 'not_requested'
                  AND (r.user_id = :u OR r.review_project = ANY(:owned))
                ORDER BY r.created_at DESC LIMIT 100"""),
        {"o": access["organization_id"], "u": access["user_id"], "owned": list(owned)},
    ).mappings().all()
    items = [{
        "run_id": str(r["id"]),
        "requirement": r["query"].removeprefix(QUERY_PREFIX),
        "status": r["review_status"] if r["status"] != "running" else "deciding",
        "review_project": r["review_project"],
        "requested_project": r["requested_project"],
        "verdict": r["verdict"],
        "requester": r["requester"],
        "mine": str(r["user_id"]) == access["user_id"],
        "to_review": r["review_project"] in owned,
        "created_at": r["created_at"].isoformat(),
    } for r in rows]
    return {"owned_projects": list(owned), "items": items}


def request_review(conn: Connection, access: AccessScope, run_id: str, project: str) -> None:
    """The requester sends the suggestion to the lead of one of their projects. Until then nobody is asked."""
    row = _run_row(conn, run_id, access["organization_id"])
    if row is None or str(row["user_id"]) != access["user_id"]:
        raise ReviewError(404, "Review not found")
    if row["review_status"] != "not_requested":
        raise ReviewError(409, "Approval was already requested")
    if project not in {p["id"] for p in requestable(conn, access)}:
        raise ReviewError(422, "Pick one of your projects that has a lead")
    conn.execute(text("UPDATE agent_runs SET review_project = :p, review_status = 'pending' WHERE id = CAST(:id AS uuid)"),
                 {"p": project, "id": run_id})
    _audit(conn, access, "review_requested", run_id, {"review_project": project})


def claim(conn: Connection, access: AccessScope, run_id: str, decision: str, reason: str | None) -> dict:
    """Check the reviewer and the decision, then claim the run so no one else decides this round."""
    if decision not in DECISIONS:
        raise ReviewError(422, f"Decision must be one of {', '.join(DECISIONS)}")
    if decision != "approved" and not (reason or "").strip():
        raise ReviewError(422, "Give a reason when you reject or ask for more analysis")
    row = _run_row(conn, run_id, access["organization_id"])
    if row is None:
        raise ReviewError(404, "Review not found")
    if row["review_status"] == "not_requested":
        raise ReviewError(404 if str(row["user_id"]) != access["user_id"] else 409, "Approval has not been requested yet")
    if not is_owner(conn, access, row["review_project"]):
        if str(row["user_id"]) == access["user_id"]:
            raise ReviewError(403, f"Only an owner of {row['review_project']} can decide this review")
        raise ReviewError(404, "Review not found")
    claimed = conn.execute(
        text("UPDATE agent_runs SET status = 'running' WHERE id = CAST(:id AS uuid) AND status = 'awaiting_review' "
             "RETURNING id"), {"id": run_id}).scalar()
    if claimed is None:
        raise ReviewError(409, "This review was already decided")
    return row


def release(conn: Connection, run_id: str) -> None:
    """Undo a claim when resuming the graph failed, so the owner can try again."""
    conn.execute(text("UPDATE agent_runs SET status = 'awaiting_review' WHERE id = CAST(:id AS uuid) AND status = 'running'"),
                 {"id": run_id})


def save_decision(conn: Connection, access: AccessScope, run_id: str, decision: str, reason: str | None,
                  out: dict, result: dict, paused: bool) -> None:
    status = out.get("review_status") or decision
    conn.execute(
        text("""UPDATE agent_runs SET status = :st, review_status = :rs, result = CAST(:r AS jsonb), intent = :i
                WHERE id = CAST(:id AS uuid)"""),
        {"st": "awaiting_review" if paused else "completed", "rs": status, "r": json.dumps(result, default=str),
         "i": out.get("intent"), "id": run_id},
    )
    conn.execute(
        text("INSERT INTO approvals (run_id, reviewer_id, decision, reason) VALUES (CAST(:r AS uuid), :u, :d, :why)"),
        {"r": run_id, "u": access["user_id"], "d": decision, "why": (reason or "").strip() or None},
    )
    _audit(conn, access, "review_decision", run_id, {"decision": decision, "review_status": status})
