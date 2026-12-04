"""Resolve what a user calls a project (slug, product name, repo name) to a project slug.

Aliases come from the projects and repositories tables, with a static fallback that
mirrors the seed data so offline tests behave the same. Names that resolve to nothing
are dropped (and reported), never treated as a project the user was denied.
"""

from __future__ import annotations

import re
from functools import lru_cache

STATIC_ALIASES = {
    "project-a": "project-a", "customer notification platform": "project-a", "cnp": "project-a",
    "notification-service": "project-a", "notification service": "project-a",
    "project-b": "project-b", "e-commerce platform": "project-b", "ecommerce platform": "project-b",
    "storefront": "project-b",
    "project-c": "project-c", "hr platform": "project-c", "hr-portal": "project-c", "hr portal": "project-c",
}


def _norm(name: str) -> str:
    n = name.strip().lower().replace("_", "-")
    m = re.fullmatch(r"project[\s-]?([a-z0-9]+)", n)
    return f"project-{m.group(1)}" if m else n


@lru_cache
def _aliases() -> dict[str, str]:
    aliases = dict(STATIC_ALIASES)
    try:
        from sqlalchemy import text

        from app.core.db import get_engine

        with get_engine().connect() as conn:
            for slug, name in conn.execute(text("SELECT slug, name FROM projects")):
                aliases[_norm(slug)] = slug
                aliases[_norm(name)] = slug
            for repo, slug in conn.execute(
                text("SELECT r.name, p.slug FROM repositories r JOIN projects p ON p.id = r.project_id")
            ):
                aliases[_norm(repo)] = slug
                aliases[_norm(repo.replace("-", " "))] = slug
    except Exception:
        pass
    return aliases


DEFAULT_NAMES = {"project-a": "Customer Notification Platform", "project-b": "E-commerce Platform",
                 "project-c": "HR Platform"}


@lru_cache
def _names() -> dict[str, str]:
    names = dict(DEFAULT_NAMES)
    try:
        from sqlalchemy import text

        from app.core.db import get_engine

        with get_engine().connect() as conn:
            names.update({slug: name for slug, name in conn.execute(text("SELECT slug, name FROM projects"))})
    except Exception:
        pass
    return names


def display_name(slug: str | None) -> str:
    """What people call a project. Answers use this, never the internal id ("project-a") or a letter."""
    return _names().get(slug or "", slug or "")


def resolve_projects(names: list[str]) -> tuple[list[str], list[str]]:
    """-> (project slugs, unresolved names)."""
    slugs, unknown = [], []
    for n in names:
        slug = _aliases().get(_norm(n))
        if slug:
            slugs.append(slug)
        else:
            unknown.append(n)
    return list(dict.fromkeys(slugs)), unknown
