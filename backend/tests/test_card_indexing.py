"""Phase D: a system card becomes searchable sections, and its state says how far to trust it."""

import shutil
from pathlib import Path

from knowledge.indexing import card_chunks, card_hash, card_state
from knowledge.system_card import load_card

DATA = Path(__file__).resolve().parents[2] / "data"
REPO = DATA / "github_repos" / "notification-service"
CARD = REPO / ".knowledge" / "system-card.json"


def _copy_repo(tmp_path: Path) -> Path:
    dst = tmp_path / "notification-service"
    shutil.copytree(REPO, dst, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", ".env"))
    return dst


def test_reference_card_is_current():
    assert card_state(load_card(CARD), [REPO, DATA])["state"] == "current"


def test_editing_cited_code_makes_the_card_stale(tmp_path):
    repo = _copy_repo(tmp_path)
    f = repo / "src" / "notifications" / "worker.py"
    f.write_text(f.read_text() + "\n# a later change\n")
    state = card_state(load_card(repo / ".knowledge" / "system-card.json"), [repo, DATA])
    assert state["state"] == "stale" and not state["problems"]


def test_code_that_moved_makes_the_card_broken(tmp_path):
    repo = _copy_repo(tmp_path)
    f = repo / "src" / "notifications" / "retry.py"
    f.write_text(f.read_text().replace("MAX_RETRIES = 5", "MAX_ATTEMPTS = 6"))
    state = card_state(load_card(repo / ".knowledge" / "system-card.json"), [repo, DATA])
    assert state["state"] == "broken" and any("MAX_RETRIES = 5" in p for p in state["problems"])


def test_chunks_carry_state_sources_and_data_relative_paths():
    card = load_card(CARD)
    chunks = dict(card_chunks(card, "github_repos/notification-service", [REPO, DATA], "current"))
    assert "Decision: Redis for the retry queue (ADR-001)" in chunks
    redis = chunks["Decision: Redis for the retry queue (ADR-001)"]
    assert "Card state: current" in redis and "Review status: draft" in redis
    assert "[doc: project_documents/project_a/adr-001-redis-retry-queue.md:37-39]" in redis
    assert "github_repos/notification-service/src/notifications/retry.py:41" in redis
    assert "NOT RECORDED" in chunks["Decision: Remove the push notification module (v2.0.0)"]
    assert any(k.startswith("Docs vs code:") for k in chunks)


def test_hash_changes_with_state():
    raw = CARD.read_text()
    a = card_hash(raw, {"state": "current", "digest_now": "x"})
    assert a != card_hash(raw, {"state": "stale", "digest_now": "y"})
