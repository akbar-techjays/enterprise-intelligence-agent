from __future__ import annotations

from agent.projects import resolve_projects
from agent.state import EnterpriseAgentState


def check_permissions(state: EnterpriseAgentState) -> dict:
    """Narrow the entity projects to what the user may read.

    The AccessScope itself comes from the API's auth layer; this node only
    intersects it with what the query asked about and records denials so the
    response can say "you don't have access to X" without leaking X's content.
    """
    access = state["access"]
    requested, unresolved = resolve_projects(state.get("entities", {}).get("projects", []))
    allowed = set(access["project_ids"])
    denied = [p for p in requested if p not in allowed]
    scoped = [p for p in requested if p in allowed]

    entities = {**state.get("entities", {}), "projects": scoped, "denied_projects": denied,
                "unresolved_projects": unresolved}
    return {
        "entities": entities,
        "trace": [{"node": "check_permissions", "authorized": sorted(allowed), "denied": denied,
                   "unresolved": unresolved}],
    }
