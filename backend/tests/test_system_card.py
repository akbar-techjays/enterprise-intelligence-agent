"""System card format (Phase A): schema rules, evidence verification, freshness and rendering."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from knowledge.system_card import (
    Claim,
    SystemCard,
    coverage,
    files_digest,
    load_card,
    render_markdown,
    verify_card,
)

DATA = Path(__file__).resolve().parents[2] / "data"  # not get_settings(): it is cached, and graph tests change env first
REPO = DATA / "github_repos" / "notification-service"
CARD = REPO / ".knowledge" / "system-card.json"
ROOTS = [REPO, DATA]


def test_reference_card_is_valid_and_every_span_checks_out():
    card = load_card(CARD)
    assert verify_card(card, ROOTS) == []
    assert len(card.evidence()) > 50


def test_reference_card_does_not_invent_developer_answers():
    cov = coverage(load_card(CARD))
    assert cov["developer"] == 0  # no interview has happened yet; gaps are marked not_recorded
    assert cov["not_recorded"] > 0


def test_code_and_doc_claims_need_evidence_and_developer_claims_need_a_name():
    with pytest.raises(ValidationError):
        Claim(text="Uses Redis", source="code")
    with pytest.raises(ValidationError):
        Claim(text="We chose Redis because ops knew it", source="developer")
    assert Claim(text="", source="not_recorded")


def test_wrong_quote_or_lines_are_reported(tmp_path: Path):
    data = json.loads(CARD.read_text())
    data["limits"][0]["evidence"][0]["quote"] = "persists to Cassandra"
    data["limits"][1]["evidence"][0]["lines"] = "900-910"
    problems = verify_card(SystemCard.model_validate(data), ROOTS)
    assert any("quote not found" in p for p in problems)
    assert any("out of range" in p for p in problems)


def test_files_digest_changes_when_cited_code_changes(tmp_path: Path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "a.py").write_text("MAX_RETRIES = 5\n")
    data = json.loads(CARD.read_text())
    data["limits"] = [{"text": "five retries", "source": "code",
                       "evidence": [{"path": "src/a.py", "lines": "1", "quote": "MAX_RETRIES = 5"}]}]
    card = SystemCard.model_validate(data)
    before = files_digest(card, [repo, DATA])
    (repo / "src" / "a.py").write_text("MAX_RETRIES = 7\n")
    assert files_digest(card, [repo, DATA]) != before


def test_markdown_shows_sources_diagrams_drift_and_open_questions():
    md = render_markdown(load_card(CARD))
    for part in ("## Diagrams", "```mermaid", "## Key decisions", "## Where the docs and the code disagree",
                 "## Open questions for the team", "[code: `src/notifications/retry.py:15`]", "_Not recorded._"):
        assert part in md


def test_rendered_markdown_is_up_to_date():
    md = CARD.with_name("system-card.md")
    assert md.read_text() == render_markdown(load_card(CARD)), "run: python -m knowledge render CARD --root ..."
