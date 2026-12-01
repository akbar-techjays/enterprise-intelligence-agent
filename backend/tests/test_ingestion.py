"""Offline unit tests for parsing, chunking, secret exclusion and capability evidence."""

from pathlib import Path

from agent.capabilities import (
    affirmative_text,
    detect_capabilities,
    normalize_capabilities,
)
from app.core.config import get_settings
from ingestion.features import (
    checked_reuse_type,
    resolve_location,
    routes_in,
    verified_dependencies,
)
from ingestion.parsers import (
    chunk_code,
    chunk_markdown,
    classify_doc_type,
    contains_secret,
    evidence_type_for,
    is_secret_file,
    parse_file,
    parse_front_matter,
)
from ingestion.pipeline import discover

DATA = get_settings().data_dir


def test_front_matter_and_sections_keep_file_line_numbers():
    doc = parse_file(DATA / "policies/work_from_home_policy_v2.md")
    assert doc.meta["status"] == "current" and doc.meta["effective_date"] == "2026-03-01"
    lines = (DATA / "policies/work_from_home_policy_v2.md").read_text().splitlines()
    for c in doc.chunks:
        assert c.section and c.start_line and c.end_line >= c.start_line
        # first line of the chunk is the real file line it claims to be
        assert lines[c.start_line - 1].strip() == c.content.splitlines()[0].strip()


def test_superseded_header_is_read():
    meta, _ = parse_front_matter((DATA / "policies/work_from_home_policy_v1.md").read_text())
    assert meta["status"] == "superseded" and meta["superseded_by"] == "POL-WFH-002"


def test_heading_inside_code_fence_is_not_a_section():
    _, chunks = chunk_markdown("# T\n\n```bash\n# not a heading\n```\n## Real\nx")
    assert [c.section for c in chunks] == ["T", "T > Real"]


def test_code_is_split_at_definitions():
    src = "import x\n\nMAX = 5\n\n\ndef a():\n    return 1\n\n\nclass B:\n    pass\n"
    sections = [c.section for c in chunk_code(src, ".py")]
    assert sections[-2:] == ["a", "B"]


def test_secret_files_and_values_are_excluded():
    assert is_secret_file(Path(".env")) and is_secret_file(Path(".env.local"))
    assert not is_secret_file(Path(".env.example"))
    assert contains_secret("FAKE_SECRET=do-not-index")
    assert not contains_secret("MAILPOST_API_KEY=<your-mailpost-api-key>")
    assert not contains_secret("const token = authorization.slice(7);")
    assert not contains_secret('TOKEN = os.getenv("TOKEN")')
    paths = {f.rel_path for f in discover(DATA)}
    assert "github_repos/notification-service/.env" in paths  # discovered, then refused by the pipeline
    env = next(f for f in discover(DATA) if f.rel_path.endswith("notification-service/.env"))
    assert is_secret_file(env.abs_path)


def test_doc_type_drives_evidence_type():
    assert evidence_type_for(classify_doc_type("github_repos/notification-service/src/notifications/retry.py")) == "implementation"
    assert evidence_type_for(classify_doc_type("github_repos/notification-service/tests/test_retry.py")) == "test"
    assert evidence_type_for(classify_doc_type("github_repos/hr-portal/README.md")) == "documentation"
    assert evidence_type_for(classify_doc_type("project_documents/project_a/adr-001-redis-retry-queue.md")) == "decision"


def test_negated_capabilities_are_not_evidence():
    text = (DATA / "github_repos/hr-portal/src/mailer/smtp_sender.py").read_text()
    caps = detect_capabilities(affirmative_text(text))
    assert "email" in caps and "retry" not in caps and "delivery_tracking" not in caps


def test_capability_normalisation():
    assert normalize_capabilities(["SMS", "retries", "delivery tracking", "Email"]) == [
        "delivery_tracking", "email", "retry", "sms"]
    assert "notification" in normalize_capabilities(["notifications"])


def test_every_chunk_line_range_matches_the_file():
    for path in sorted((DATA / "github_repos").rglob("*")):
        if not path.is_file() or path.suffix not in {".py", ".ts", ".md"}:
            continue
        lines = path.read_text().splitlines()
        for c in parse_file(path).chunks:
            body = c.content.splitlines()
            assert lines[c.start_line - 1] == body[0], (path, c.start_line)
            assert lines[c.end_line - 1] == body[-1], (path, c.end_line)


# --------------------------------------------------------------------------- feature record (decision 2)

CHUNKS = [
    {"section": "module", "start_line": 1, "end_line": 22, "content": "import redis\nMAX_RETRIES = 5"},
    {"section": "schedule_retry", "start_line": 33, "end_line": 44,
     "content": "def schedule_retry(r: redis.Redis, job: dict) -> bool:\n    ..."},
    {"section": "send", "start_line": 35, "end_line": 45,
     "content": '@app.post("/v1/notifications", status_code=202)\ndef send(req):\n    ...'},
]


def test_location_resolves_definitions_and_routes():
    chunk, kind = resolve_location(CHUNKS, "schedule_retry")
    assert (chunk["start_line"], chunk["end_line"], kind) == (33, 44, "symbol")
    assert resolve_location(CHUNKS, "retry.schedule_retry(r, job)")[0]["start_line"] == 33
    chunk, kind = resolve_location(CHUNKS, "POST /v1/notifications")
    assert (chunk["start_line"], kind) == (35, "route")


def test_location_never_guessed():
    assert resolve_location(CHUNKS, "send_sms") == (None, None)  # not defined in this file
    assert resolve_location(CHUNKS, "GET /v1/notifications") == (None, None)  # wrong method
    assert resolve_location(CHUNKS, None) == (None, None)


def test_reuse_type_must_match_the_location():
    assert checked_reuse_type("call_endpoint", "route") == "call_endpoint"
    assert checked_reuse_type("call_endpoint", "symbol") is None  # a function is not an endpoint
    assert checked_reuse_type("copy", "symbol") == "copy"
    assert checked_reuse_type("import", "route") is None
    assert checked_reuse_type("copy", None) is None  # no verified location, no reuse claim


def test_dependencies_must_appear_in_code():
    corpus = "import redis\nREDIS_URL = os.getenv('REDIS_URL')\nhttpx.post(...)"
    assert verified_dependencies(["redis>=5.0", "REDIS_URL", "celery", "httpx"], corpus) == ["redis", "REDIS_URL", "httpx"]


def test_routes_listed_for_the_file_index():
    body = '@app.post("/v1/notifications")\n@app.get("/v1/notifications/{message_id}")\nrouter.post(\'/orders\', h)'
    assert routes_in(body) == ["POST /v1/notifications", "GET /v1/notifications/{message_id}", "POST /orders"]


def test_indexignore_keeps_real_company_pdfs_out():
    from ingestion.pipeline import discover

    data = Path(get_settings().data_dir)
    assert "policies/*.pdf" in (data / ".indexignore").read_text()
    assert not [f.rel_path for f in discover(data) if f.rel_path.startswith("policies/") and f.rel_path.endswith(".pdf")]
