"""Pull the real GitHub repositories this machine's `gh` login can read, as code only.

  uv run python -m ingestion.github_sync                 # clone new repos, pull the rest, write the manifest
  uv run python -m ingestion.github_sync --only some-owner   # one owner (repeatable)

Repos land in data/real_repos/<owner>/<repo> (shallow, default branch). That folder is git-ignored:
real code never goes into this public repository. The manifest written next to them is read by the
indexer (`python -m ingestion`). Each repo family (name without -fe/-be/-api…) becomes one project,
and every project is granted to the dev user `engineer@techjays.local`.
Policies, HR documents and other non-code material are never pulled.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from sqlalchemy import text

from app.core.auth import ORG_ID
from app.core.config import get_settings

DEV_USER = ("00000000-0000-0000-0000-00000000e0f1", "engineer@techjays.local", "Techjays Engineer")
SKIP = {"akbar-techjays/enterprise-intelligence-agent"}  # this repo: its synthetic data is indexed already


def excluded_owners() -> set[str]:
    """Owners left out on purpose: GITHUB_EXCLUDED_OWNERS in backend/.env (local, so the names are not public)."""
    return {o.strip().lower() for o in get_settings().github_excluded_owners.split(",") if o.strip()}
FAMILY_SUFFIX = re.compile(r"[-_](fe|be|frontend|backend|api|server|web|ui|app)$", re.IGNORECASE)


def real_dir() -> Path:
    return get_settings().data_dir / "real_repos"


def _run(*cmd: str, cwd: Path | None = None) -> str:
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def list_repos() -> list[dict]:
    out = _run("gh", "api", "--paginate", "user/repos?affiliation=owner,collaborator,organization_member&per_page=100",
               "--jq", ".[] | {full_name, archived, fork, size, language, default_branch, html_url, description}")
    repos = [json.loads(line) for line in out.splitlines() if line.strip()]
    return [r for r in repos if not r["archived"] and not r["fork"] and r["size"] > 0 and r["full_name"] not in SKIP
            and r["full_name"].split("/")[0].lower() not in excluded_owners()]


def family(name: str) -> str:
    base = name
    while (stripped := FAMILY_SUFFIX.sub("", base)) != base and stripped:
        base = stripped
    return re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")


def sync(repo: dict) -> dict | None:
    owner, name = repo["full_name"].split("/")
    dest = real_dir() / owner / name
    try:
        if (dest / ".git").exists():
            _run("git", "fetch", "--depth", "1", "origin", repo["default_branch"], cwd=dest)
            _run("git", "reset", "--hard", "FETCH_HEAD", cwd=dest)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            _run("git", "clone", "--quiet", "--depth", "1", "--single-branch", "--branch", repo["default_branch"],
                 f"git@github.com:{repo['full_name']}.git", str(dest))
    except subprocess.CalledProcessError as e:
        print(f"  ✗ {repo['full_name']}: {e.stderr.strip().splitlines()[-1] if e.stderr else e}")
        return None
    sha = _run("git", "rev-parse", "HEAD", cwd=dest)
    date = _run("git", "log", "-1", "--format=%cs", cwd=dest)
    fam = family(name)
    return {
        "name": name, "owner": owner, "project_id": f"gh-{fam}", "project_name": fam.replace("-", " ").title(),
        "project_domain": owner, "description": repo.get("description"),
        "repo_url": repo["html_url"], "default_branch": repo["default_branch"], "commit_sha": sha,
        "language": repo.get("language"), "local_path": f"real_repos/{owner}/{name}", "last_commit_date": date,
        "exclude_from_index": [],
    }


def register(entries: list[dict]) -> None:
    """Projects (one per repo family) and the dev user who can read them all."""
    from app.core.db import get_engine

    projects: dict[str, dict] = {}
    for e in entries:
        p = projects.setdefault(e["project_id"], {"name": e["project_name"], "domain": e["project_domain"], "repos": []})
        p["repos"].append(e["name"])
    uid, email, display = DEV_USER
    with get_engine().begin() as conn:
        conn.execute(text("""INSERT INTO users (id, organization_id, email, display_name, role)
                             VALUES (:id, :o, :e, :d, 'engineer') ON CONFLICT (email) DO NOTHING"""),
                     {"id": uid, "o": ORG_ID, "e": email, "d": display})
        for slug, p in projects.items():
            desc = "GitHub: " + ", ".join(sorted(p["repos"]))
            pid = conn.execute(text("""INSERT INTO projects (organization_id, slug, name, domain, description)
                                       VALUES (:o, :s, :n, :d, :desc)
                                       ON CONFLICT (organization_id, slug) DO UPDATE
                                         SET name = EXCLUDED.name, domain = EXCLUDED.domain, description = EXCLUDED.description
                                       RETURNING id"""),
                               {"o": ORG_ID, "s": slug, "n": p["name"], "d": p["domain"], "desc": desc}).scalar()
            conn.execute(text("""INSERT INTO project_members (project_id, user_id, access) VALUES (:p, :u, 'admin')
                                 ON CONFLICT DO NOTHING"""), {"p": pid, "u": uid})
        # Repos no longer synced (owner excluded, access lost): drop their index rows and project.
        stale = conn.execute(text("SELECT id FROM projects WHERE organization_id = :o AND slug LIKE 'gh-%' "
                                  "AND NOT (slug = ANY(:keep))"), {"o": ORG_ID, "keep": list(projects)}).scalars().all()
        if stale:
            ids = {"ids": list(stale)}
            conn.execute(text("DELETE FROM document_chunks WHERE project_id = ANY(:ids)"), ids)
            conn.execute(text("DELETE FROM feature_evidence WHERE document_id IN "
                              "(SELECT id FROM documents WHERE project_id = ANY(:ids))"), ids)
            conn.execute(text("UPDATE documents SET supersedes_id = NULL WHERE supersedes_id IN "
                              "(SELECT id FROM documents WHERE project_id = ANY(:ids))"), ids)
            conn.execute(text("DELETE FROM documents WHERE project_id = ANY(:ids)"), ids)
            conn.execute(text("DELETE FROM repositories WHERE project_id = ANY(:ids)"), ids)
            conn.execute(text("DELETE FROM projects WHERE id = ANY(:ids)"), ids)
    print(f"projects: {len(projects)} (all readable by {email}); removed {len(stale)} old projects")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", action="append", help="owner or owner/repo to sync (repeatable)")
    args = ap.parse_args()
    repos = list_repos()
    if args.only:
        repos = [r for r in repos if any(r["full_name"] == o or r["full_name"].startswith(o + "/") for o in args.only)]
    print(f"{len(repos)} repositories")

    manifest_path = real_dir() / "manifest.json"
    old = json.loads(manifest_path.read_text())["repositories"] if manifest_path.exists() else []
    entries = {f"{e['owner']}/{e['name']}": e for e in old if e["owner"].lower() not in excluded_owners()}
    for i, r in enumerate(repos, 1):
        print(f"[{i}/{len(repos)}] {r['full_name']}", flush=True)
        if (e := sync(r)) is not None:
            entries[r["full_name"]] = e
    real_dir().mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps({
        "organization": "techjays",
        "note": "Real repositories, code only. Local and git-ignored; written by ingestion.github_sync.",
        "repositories": sorted(entries.values(), key=lambda e: (e["owner"], e["name"])),
    }, indent=2))
    print(f"manifest: {len(entries)} repos -> {manifest_path}")
    register(list(entries.values()))


if __name__ == "__main__":
    main()
