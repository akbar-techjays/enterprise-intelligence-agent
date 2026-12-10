"""Ingestion pipeline: project documents and code repositories -> documents + document_chunks.

Idempotent. Per file:
  unchanged (same path + content hash)  -> skipped
  changed                               -> old version removed, its feature evidence marked stale
  gone from disk                        -> document marked 'deleted' (kept for audit, never retrieved)
Secret files (.env, keys) and files containing literal secrets are never read into the index.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import date
from fnmatch import fnmatch
from pathlib import Path

from sqlalchemy import Connection, text

from ingestion.embeddings import embed_passages, to_pgvector
from ingestion.parsers import (
    CODE_SUFFIXES,
    SUPPORTED_SUFFIXES,
    classify_doc_type,
    contains_secret,
    content_hash,
    evidence_type_for,
    is_secret_file,
    parse_file,
)

log = logging.getLogger("ingestion")

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build", ".next"}

# Real repositories (data/real_repos, see ingestion.github_sync): code and docs only, no generated or bulky files.
REAL_SKIP_DIRS = SKIP_DIRS | {"vendor", "coverage", ".idea", ".vscode", "venv", "env", "out", "target", "public",
                              "static", "assets", "fixtures", ".dart_tool", "Pods", "android", "ios", "migrations"}
REAL_SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock", "composer.lock",
                   "uv.lock", "Cargo.lock", "pubspec.lock", "tsconfig.tsbuildinfo"}
REAL_MAX_BYTES = 120_000


@dataclass
class SourceFile:
    abs_path: Path
    rel_path: str  # relative to data/, used as documents.path and in citations
    project_slug: str | None
    source_type: str  # project_document | github
    repo: dict | None = None  # manifest entry


@dataclass
class IngestReport:
    indexed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    skipped_secret: list[str] = field(default_factory=list)
    skipped_unsupported: list[str] = field(default_factory=list)
    marked_deleted: list[str] = field(default_factory=list)
    chunks: int = 0
    cards: dict[str, str] = field(default_factory=dict)  # card path -> current | stale | broken | invalid: ...

    def summary(self) -> str:
        return (
            f"indexed={len(self.indexed)} unchanged={len(self.unchanged)} chunks={self.chunks} "
            f"secret_skipped={len(self.skipped_secret)} unsupported={len(self.skipped_unsupported)} "
            f"deleted={len(self.marked_deleted)} cards={len(self.cards)}"
        )


# --------------------------------------------------------------------------- discovery

def _walk(root: Path, skip_dirs: set[str] = SKIP_DIRS):
    for p in sorted(root.rglob("*")):
        if p.is_file() and not any(part in skip_dirs for part in p.relative_to(root).parts):
            yield p


def _real_file_ok(p: Path) -> bool:
    name = p.name
    if name in REAL_SKIP_NAMES or name.endswith((".min.js", ".min.css", ".bundle.js", ".map", ".snap")):
        return False
    try:
        size = p.stat().st_size
    except OSError:
        return False
    return 0 < size <= (40_000 if p.suffix.lower() == ".json" else REAL_MAX_BYTES)


def index_ignored(data_dir: Path) -> list[str]:
    """Glob patterns (relative to data_dir) from data/.indexignore that are never indexed."""
    f = data_dir / ".indexignore"
    if not f.exists():
        return []
    return [ln.strip() for ln in f.read_text().splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def discover(data_dir: Path) -> list[SourceFile]:
    ignored = index_ignored(data_dir)
    return [f for f in _discover(data_dir) if not any(fnmatch(f.rel_path, g) for g in ignored)]


def _discover(data_dir: Path) -> list[SourceFile]:
    files: list[SourceFile] = []
    for proj_dir in sorted((data_dir / "project_documents").iterdir()):
        if proj_dir.is_dir():
            slug = proj_dir.name.replace("_", "-")  # project_a -> project-a
            for p in _walk(proj_dir):
                files.append(SourceFile(p, p.relative_to(data_dir).as_posix(), slug, "project_document"))

    manifest = json.loads((data_dir / "github_repos" / "manifest.json").read_text())
    for repo in manifest["repositories"]:
        root = data_dir / repo["local_path"]
        excluded = set(repo.get("exclude_from_index", []))
        for p in _walk(root):
            rel_in_repo = p.relative_to(root).as_posix()
            sf = SourceFile(p, p.relative_to(data_dir).as_posix(), repo["project_id"], "github", repo)
            sf.repo = {**repo, "path_in_repo": rel_in_repo, "excluded": rel_in_repo in excluded}
            files.append(sf)

    real = data_dir / "real_repos" / "manifest.json"
    if real.exists():
        for repo in json.loads(real.read_text())["repositories"]:
            root = data_dir / repo["local_path"]
            if not root.is_dir():
                continue
            for p in _walk(root, REAL_SKIP_DIRS):
                if p.suffix.lower() not in SUPPORTED_SUFFIXES or p.suffix.lower() in {".pdf", ".docx"} \
                        or not _real_file_ok(p):
                    continue
                sf = SourceFile(p, p.relative_to(data_dir).as_posix(), repo["project_id"], "github", repo)
                sf.repo = {**repo, "path_in_repo": p.relative_to(root).as_posix(), "excluded": False}
                files.append(sf)
    return files


# --------------------------------------------------------------------------- DB helpers

def _ids(conn: Connection, org_id: str) -> dict[str, str]:
    rows = conn.execute(text("SELECT slug, id FROM projects WHERE organization_id = :o"), {"o": org_id})
    return {slug: str(pid) for slug, pid in rows}


def _source_id(conn: Connection, org_id: str, type_: str, name: str) -> str:
    sid = conn.execute(
        text("SELECT id FROM knowledge_sources WHERE organization_id=:o AND type=:t AND name=:n"),
        {"o": org_id, "t": type_, "n": name},
    ).scalar()
    if sid is None:
        sid = conn.execute(
            text("INSERT INTO knowledge_sources (organization_id, type, name) VALUES (:o,:t,:n) RETURNING id"),
            {"o": org_id, "t": type_, "n": name},
        ).scalar()
    conn.execute(text("UPDATE knowledge_sources SET status='indexing', error=NULL WHERE id=:id"), {"id": sid})
    return str(sid)


def _repository_id(conn: Connection, org_id: str, project_id: str, source_id: str, repo: dict) -> str:
    return str(
        conn.execute(
            text(
                """INSERT INTO repositories (organization_id, project_id, source_id, name, repo_url, default_branch,
                                            indexed_commit, language, last_indexed_at)
                   VALUES (:o,:p,:s,:n,:u,:b,:c,:l,NOW())
                   ON CONFLICT (organization_id, repo_url) DO UPDATE
                     SET indexed_commit=EXCLUDED.indexed_commit, last_indexed_at=NOW(), project_id=EXCLUDED.project_id
                   RETURNING id"""
            ),
            {"o": org_id, "p": project_id, "s": source_id, "n": repo["name"], "u": repo["repo_url"],
             "b": repo.get("default_branch", "main"), "c": repo.get("commit_sha"), "l": repo.get("language")},
        ).scalar()
    )


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _drop_previous_versions(conn: Connection, org_id: str, rel_path: str) -> None:
    """Remove older versions of this path; keep feature evidence but mark it stale."""
    old_ids = [
        r[0]
        for r in conn.execute(
            text("SELECT id FROM documents WHERE organization_id=:o AND path=:p"), {"o": org_id, "p": rel_path}
        )
    ]
    if not old_ids:
        return
    conn.execute(
        text("UPDATE feature_evidence SET verification_status='stale', document_id=NULL WHERE document_id = ANY(:ids)"),
        {"ids": old_ids},
    )
    conn.execute(text("UPDATE documents SET supersedes_id=NULL WHERE supersedes_id = ANY(:ids)"), {"ids": old_ids})
    conn.execute(text("DELETE FROM documents WHERE id = ANY(:ids)"), {"ids": old_ids})


# --------------------------------------------------------------------------- ingest

def ingest(conn: Connection, data_dir: Path, org_id: str, checkpoint=None) -> IngestReport:
    """`checkpoint`: optional callable run every 200 indexed files (the CLI commits there)."""
    report = IngestReport()
    projects = _ids(conn, org_id)
    files = discover(data_dir)
    seen_paths: set[str] = set()
    sources: dict[tuple[str, str], str] = {}
    repo_ids: dict[str, str] = {}

    for sf in files:
        if is_secret_file(sf.abs_path) or (sf.repo and sf.repo.get("excluded")):
            report.skipped_secret.append(sf.rel_path)
            continue
        if sf.abs_path.suffix.lower() not in SUPPORTED_SUFFIXES:
            report.skipped_unsupported.append(sf.rel_path)
            continue

        binary = sf.abs_path.suffix.lower() in {".pdf", ".docx"}
        raw = sf.abs_path.read_bytes()
        text_content = None if binary else raw.decode("utf-8", errors="replace")
        if text_content is not None and "\x00" in text_content:  # UTF-16 or binary content: Postgres text can't hold it
            report.skipped_unsupported.append(sf.rel_path)
            continue
        if text_content is not None and contains_secret(text_content, code=sf.abs_path.suffix.lower() in CODE_SUFFIXES):
            report.skipped_secret.append(sf.rel_path)
            log.warning("secret-like value found, not indexed: %s", sf.rel_path)
            continue

        seen_paths.add(sf.rel_path)
        digest = content_hash(raw.decode("latin-1") if binary else text_content)
        exists = conn.execute(
            text("SELECT 1 FROM documents WHERE organization_id=:o AND path=:p AND content_hash=:h AND status<>'deleted'"),
            {"o": org_id, "p": sf.rel_path, "h": digest},
        ).scalar()
        if exists:
            report.unchanged.append(sf.rel_path)
            continue

        project_id = projects.get(sf.project_slug) if sf.project_slug else None
        if sf.project_slug and project_id is None:
            raise ValueError(f"{sf.rel_path}: unknown project {sf.project_slug}")

        src_name = sf.repo["name"] if sf.repo else sf.source_type
        key = (sf.source_type, src_name)
        if key not in sources:
            sources[key] = _source_id(conn, org_id, sf.source_type, src_name)
        repository_id = None
        if sf.repo:
            if sf.repo["name"] not in repo_ids:
                repo_ids[sf.repo["name"]] = _repository_id(conn, org_id, project_id, sources[key], sf.repo)
            repository_id = repo_ids[sf.repo["name"]]

        parsed = parse_file(sf.abs_path, text_content)
        meta = parsed.meta
        doc_type = classify_doc_type(sf.rel_path)
        _drop_previous_versions(conn, org_id, sf.rel_path)

        doc_meta = {
            k: v for k, v in {
                "supersedes": meta.get("supersedes"),
                "superseded_by": meta.get("superseded_by"),
                "repo_url": sf.repo["repo_url"] if sf.repo else None,
                "path_in_repo": sf.repo["path_in_repo"] if sf.repo else None,
                "branch": sf.repo.get("default_branch") if sf.repo else None,
                "evidence_type": evidence_type_for(doc_type),
            }.items() if v
        }
        doc_id = conn.execute(
            text(
                """INSERT INTO documents (organization_id, project_id, source_id, repository_id, doc_type, title, path,
                                         version, effective_date, owner, classification, status, commit_sha,
                                         content_hash, external_id, metadata)
                   VALUES (:o,:p,:s,:r,:dt,:t,:path,:v,:ed,:owner,:cls,:st,:sha,:h,:ext,CAST(:m AS JSONB))
                   RETURNING id"""
            ),
            {
                "o": org_id, "p": project_id, "s": sources[key], "r": repository_id, "dt": doc_type,
                "t": parsed.title, "path": sf.rel_path, "v": meta.get("version"),
                "ed": _parse_date(meta.get("effective_date")), "owner": meta.get("owner"),
                "cls": meta.get("classification") or "internal",
                "st": meta.get("status") if meta.get("status") in {"current", "superseded", "draft"} else "current",
                "sha": sf.repo.get("commit_sha") if sf.repo else None, "h": digest,
                "ext": meta.get("doc_id"), "m": json.dumps(doc_meta),
            },
        ).scalar()

        # Embed with a short context header so a bare code block still knows where it lives.
        header = f"{parsed.title} ({sf.rel_path})"
        texts = [f"{header}\n{c.section or ''}\n{c.content}" for c in parsed.chunks]
        vectors = embed_passages(texts) if texts else []
        for i, (c, vec) in enumerate(zip(parsed.chunks, vectors)):
            conn.execute(
                text(
                    """INSERT INTO document_chunks (organization_id, project_id, document_id, chunk_index, section,
                                                    start_line, end_line, page, content, embedding, metadata)
                       VALUES (:o,:p,:d,:i,:sec,:sl,:el,:pg,:c,CAST(:e AS vector),CAST(:m AS JSONB))"""
                ),
                {"o": org_id, "p": project_id, "d": doc_id, "i": i, "sec": c.section, "sl": c.start_line,
                 "el": c.end_line, "pg": c.page, "c": f"{header}\n{c.content}", "e": to_pgvector(vec),
                 "m": json.dumps(c.metadata)},
            )
        report.indexed.append(sf.rel_path)
        report.chunks += len(parsed.chunks)
        if checkpoint and len(report.indexed) % 200 == 0:
            checkpoint(report)

    _ingest_cards(conn, data_dir, org_id, projects, seen_paths, report)

    # Files that disappeared from disk: keep the row for audit, never serve it.
    gone = conn.execute(
        text("SELECT path FROM documents WHERE organization_id=:o AND status<>'deleted' AND NOT (path = ANY(:seen))"),
        {"o": org_id, "seen": list(seen_paths)},
    ).scalars().all()
    if gone:
        conn.execute(
            text("UPDATE documents SET status='deleted' WHERE organization_id=:o AND path = ANY(:g)"),
            {"o": org_id, "g": list(gone)},
        )
        report.marked_deleted.extend(gone)

    _link_supersedes(conn, org_id)
    conn.execute(
        text("UPDATE knowledge_sources SET status='indexed', last_indexed_at=NOW() WHERE organization_id=:o AND status='indexing'"),
        {"o": org_id},
    )
    return report


def _link_supersedes(conn: Connection, org_id: str) -> None:
    """Resolve front-matter `supersedes: <doc_id>` into documents.supersedes_id."""
    conn.execute(
        text(
            """UPDATE documents d SET supersedes_id = old.id
               FROM documents old
               WHERE d.organization_id = :o AND old.organization_id = :o
                 AND old.external_id = d.metadata->>'supersedes' AND old.status <> 'deleted'"""
        ),
        {"o": org_id},
    )


# --------------------------------------------------------------------------- system cards (Phase D)

CARD_PATH = ".knowledge/system-card.json"


def _ingest_cards(conn: Connection, data_dir: Path, org_id: str, projects: dict[str, str], seen_paths: set[str],
                  report: IngestReport) -> None:
    """Index each repository's system card as one document with a chunk per section.

    The card's evidence is verified against the files on disk at every run, and its state (current, stale or
    broken) is stored on the document and written into every chunk, so the agent knows how far to trust it.
    An invalid card is reported and not indexed."""
    from pydantic import ValidationError

    from knowledge.indexing import card_chunks, card_hash, card_state
    from knowledge.system_card import SystemCard

    manifest = json.loads((data_dir / "github_repos" / "manifest.json").read_text())
    for repo in manifest.get("repositories", []):
        repo_dir = data_dir / repo["local_path"]
        path = repo_dir / CARD_PATH
        if not path.is_file():
            continue
        rel = f"{repo['local_path']}/{CARD_PATH}"
        raw = path.read_text()
        try:
            card = SystemCard.model_validate_json(raw)
        except ValidationError as exc:
            report.cards[rel] = f"invalid: {exc.error_count()} problems"
            log.warning("system card %s is invalid, not indexed: %s", rel, exc)
            continue
        seen_paths.add(rel)
        state = card_state(card, [repo_dir, data_dir])
        report.cards[rel] = state["state"]
        digest = card_hash(raw, state)
        if conn.execute(text("SELECT 1 FROM documents WHERE organization_id=:o AND path=:p AND content_hash=:h "
                             "AND status<>'deleted'"), {"o": org_id, "p": rel, "h": digest}).scalar():
            report.unchanged.append(rel)
            continue
        project_id = projects.get(repo["project_id"])
        if project_id is None:
            raise ValueError(f"{rel}: unknown project {repo['project_id']}")
        _drop_previous_versions(conn, org_id, rel)
        meta = {"evidence_type": "system_card", "card_state": state["state"], "card_status": card.source.status,
                "card_problems": state["problems"][:20], "card_generated_at": card.source.generated_at,
                "repo": repo["name"], "repo_url": repo.get("repo_url"), "card": json.loads(raw)}
        doc_id = conn.execute(
            text("""INSERT INTO documents (organization_id, project_id, source_id, repository_id, doc_type, title, path,
                                          owner, classification, status, commit_sha, content_hash, metadata)
                    VALUES (:o,:p,:s,NULL,'system_card',:t,:path,:owner,'internal','current',:sha,:h,CAST(:m AS JSONB))
                    RETURNING id"""),
            {"o": org_id, "p": project_id, "s": _source_id(conn, org_id, "github", f"{repo['name']} system card"),
             "t": f"{card.system.name} system card", "path": rel, "owner": card.system.owner,
             "sha": card.source.commit_sha, "h": digest, "m": json.dumps(meta)},
        ).scalar()
        chunks = card_chunks(card, repo["local_path"], [repo_dir, data_dir], state["state"])
        vectors = embed_passages([t for _, t in chunks])
        for i, ((section, body), vec) in enumerate(zip(chunks, vectors, strict=True)):
            conn.execute(
                text("""INSERT INTO document_chunks (organization_id, project_id, document_id, chunk_index, section,
                                                     content, embedding, metadata)
                        VALUES (:o,:p,:d,:i,:sec,:c,CAST(:e AS vector),'{}')"""),
                {"o": org_id, "p": project_id, "d": doc_id, "i": i, "sec": section, "c": body, "e": to_pgvector(vec)},
            )
        report.indexed.append(rel)
        report.chunks += len(chunks)
