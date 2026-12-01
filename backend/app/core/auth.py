"""Dev-only auth: the `X-User-Email` header picks one of the seeded users.

The AccessScope is built HERE (trusted server code) and handed to the graph;
nothing in the request body or retrieved text can widen it.
Access comes from Postgres (users + project_members). DEV_USERS mirrors the seed rows and is
used only when the database is unreachable, and by offline tests.
"""

from __future__ import annotations

from fastapi import Header, HTTPException

from agent.state import AccessScope
from app.core.config import get_settings

ORG_ID = "00000000-0000-0000-0000-000000000001"

DEV_USERS: dict[str, AccessScope] = {
    "engineer@northwind.example": AccessScope(
        organization_id=ORG_ID, user_id="00000000-0000-0000-0000-00000000e001", role="engineer",
        project_ids=["project-a", "project-b", "project-c"], can_read_policies=True,
    ),
    "hr.dev@northwind.example": AccessScope(
        organization_id=ORG_ID, user_id="00000000-0000-0000-0000-00000000e002", role="engineer",
        project_ids=["project-c"], can_read_policies=True,
    ),
    "employee@northwind.example": AccessScope(
        organization_id=ORG_ID, user_id="00000000-0000-0000-0000-00000000e003", role="employee",
        project_ids=[], can_read_policies=True,
    ),
}


POLICY_ROLES = {"employee", "engineer", "tech_lead", "project_manager", "knowledge_admin", "org_admin"}


def load_access(email: str) -> AccessScope | None:
    """AccessScope from the DB. Returns None for unknown users; raises if the DB is unreachable."""
    from sqlalchemy import text

    from app.core.db import get_engine

    with get_engine().connect() as conn:
        user = conn.execute(
            text("SELECT id, organization_id, role FROM users WHERE email = :e"), {"e": email}
        ).mappings().first()
        if user is None:
            return None
        slugs = conn.execute(
            text(
                """SELECT p.slug FROM project_members m JOIN projects p ON p.id = m.project_id
                   WHERE m.user_id = :u AND p.organization_id = :o AND p.status = 'active' ORDER BY p.slug"""
            ),
            {"u": user["id"], "o": user["organization_id"]},
        ).scalars().all()
    return AccessScope(
        organization_id=str(user["organization_id"]), user_id=str(user["id"]), role=user["role"],
        project_ids=list(slugs), can_read_policies=user["role"] in POLICY_ROLES,
    )


def current_access(x_user_email: str | None = Header(default=None)) -> AccessScope:
    email = (x_user_email or get_settings().dev_default_user).strip().lower()
    try:
        scope = load_access(email)
    except Exception:  # DB down: fall back to the seed mirror so the dev API still works
        scope = DEV_USERS.get(email)
    if scope is None:
        raise HTTPException(status_code=401, detail="Unknown user")
    return scope
