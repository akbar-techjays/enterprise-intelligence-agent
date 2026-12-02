"""Junk filter for the feature catalog (week-1 decision 3).

Some code is indexed and searchable but is never a reusable feature:
  - generated code (a "do not edit" header, or a generated/dist/build/vendor folder)
  - test setup (conftest, fixtures, test config). Real tests stay: they are evidence.
  - one-off scripts (scripts/, bin/, tools/, setup.py, manage.py)
  - boilerplate (package entry files with no definitions of their own: __init__.py, index.ts)
  - small wrappers: a module whose entry point is under MIN_LINES non-blank lines of code
Every rule is a path or text check, so the reason for each exclusion can be shown.
Secret files are refused earlier, at indexing.
"""

from __future__ import annotations

import re

MIN_LINES = 5

GENERATED_HEADER = re.compile(r"(code generated|do not edit|@generated|auto-?generated)", re.IGNORECASE)
GENERATED_PATH = re.compile(r"(^|/)(generated|__generated__|gen|dist|build|vendor|node_modules)/|_pb2\.py$|\.generated\.|\.min\.js$")
TEST_SETUP_PATH = re.compile(
    r"(^|/)(conftest\.py|setup_?tests?\.[jt]sx?|(jest|vitest|playwright)\.config\.[cm]?[jt]s|pytest\.ini)$"
    r"|(^|/)(fixtures|__fixtures__|testutils|test_helpers)/"
)
SCRIPT_PATH = re.compile(r"(^|/)(scripts|bin|tools)/|(^|/)(setup|manage)\.py$")
ENTRY_FILE = re.compile(r"(^|/)(__init__\.py|index\.[jt]sx?)$")
DEFINES = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|interface|type|const|let)\s+\w", re.MULTILINE)
COMMENT = re.compile(r"^\s*(#|//|/\*|\*|\"\"\"|''')")
PATH_HEADER = re.compile(r"^\S+ \([^)]+\)$")  # "retry.py (github_repos/.../retry.py)", added to every chunk


def junk_file(path: str, body: str) -> str | None:
    """Why a file can never be a feature's entry point or evidence, or None if it can."""
    if GENERATED_PATH.search(path) or GENERATED_HEADER.search("\n".join(body.splitlines()[:5])):
        return "generated code"
    if TEST_SETUP_PATH.search(path):
        return "test setup"
    if SCRIPT_PATH.search(path):
        return "one-off script"
    if ENTRY_FILE.search(path) and not DEFINES.search(body):
        return "boilerplate"
    return None


def code_lines(content: str) -> int:
    """Non-blank lines that are not comments, docstring delimiters or the chunk's path header."""
    lines = content.splitlines()
    if lines and PATH_HEADER.match(lines[0]):
        lines = lines[1:]
    return sum(1 for line in lines if line.strip() and not COMMENT.match(line))


def tiny_definition(content: str) -> bool:
    """A definition too small to be worth reusing on its own (a wrapper around something else)."""
    return code_lines(content) < MIN_LINES
