"""In-memory retriever over data/: no Docker, no Postgres, no embedding model.

It reads the same files the Postgres indexer reads (same discovery, secret filter and parsers), keeps the
chunks in memory and ranks them with BM25 keyword scoring. It applies the same access rule as the Postgres
retriever: a user only gets chunks from policies they may read and projects they belong to. Superseded
versions are ranked down unless the question is about history. System cards are searched as their own
scope, as in Postgres.

What it does not do: vector (meaning-based) search, so a question worded very differently from the
documents finds less. It exists so the agent, the CLI and the golden-set eval run on a laptop with nothing
installed but Python (see README, "Quick start without Docker").
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from agent.capabilities import (
    affirmative_text,
    detect_capabilities,
    normalize_capabilities,
)
from agent.state import AccessScope

TOKEN = re.compile(r"[a-z0-9_]+")
STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "it", "for", "on", "what", "how", "do", "does",
        "we", "our", "i", "can", "be", "are", "with", "this", "that", "which", "as", "at", "by", "from", "was"}
HISTORY = re.compile(r"\b(previous|old|older|earlier|before|changed?|history|superseded|v1|versions?)\b", re.IGNORECASE)
MAX_CHUNKS_PER_DOC = 2


def _tokens(text: str) -> list[str]:
    out = []
    for t in TOKEN.findall(text.lower()):
        if t in STOP or len(t) < 2:
            continue
        out.append(t)
        if "_" in t:
            out += [p for p in t.split("_") if len(p) > 1]
    return out


class LocalRetriever:
    def __init__(self, data_dir: Path | None = None):
        from app.core.config import get_settings

        self.data_dir = Path(data_dir or get_settings().data_dir)
        self.chunks: list[dict] = []
        self._load()

    # ------------------------------------------------------------------ indexing (in memory)

    def _load(self) -> None:
        import json

        from ingestion.parsers import (
            CODE_SUFFIXES,
            SUPPORTED_SUFFIXES,
            classify_doc_type,
            contains_secret,
            evidence_type_for,
            is_secret_file,
            parse_file,
        )
        from ingestion.pipeline import discover

        for sf in discover(self.data_dir):
            suffix = sf.abs_path.suffix.lower()
            if is_secret_file(sf.abs_path) or suffix not in SUPPORTED_SUFFIXES or suffix in {".pdf", ".docx"}:
                continue
            if sf.repo and sf.repo.get("excluded"):
                continue
            text = sf.abs_path.read_text(errors="replace")
            if contains_secret(text, code=suffix in CODE_SUFFIXES):
                continue
            parsed = parse_file(sf.abs_path, text)
            doc_type = classify_doc_type(sf.rel_path)
            meta = parsed.meta
            scope = ("policy" if doc_type == "policy" else "code" if sf.repo else "project_docs")
            for c in parsed.chunks:
                self._add(scope, sf.project_slug, parsed.title, sf.rel_path, doc_type, evidence_type_for(doc_type),
                          c.content, c.section, c.start_line, c.end_line, meta)
        self._load_cards(json.loads((self.data_dir / "github_repos" / "manifest.json").read_text()))
        df: Counter = Counter()
        for ch in self.chunks:
            df.update(set(ch["_tokens"]))
        n = len(self.chunks) or 1
        self._idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self._avg = sum(len(ch["_tokens"]) for ch in self.chunks) / n

    def _load_cards(self, manifest: dict) -> None:
        from knowledge.indexing import card_chunks, card_state
        from knowledge.system_card import load_card

        for repo in manifest.get("repositories", []):
            repo_dir = self.data_dir / repo["local_path"]
            path = repo_dir / ".knowledge" / "system-card.json"
            if not path.is_file():
                continue
            try:
                card = load_card(path)
            except ValueError:
                continue
            state = card_state(card, [repo_dir, self.data_dir])["state"]
            rel = f"{repo['local_path']}/.knowledge/system-card.json"
            for section, body in card_chunks(card, repo["local_path"], [repo_dir, self.data_dir], state):
                self._add("cards", repo["project_id"], f"{card.system.name} system card", rel, "system_card",
                          "system_card", body, section, None, None,
                          {"card_state": state, "card_status": card.source.status})

    def _add(self, scope, project, title, path, doc_type, evidence_type, content, section, start, end, meta) -> None:
        header = f"{title} ({path})"
        self.chunks.append({
            "scope": scope, "project": project, "content": f"{header}\n{content}",
            "_tokens": _tokens(f"{title} {path} {section or ''} {content}"),
            "citation": {k: v for k, v in {
                "source_type": {"policy": "policy", "code": "code", "test": "test", "readme": "readme",
                                "release_notes": "release_notes", "system_card": "system_card"}.get(doc_type,
                                                                                                    "project_document"),
                "doc_type": doc_type, "evidence_type": evidence_type, "title": title, "path": path,
                "project": project, "section": section,
                "lines": f"{start}-{end}" if start else None,
                "version": str(meta.get("version")) if meta.get("version") else None,
                "effective_date": str(meta.get("effective_date")) if meta.get("effective_date") else None,
                "status": meta.get("status") if meta.get("status") in {"current", "superseded", "draft"} else "current",
                "superseded_by": meta.get("superseded_by"),
                "card_state": meta.get("card_state"), "card_status": meta.get("card_status"),
                "chunk_id": f"local-{len(self.chunks)}",
            }.items() if v is not None},
        })

    # ------------------------------------------------------------------ search

    def _allowed(self, access: AccessScope, projects: list[str] | None) -> set[str]:
        allowed = set(access["project_ids"])
        return allowed & set(projects) if projects else allowed

    def _search(self, scope: str, query: str, pids: set[str] | None, k: int) -> list[dict]:
        q = _tokens(query)
        if not q:
            return []
        history = bool(HISTORY.search(query))
        scored = []
        for ch in self.chunks:
            if ch["scope"] != scope or (pids is not None and ch["project"] not in pids):
                continue
            tf = Counter(ch["_tokens"])
            length = len(ch["_tokens"]) or 1
            score = sum(self._idf.get(t, 0) * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * length / self._avg))
                        for t in set(q) if t in tf)
            if score <= 0:
                continue
            if ch["citation"].get("status") == "superseded" and not history:
                score *= 0.5
            scored.append((score, ch))
        scored.sort(key=lambda x: -x[0])
        per_doc: dict[str, int] = defaultdict(int)
        out = []
        for score, ch in scored:
            path = ch["citation"]["path"]
            if per_doc[path] >= MAX_CHUNKS_PER_DOC:
                continue
            per_doc[path] += 1
            out.append({"content": ch["content"], "score": round(score, 3), "citation": dict(ch["citation"])})
            if len(out) >= k:
                break
        return out

    def search_policies(self, query: str, access: AccessScope, k: int = 6) -> list[dict]:
        return self._search("policy", query, None, k) if access["can_read_policies"] else []

    def search_project_docs(self, query, access, projects=None, k=8):
        pids = self._allowed(access, projects)
        return self._search("project_docs", query, pids, k) if pids else []

    def search_cards(self, query, access, projects=None, k=4):
        pids = self._allowed(access, projects)
        return self._search("cards", query, pids, k) if pids else []

    def search_code(self, query, access, projects=None, k=8):
        pids = self._allowed(access, projects)
        return self._search("code", query, pids, k) if pids else []

    def read_files(self, paths: list[str], access: AccessScope, max_chunks_per_file: int = 2) -> list[dict]:
        pids = set(access["project_ids"])
        out, per = [], defaultdict(int)
        for ch in self.chunks:
            path = ch["citation"]["path"]
            if path in paths and ch["project"] in pids and ch["scope"] != "cards" and per[path] < max_chunks_per_file:
                per[path] += 1
                out.append({"content": ch["content"], "score": 0.0, "citation": dict(ch["citation"])})
        return out

    # ------------------------------------------------------------------ features (no LLM catalog offline)

    def find_features(self, capabilities, access, exclude_project=None, query=None, terms=None):
        """One feature per implementation file, with the capabilities its code shows (rule-based, like the
        Postgres catalog's no-LLM fallback). Tests that name the file count as test evidence."""
        caps = set(normalize_capabilities(capabilities or []))
        rows = []
        for f in _code_files(self):
            if f["project"] not in access["project_ids"] or f["project"] == exclude_project:
                continue
            if caps and not (caps & set(f["capabilities"])):
                continue
            for ev in f["evidence"]:
                rows.append({"feature_id": f["name"], "project": f["project"], "name": f["name"],
                             "description": f"Module {f['path']}", "capabilities": f["capabilities"],
                             "implementation_status": f["status"], "similarity": 0.0, "tech_stack": [],
                             "record": f["record"], "citation": ev})
        return rows


def _code_files(r: LocalRetriever) -> list[dict]:
    if hasattr(r, "_features"):
        return r._features
    by_path: dict[str, list[dict]] = defaultdict(list)
    for ch in r.chunks:
        if ch["scope"] == "code":
            by_path[ch["citation"]["path"]].append(ch)
    tests = [p for p, chs in by_path.items() if chs[0]["citation"]["evidence_type"] == "test"]
    feats = []
    for path, chs in sorted(by_path.items()):
        first = chs[0]["citation"]
        if first["evidence_type"] != "implementation":
            continue
        body = "\n".join(c["content"] for c in chs)
        caps = sorted(detect_capabilities(affirmative_text(body)))
        if not caps:
            continue
        stem = path.rsplit("/", 1)[-1].split(".")[0]
        tested = [t for t in tests if stem in t.rsplit("/", 1)[-1] and by_path[t][0]["project"] == chs[0]["project"]]
        evidence = [dict(first), *(dict(by_path[t][0]["citation"]) for t in tested)]
        definition = next((c for c in chs if c["citation"].get("section") not in (None, "module")), chs[0])
        loc = dict(definition["citation"])
        feats.append({
            "name": stem.replace("_", " ").title(), "project": chs[0]["project"], "path": path, "capabilities": caps,
            "status": "tests_found" if tested else "implementation_found", "evidence": evidence,
            "record": {"name": stem.replace("_", " ").title(), "unit": "module", "reuse_type": "import",
                       "usage": loc.get("section"), "dependencies": [], "owner": chs[0]["project"],
                       "status": "tests_found" if tested else "implementation_found", "capabilities": caps,
                       "similarity": 0.0, "location": {**loc, "source_type": "code"}},
        })
    r._features = feats
    return feats
