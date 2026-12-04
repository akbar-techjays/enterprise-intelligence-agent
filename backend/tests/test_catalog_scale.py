"""Catalog on large repos: batching by directory, per-repo tags, and no feature without a verified location."""

from agent.capabilities import code_mentions, tag_words
from ingestion.features import ExtractedFeature, catalog_batches, verified_tags


def _file(body="x" * 700, repo=True, etype="implementation"):
    return {"body": body, "repository_id": "r" if repo else None, "evidence_type": etype, "doc_type": "code"}


def test_small_project_is_one_batch_with_docs():
    files = {"repo/a.py": _file(), "repo/b.py": _file(), "docs/prd.md": _file(repo=False, etype="documentation")}
    assert catalog_batches(files) == [sorted(files)]


def test_large_project_is_split_by_directory_and_packed():
    files = {f"repo/src/{mod}/f{i}.py": _file() for mod in ("slack", "pagerduty", "jira") for i in range(30)}
    files["docs/prd.md"] = _file(repo=False, etype="documentation")
    files["repo/src/slack/junk.py"] = {**_file(), "junk": "generated code"}
    batches = catalog_batches(files, budget=30 * 900)
    flat = [p for b in batches for p in b]
    assert sorted(flat) == sorted(p for p in files if p.startswith("repo/") and "junk" not in p)  # each once, no docs/junk
    assert len(batches) == 3
    for b in batches:  # a directory that fits stays together
        assert len({p.split("/")[2] for p in b}) == 1


def test_flat_directory_bigger_than_a_batch_is_cut():
    files = {f"repo/f{i:03}.py": _file() for i in range(100)}
    batches = catalog_batches(files, budget=10 * 900)
    assert len(batches) == 10 and sum(map(len, batches)) == 100


def test_tags_are_kept_only_when_the_code_says_them():
    assert tag_words(["Slack notifications", "PagerDuty paging", "the api"]) == {"slack", "pagerduty", "paging"}
    assert code_mentions("slack", "client = SlackClient()") and code_mentions("pagerduty", "dispatch_pagerduty")
    assert not code_mentions("duty", "pagerduty")
    files = {"repo/slack.py": _file("from slack_sdk import WebClient\ndef post_message(): ...")}
    feat = ExtractedFeature(name="Slack", description="", category="", capabilities=[], tech_stack=[],
                            evidence_paths=["repo/slack.py"], tags=["slack", "jira", "integration"])
    assert verified_tags(feat, files, ["repo/slack.py"]) == ["slack"]  # jira not in code, integration generic
