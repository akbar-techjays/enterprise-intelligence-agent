"""Integration tests against the indexed Postgres. Skipped when the DB or index is absent.

Prepare: docker compose up -d && uv run python -m ingestion --no-llm
"""

import pytest

from app.core.auth import DEV_USERS
from app.core.db import get_engine, index_ready

pytestmark = pytest.mark.skipif(not index_ready(), reason="Postgres index not available")

ENGINEER = DEV_USERS["engineer@northwind.example"]
HR_DEV = DEV_USERS["hr.dev@northwind.example"]
EMPLOYEE = DEV_USERS["employee@northwind.example"]


@pytest.fixture(scope="module")
def retriever():
    from agent.tools.pg_retriever import PgRetriever

    return PgRetriever(get_engine())


def test_current_policy_outranks_superseded(retriever):
    hits = retriever.search_policies("How many days per week can I work from home?", ENGINEER)
    assert hits[0]["citation"]["path"] == "policies/work_from_home_policy_v2.md"
    v1 = [h for h in hits if h["citation"]["path"].endswith("_v1.md")]
    assert all(h["citation"]["status"] == "superseded" for h in v1)


def test_code_hits_carry_repo_commit_and_lines(retriever):
    hit = retriever.search_code("exponential backoff max retries", ENGINEER)[0]
    c = hit["citation"]
    assert c["path"].startswith("github_repos/notification-service/")
    assert c["commit_sha"] and c["lines"] and c["repo_url"]


def test_access_is_enforced_in_sql(retriever):
    paths = [h["citation"]["path"] for h in retriever.search_code("retry implementation notification-service", HR_DEV)]
    paths += [h["citation"]["path"] for h in retriever.search_project_docs("retry queue redis", HR_DEV)]
    assert paths and all("hr-portal" in p or "project_c" in p for p in paths)
    assert retriever.search_code("retry", EMPLOYEE) == []
    assert retriever.search_project_docs("retry", HR_DEV, projects=["project-a"]) == []


def test_secrets_and_deleted_files_never_returned(retriever):
    paths = {h["citation"]["path"] for h in retriever.search_code("FAKE_SECRET do-not-index push.py", ENGINEER, k=20)}
    assert "github_repos/notification-service/.env" not in paths
    assert not any(p.endswith("push.py") for p in paths)


def test_feature_catalog_does_not_credit_readme_claims(retriever):
    feats = retriever.find_features(["retry"], ENGINEER)
    assert {f["project"] for f in feats} == {"project-a"}  # hr-portal README says "reliable", code has no retry


def test_graph_end_to_end_with_pg(retriever):
    from agent.graph import build_graph

    out = build_graph(retriever).invoke({
        "query": "Build a notification service with email, SMS, retry handling and delivery tracking",
        "access": ENGINEER, "requested_project": "project-b", "trace": []})
    top = out["recommendation"]["candidates"][0]
    assert top["project"] == "project-a" and top["evidence_status"] in {"implementation_found", "tests_found"}


def test_access_scope_comes_from_project_members():
    from app.core.auth import load_access

    assert load_access("hr.dev@northwind.example")["project_ids"] == ["project-c"]
    assert load_access("engineer@northwind.example")["project_ids"] == ["project-a", "project-b", "project-c"]
    assert load_access("employee@northwind.example")["project_ids"] == []
    assert load_access("nobody@northwind.example") is None


def test_chunk_viewer_enforces_access(retriever):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    hit = retriever.search_code("exponential backoff max retries", ENGINEER)[0]
    cid = hit["citation"]["chunk_id"]
    ok = client.get(f"/api/v1/chunks/{cid}", headers={"X-User-Email": "engineer@northwind.example"})
    assert ok.status_code == 200 and "web_url" in ok.json() and not ok.json()["content"].startswith("retry.py (")
    denied = client.get(f"/api/v1/chunks/{cid}", headers={"X-User-Email": "hr.dev@northwind.example"})
    assert denied.status_code == 404
    assert client.get("/api/v1/projects", headers={"X-User-Email": "hr.dev@northwind.example"}).json()[0]["id"] == "project-c"


def test_read_files_respects_access(retriever):
    paths = ["github_repos/notification-service/src/notifications/retry.py", "github_repos/hr-portal/src/mailer/smtp_sender.py"]
    assert {h["citation"]["path"] for h in retriever.read_files(paths, ENGINEER)} == set(paths)
    assert {h["citation"]["path"] for h in retriever.read_files(paths, HR_DEV)} == {paths[1]}
    assert retriever.read_files(paths, EMPLOYEE) == []
