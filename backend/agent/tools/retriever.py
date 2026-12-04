"""Retrieval interface used by the graph.

Every method receives the trusted AccessScope and MUST filter by organization
and authorized projects inside the query (SQL WHERE), not after the fact.
Day 1 ships a NullRetriever so the graph runs end-to-end; Day 2 adds
PgRetriever (hybrid: Postgres full-text + pgvector) behind the same protocol.

Every returned hit is a dict with at least:
  content, score, citation={source_type, title, path, project, section|lines,
                            version, commit_sha, status, indexed_at}
"""

from __future__ import annotations

from typing import Protocol

from agent.state import AccessScope


class KnowledgeRetriever(Protocol):
    def search_policies(self, query: str, access: AccessScope, k: int = 6) -> list[dict]: ...

    def search_project_docs(
        self, query: str, access: AccessScope, projects: list[str] | None = None, k: int = 8
    ) -> list[dict]: ...

    def search_cards(
        self, query: str, access: AccessScope, projects: list[str] | None = None, k: int = 4
    ) -> list[dict]:
        """System card sections for readable projects."""
        ...

    def search_code(
        self, query: str, access: AccessScope, projects: list[str] | None = None, k: int = 8
    ) -> list[dict]: ...

    def find_features(
        self, capabilities: list[str], access: AccessScope, exclude_project: str | None = None,
        query: str | None = None, terms: list[str] | None = None,
    ) -> list[dict]: ...

    def read_files(self, paths: list[str], access: AccessScope, max_chunks_per_file: int = 2) -> list[dict]:
        """Leading chunks of specific indexed files (same access filter), e.g. a candidate's evidence files."""
        ...


class NullRetriever:
    """No knowledge indexed yet — lets the graph prove its 'insufficient evidence' path."""

    def search_policies(self, query, access, k=6):
        return []

    def search_project_docs(self, query, access, projects=None, k=8):
        return []

    def search_cards(self, query, access, projects=None, k=4):
        return []

    def search_code(self, query, access, projects=None, k=8):
        return []

    def find_features(self, capabilities, access, exclude_project=None, query=None, terms=None):
        return []

    def read_files(self, paths, access, max_chunks_per_file=2):
        return []
