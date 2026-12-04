"""PgRetriever: hybrid retrieval over Postgres (full-text + pgvector), fused with RRF.

Access control is in the SQL WHERE clause: organization, then the user's
authorized project ids (resolved from slugs in the trusted AccessScope).
Unauthorized rows are never fetched, so they cannot leak through ranking,
counts or citations. Deleted documents are never returned; superseded ones are,
tagged with their status, so "what changed?" questions can be answered.
"""

from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy import Engine, text

from agent.capabilities import normalize_capabilities, tag_words
from agent.state import AccessScope
from ingestion.embeddings import embed_query, to_pgvector

RRF_K = 60
CANDIDATES = 30
MAX_CHUNKS_PER_DOC = 2
SUPERSEDED_PENALTY = 0.5
EXPAND_DOC_TYPES = {"adr", "policy", "prd", "requirement", "architecture"}
EXPAND_TOP_DOCS = 2
EXPAND_WINDOW = 2
HISTORY_QUESTION = re.compile(r"\b(previous|old|older|earlier|before|changed?|history|superseded|v1|versions?)\b", re.IGNORECASE)

_SELECT = """
SELECT c.id AS chunk_id, c.chunk_index, c.content, c.section, c.start_line, c.end_line, c.page,
       d.id AS document_id, d.doc_type, d.title, d.path, d.version, d.effective_date, d.status, d.commit_sha,
       d.indexed_at, d.metadata->>'evidence_type' AS evidence_type, d.metadata->>'repo_url' AS repo_url,
       d.metadata->>'path_in_repo' AS path_in_repo, d.metadata->>'superseded_by' AS superseded_by,
       d.metadata->>'card_state' AS card_state, d.metadata->>'card_status' AS card_status,
       p.slug AS project
FROM document_chunks c
JOIN documents d ON d.id = c.document_id
LEFT JOIN projects p ON p.id = d.project_id
WHERE c.organization_id = :org AND d.status <> 'deleted' AND {scope}
"""

SCOPES = {
    "policy": "d.doc_type = 'policy' AND d.project_id IS NULL",
    "project_docs": "d.repository_id IS NULL AND d.doc_type <> 'system_card' AND d.project_id = ANY(CAST(:pids AS uuid[]))",
    "cards": "d.doc_type = 'system_card' AND d.project_id = ANY(CAST(:pids AS uuid[]))",
    "code": "d.repository_id IS NOT NULL AND d.project_id = ANY(CAST(:pids AS uuid[]))",
    "any_project": "d.project_id = ANY(CAST(:pids AS uuid[]))",
}

SOURCE_TYPE = {"policy": "policy", "readme": "readme", "code": "code", "test": "test",
               "release_notes": "release_notes", "config": "config", "system_card": "system_card"}


def _or_tsquery(query: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2]
    return " | ".join(dict.fromkeys(words))


def _citation(r: dict) -> dict:
    lines = f"{r['start_line']}-{r['end_line']}" if r["start_line"] else None
    return {
        k: v
        for k, v in {
            "source_type": SOURCE_TYPE.get(r["doc_type"], "project_document"),
            "doc_type": r["doc_type"],
            "evidence_type": r["evidence_type"],
            "title": r["title"],
            "path": r["path"],
            "project": r["project"],
            "section": r["section"],
            "lines": lines,
            "page": r["page"],
            "version": r["version"],
            "effective_date": r["effective_date"].isoformat() if r["effective_date"] else None,
            "status": r["status"],
            "superseded_by": r["superseded_by"],
            "commit_sha": r["commit_sha"],
            "repo_url": r["repo_url"],
            "path_in_repo": r["path_in_repo"],
            "document_id": str(r["document_id"]),
            "chunk_id": str(r["chunk_id"]),
            "indexed_at": r["indexed_at"].isoformat() if r["indexed_at"] else None,
            "card_state": r.get("card_state"),
            "card_status": r.get("card_status"),
        }.items()
        if v is not None
    }


