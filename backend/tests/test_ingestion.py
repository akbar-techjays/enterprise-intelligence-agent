"""Offline unit tests for parsing, chunking, secret exclusion and capability evidence."""

from pathlib import Path

from agent.capabilities import (
    affirmative_text,
    detect_capabilities,
    normalize_capabilities,
)
from app.core.config import get_settings
from ingestion.features import (
    _fallback,
    checked_reuse_type,
    related_docs,
    resolve_location,
    routes_in,
    uncovered_routes,
    unit_of,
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
    # Real-repo false positives (Netflix Dispatch stress test): variables, numbers and placeholders are not secrets.
    assert not contains_secret("        password=password,", code=True)
    assert not contains_secret("default_max_tokens = 128000", code=True)
    assert not contains_secret('WebClient(token="your_slack_bot_token")', code=True)
    assert contains_secret('API_KEY = "sk9f8a7d6s5a4d3f2g1h0j"', code=True)
    assert contains_secret('stripe_secret: "sk_live_51Hx2abcdefGHIJ"')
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
    # Outbound calls through an HTTP client are not routes this service serves.
    client = 'resp = self._client.post("/messages", json=payload)\nhttpx.get("/status")\naxios.post("/sms", body)'
    assert routes_in(client) == []
    assert resolve_location([{"section": "send", "start_line": 1, "end_line": 9, "content": client}], "POST /messages") == (None, None)


def test_indexignore_keeps_real_company_pdfs_out():
    from ingestion.pipeline import discover

    data = Path(get_settings().data_dir)
    assert "policies/*.pdf" in (data / ".indexignore").read_text()
    assert not [f.rel_path for f in discover(data) if f.rel_path.startswith("policies/") and f.rel_path.endswith(".pdf")]


# --------------------------------------------------------------------------- unit of reuse (decision 1)


def test_unit_comes_from_the_verified_location():
    assert unit_of("route") == "endpoint"
    assert unit_of("symbol") == "module"
    assert unit_of(None) is None  # no verified location, no unit
    assert checked_reuse_type("call_service", "symbol") is None  # whole-service reuse is phase 2


def _file(path, body, evidence_type="implementation", sections=(), repo="r1"):
    return {"path": path, "body": body, "evidence_type": evidence_type, "sections": list(sections),
            "repository_id": repo, "doc_type": "code"}


API = '@app.post("/v1/notifications")\ndef send(): ...\n@app.get("/v1/notifications/{message_id}")\ndef status(): ...'


def test_routes_without_an_endpoint_feature_are_reported():
    files = {"src/api.py": _file("src/api.py", API), "README.md": _file("README.md", '@app.post("/x")', "documentation")}
    assert uncovered_routes(files, {("src/api.py", "post  /v1/notifications")}) == [
        "src/api.py: GET /v1/notifications/{message_id}"]  # docs are never counted as routes


def test_fallback_builds_endpoints_and_modules():
    files = {
        "src/api.py": _file("src/api.py", API, sections=["send", "status"]),
        "src/retry.py": _file("src/retry.py", "def _jitter(): ...\ndef schedule_retry(r, job): ...",
                              sections=["module", "_jitter", "schedule_retry"]),
        "tests/test_retry.py": _file("tests/test_retry.py", "def test_backoff(): ...", "test"),
        "docs/prd.md": _file("docs/prd.md", "# PRD", "documentation", repo=None),
    }
    feats = {f.name: f for f in _fallback(files)}
    assert set(feats) == {"POST /v1/notifications", "GET /v1/notifications/{message_id}", "Retry"}
    assert feats["POST /v1/notifications"].reuse_type == "call_endpoint"
    assert feats["Retry"].entry_symbol == "schedule_retry"  # first public definition, not _jitter
    assert feats["Retry"].evidence_paths == ["src/retry.py", "tests/test_retry.py", "docs/prd.md"]


def test_design_docs_attach_by_capability_not_requirements():
    files = {
        "src/retry.py": _file("src/retry.py", "def schedule_retry(): ..."),
        "docs/adr-001.md": _file("docs/adr-001.md", "We retry failed sends with exponential backoff.", "decision", repo=None)
        | {"doc_type": "adr"},
        "docs/prd.md": _file("docs/prd.md", "Users get an SMS when the order ships.", "documentation", repo=None)
        | {"doc_type": "prd"},
        "docs/need.md": _file("docs/need.md", "We need retry for order emails.", "documentation", repo=None)
        | {"doc_type": "requirement"},
    }
    assert related_docs(files, ["retry"], ["src/retry.py"]) == ["docs/adr-001.md"]
    assert related_docs(files, [], ["src/retry.py"]) == []  # no verified capability, nothing to attach


# --------------------------------------------------------------------------- junk filter (decision 3)


def test_junk_files_are_named_with_a_reason():
    from ingestion.junk import junk_file

    assert junk_file("repo/src/generated/orders-client.ts", "export class OrdersApiClient {}") == "generated code"
    assert junk_file("repo/src/client.ts", "x (repo/src/client.ts)\n// Code generated by openapi-generator. DO NOT EDIT.") == "generated code"
    assert junk_file("repo/tests/conftest.py", "import pytest") == "test setup"
    assert junk_file("repo/scripts/seed_templates.py", "def main(): ...") == "one-off script"
    assert junk_file("repo/src/pkg/__init__.py", '"""Package."""\n__version__ = "2.1.0"') == "boilerplate"
    assert junk_file("repo/src/index.ts", 'export * from "./auth/jwt.js";') == "boilerplate"
    # Real code and real tests are not junk.
    assert junk_file("repo/src/pkg/__init__.py", "def create_app():\n    ...") is None
    assert junk_file("repo/src/notifications/retry.py", "def schedule_retry(r, job): ...") is None
    assert junk_file("repo/tests/test_retry.py", "def test_backoff(): ...") is None


def test_small_wrappers_are_not_features():
    from ingestion.junk import tiny_definition

    wrapper = ('notify.py (repo/src/mailer/notify.py)\ndef notify_manager(email, text):\n'
               '    """Tell the manager."""\n    return send_email(email, "HR update", text)')
    assert tiny_definition(wrapper)
    real = "def schedule_retry(r, job):\n    a = job['attempt']\n    if a >= 5:\n        dead(job)\n        return False\n    return True"
    assert not tiny_definition(real)


def test_project_internals_are_not_dependencies():
    corpus = ("import redis\nfrom src.mailer.smtp_sender import send_email\n"
              "export interface PaymentGateway { charge(): void }\nconst k = process.env.SMTP_HOST")
    paths = ["repo/src/mailer/smtp_sender.py", "repo/src/checkout/checkout.ts"]
    assert verified_dependencies(["redis", "src.mailer.smtp_sender", "PaymentGateway", "SMTP_HOST"], corpus, paths) == [
        "redis", "SMTP_HOST"]