def _feature_record(r) -> dict:
    """How to reuse the feature and its proof location. A location whose file is no longer current is dropped."""
    loc = r["location"]
    location = None
    if loc and r["location_chunk_id"]:
        location = {
            "source_type": "code", "doc_type": r["location_doc_type"], "evidence_type": "implementation",
            "project": r["project"], "path": loc["path"], "title": r["location_title"], "section": loc.get("symbol"),
            "lines": f"{loc['start_line']}-{loc['end_line']}", "commit_sha": loc.get("commit_sha"),
            "branch": r["location_branch"], "repo_url": r["location_repo_url"], "chunk_id": str(r["location_chunk_id"]),
        }
        location = {k: v for k, v in location.items() if v is not None}
    return {
        "name": r["name"],
        "unit": r["unit"] if location else None,
        "reuse_type": r["reuse_type"],
        "usage": r["usage"] if location else None,
        "dependencies": list(r["dependencies"] or []),
        "owner": r["owner"],
        "status": r["implementation_status"],
        "capabilities": list(r["capabilities"]),
        "similarity": round(float(r["similarity"]), 4) if r.get("similarity") is not None else None,
        "location": location,
    }


FEATURE_LIMIT = 25  # features handed to the comparison; small catalogs are returned whole


class PgRetriever:
    def __init__(self, engine: Engine):
        self.engine = engine
        self._project_ids: dict[tuple[str, str], str] = {}

    # ------------------------------------------------------------------ scope

    def _authorized_ids(self, access: AccessScope, requested: list[str] | None) -> list[str]:
        slugs = set(access["project_ids"])
        if requested:
            slugs &= set(requested)
        if not slugs:
            return []
        org = access["organization_id"]
        missing = [s for s in slugs if (org, s) not in self._project_ids]
        if missing:
            with self.engine.connect() as conn:
                for slug, pid in conn.execute(
                    text("SELECT slug, id FROM projects WHERE organization_id = :o AND slug = ANY(:s)"),
                    {"o": org, "s": missing},
                ):
                    self._project_ids[(org, slug)] = str(pid)
        return [self._project_ids[(org, s)] for s in slugs if (org, s) in self._project_ids]

    # ------------------------------------------------------------------ search

    def _hybrid(self, scope: str, query: str, access: AccessScope, pids: list[str] | None, k: int) -> list[dict]:
        params = {"org": access["organization_id"], "pids": pids or [], "n": CANDIDATES}
        base = _SELECT.format(scope=SCOPES[scope])
        ranked: dict[str, dict] = {}
        scores: dict[str, float] = defaultdict(float)

        with self.engine.connect() as conn:
            vec_rows = conn.execute(
                text(base + " ORDER BY c.embedding <=> CAST(:emb AS vector) LIMIT :n"),
                {**params, "emb": to_pgvector(embed_query(query))},
            ).mappings().all()
            tsq = _or_tsquery(query)
            fts_rows = (
                conn.execute(
                    text(base + " AND c.tsv @@ to_tsquery('english', :tsq)"
                                " ORDER BY ts_rank_cd(c.tsv, to_tsquery('english', :tsq)) DESC LIMIT :n"),
                    {**params, "tsq": tsq},
                ).mappings().all()
                if tsq
                else []
            )

        for rows in (vec_rows, fts_rows):
            for rank, r in enumerate(rows):
                cid = str(r["chunk_id"])
                ranked[cid] = dict(r)
                scores[cid] += 1.0 / (RRF_K + rank + 1)

        # Current versions outrank superseded ones unless the question is about what changed.
        if not HISTORY_QUESTION.search(query):
            for cid, r in ranked.items():
                if r["status"] == "superseded":
                    scores[cid] *= SUPERSEDED_PENALTY

        hits, per_doc = [], defaultdict(int)
        for cid in sorted(scores, key=scores.get, reverse=True):
            r = ranked[cid]
            if per_doc[r["document_id"]] >= MAX_CHUNKS_PER_DOC:
                continue
            per_doc[r["document_id"]] += 1
            hits.append({"content": r["content"], "score": round(scores[cid], 5), "citation": _citation(r),
                         "_chunk_index": r["chunk_index"]})
            if len(hits) >= k:
                break
        return self._expand(hits, params, base)

    def _expand(self, hits: list[dict], params: dict, base: str) -> list[dict]:
        """For the top short-form decision docs (ADR, policy, PRD, ...), add the neighbouring sections.

        A matched "Decision" section is much more useful with its "Context" and "Rationale"
        next to it. Neighbours go right after their hit, scored just below it; same access scope.
        """
        targets = []
        for h in hits:
            if h["citation"]["doc_type"] in EXPAND_DOC_TYPES and h["citation"]["document_id"] not in {
                t["citation"]["document_id"] for t in targets
            }:
                targets.append(h)
            if len(targets) >= EXPAND_TOP_DOCS:
                break
        have = {h["citation"]["chunk_id"] for h in hits}
        extra: dict[str, list[dict]] = {}
        if targets:
            with self.engine.connect() as conn:
                for t in targets:
                    rows = conn.execute(
                        text(base + " AND d.id = CAST(:doc AS uuid) AND c.chunk_index BETWEEN :lo AND :hi"
                                    " ORDER BY c.chunk_index"),
                        {**params, "doc": t["citation"]["document_id"],
                         "lo": t["_chunk_index"] - EXPAND_WINDOW, "hi": t["_chunk_index"] + EXPAND_WINDOW},
                    ).mappings().all()
                    extra[t["citation"]["chunk_id"]] = [
                        {"content": r["content"], "score": round(t["score"] * 0.99, 5), "citation": _citation(r),
                         "expanded_from": t["citation"]["chunk_id"]}
                        for r in rows if str(r["chunk_id"]) not in have
                    ]
                    have |= {str(r["chunk_id"]) for r in rows}
        out = []
        for h in hits:
            h.pop("_chunk_index", None)
            out.append(h)
            out += extra.get(h["citation"]["chunk_id"], [])
        return out

    def search_policies(self, query: str, access: AccessScope, k: int = 6) -> list[dict]:
        if not access["can_read_policies"]:
            return []
        return self._hybrid("policy", query, access, None, k)

    def search_project_docs(self, query, access, projects=None, k=8):
        pids = self._authorized_ids(access, projects)
        return self._hybrid("project_docs", query, access, pids, k) if pids else []

    def search_cards(self, query, access, projects=None, k=4):
        """System card sections (how it is built and why) for the projects the user can read."""
        pids = self._authorized_ids(access, projects)
        return self._hybrid("cards", query, access, pids, k) if pids else []

    def search_code(self, query, access, projects=None, k=8):
        pids = self._authorized_ids(access, projects)
        return self._hybrid("code", query, access, pids, k) if pids else []

    def read_files(self, paths: list[str], access: AccessScope, max_chunks_per_file: int = 2) -> list[dict]:
        pids = self._authorized_ids(access, None)
        if not pids or not paths:
            return []
        sql = _SELECT.format(scope=SCOPES["any_project"])
        sql += " AND d.path = ANY(:paths) AND c.chunk_index < :n ORDER BY d.path, c.chunk_index"
        with self.engine.connect() as conn:
            rows = conn.execute(text(sql), {"org": access["organization_id"], "pids": pids, "paths": paths,
                                            "n": max_chunks_per_file}).mappings().all()
        return [{"content": r["content"], "score": 0.0, "citation": _citation(r)} for r in rows]

    # ------------------------------------------------------------------ features

    def find_features(self, capabilities, access, exclude_project=None, query=None, terms=None):
        """One row per (feature, evidence file) in authorized projects that overlaps the capabilities.

        Capabilities are the shared vocabulary plus any per-repo tag the catalog actually uses (words from the
        capabilities and `terms`, e.g. technologies like Slack). With a query, features are ranked by capability
        overlap, then by similarity to the query, and only the best FEATURE_LIMIT are returned, so a large
        catalog does not flood the comparison."""
        pids = self._authorized_ids(access, None)
        if not pids:
            return []
        core = normalize_capabilities(capabilities or [])
        words = tag_words([*(capabilities or []), *(terms or [])])
        tags: set[str] = set()
        with self.engine.connect() as conn:
            if words:
                vocab = set(conn.execute(
                    text("SELECT DISTINCT unnest(capabilities) FROM features WHERE organization_id=:org "
                         "AND project_id = ANY(CAST(:pids AS uuid[]))"),
                    {"org": access["organization_id"], "pids": pids}).scalars())
                tags = words & vocab
        # Filter only when the request names shared-vocabulary capabilities (as before); tags widen that filter
        # and rank, but never narrow a request that names none.
        caps = sorted({*core, *tags})
        filter_caps = caps if core else []
        sql = """
            SELECT f.id, f.name, 1 - (f.embedding <=> CAST(:emb AS vector)) AS similarity, f.description, f.capabilities, f.implementation_status, f.tech_stack,
                   f.unit, f.reuse_type, f.usage, f.dependencies, f.owner, f.location,
                   loc.chunk_id AS location_chunk_id, loc.title AS location_title, loc.doc_type AS location_doc_type,
                   loc.repo_url AS location_repo_url, loc.branch AS location_branch,
                   p.slug AS project, e.path, e.evidence_type, e.commit_sha, e.branch, e.start_line, e.end_line,
                   e.verification_status, d.title, d.doc_type, d.metadata->>'repo_url' AS repo_url
            FROM features f
            JOIN projects p ON p.id = f.project_id
            JOIN feature_evidence e ON e.feature_id = f.id
            LEFT JOIN documents d ON d.id = e.document_id
            LEFT JOIN LATERAL (
                SELECT c.id AS chunk_id, ld.title, ld.doc_type, ld.metadata->>'repo_url' AS repo_url,
                       ld.metadata->>'branch' AS branch
                FROM documents ld JOIN document_chunks c ON c.document_id = ld.id
                WHERE ld.id = CAST(f.location->>'document_id' AS uuid) AND ld.status = 'current'
                  AND c.start_line = CAST(f.location->>'start_line' AS int)
                LIMIT 1) loc ON f.location IS NOT NULL
            WHERE f.organization_id = :org AND f.project_id = ANY(CAST(:pids AS uuid[]))
              AND e.verification_status = 'verified' AND (d.id IS NULL OR d.status = 'current')
              AND (CAST(:caps AS text[]) = '{}' OR f.capabilities && CAST(:caps AS text[]))
              AND (CAST(:excl AS text) IS NULL OR p.slug <> :excl)
            ORDER BY f.id, e.path"""
        with self.engine.connect() as conn:
            rows = conn.execute(
                text(sql), {"org": access["organization_id"], "pids": pids, "caps": filter_caps, "excl": exclude_project,
                            "emb": to_pgvector(embed_query(query or " ".join(caps) or "feature"))}
            ).mappings().all()
        best: dict = {}
        for r in rows:
            best[r["id"]] = (-len(set(r["capabilities"]) & set(caps)), -float(r["similarity"] or 0))
        keep = set(sorted(best, key=best.get)[:FEATURE_LIMIT])
        rows = [r for r in rows if r["id"] in keep]
        out = []
        for r in rows:
            lines = f"{r['start_line']}-{r['end_line']}" if r["start_line"] else None
            out.append(
                {
                    "feature_id": str(r["id"]),
                    "project": r["project"],
                    "name": r["name"],
                    "description": r["description"],
                    "capabilities": list(r["capabilities"]),
                    "implementation_status": r["implementation_status"],
                    "similarity": round(float(r["similarity"] or 0), 4),
                    "tech_stack": list(r["tech_stack"]),
                    "record": _feature_record(r),
                    "citation": {
                        k: v
                        for k, v in {
                            "source_type": SOURCE_TYPE.get(r["doc_type"], "project_document"),
                            "doc_type": r["doc_type"],
                            "evidence_type": r["evidence_type"],
                            "project": r["project"],
                            "path": r["path"],
                            "title": r["title"],
                            "lines": lines,
                            "commit_sha": r["commit_sha"],
                            "branch": r["branch"],
                            "repo_url": r["repo_url"],
                        }.items()
                        if v is not None
                    },
                }
            )
        return out
