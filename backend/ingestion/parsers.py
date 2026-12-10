"""Parsing and chunking: markdown/PDF/DOCX/code -> chunks with section + line metadata.

Pure functions, no DB or model calls, so they are unit-tested offline.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

MAX_CHUNK_CHARS = 1500
MAX_CODE_LINES = 80


@dataclass
class Chunk:
    content: str
    section: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    page: int | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class ParsedDocument:
    title: str
    meta: dict
    chunks: list[Chunk]


# Bump when parsing/chunking/embedding changes, so unchanged files are re-indexed with the new pipeline.
PIPELINE_VERSION = "2026-12-04.1"


def content_hash(text: str) -> str:
    return hashlib.sha256(f"{PIPELINE_VERSION}\n{text}".encode()).hexdigest()


# --------------------------------------------------------------------------- secrets

SECRET_FILENAMES = re.compile(r"^(\.env(\..*)?|.*\.(pem|key|p12|pfx)|id_rsa.*|credentials.*\.json)$", re.IGNORECASE)
SAFE_ENV_TEMPLATES = {".env.example", ".env.sample", ".env.template"}
# High-confidence secrets only, so ordinary code is not dropped:
#   - env-style line  NAME_WITH_SECRET=literal   (placeholders <...>, ${...}, {...} don't match). Only outside
#     code files: in code an unquoted value is a variable or a number (`password=password,`), not a secret.
#   - a long quoted literal assigned to a secret-looking name, with letters and digits (or 32+ characters),
#     that is not a placeholder ("your-slack-token")
# Names that only mention a secret word are not secrets: max_tokens, token_url, password_length, api_key_header.
_SECRET_NAME = r"[A-Za-z0-9_-]*(?:secret|password|passwd|api[_-]?key|token|private[_-]?key)[A-Za-z0-9_-]*"
ENV_SECRET = re.compile(rf"(?im)^\s*(?:export\s+)?(?P<name>{_SECRET_NAME})\s*=\s*(?![<${{\"'])(?P<value>[^\s#()]{{6,}})\s*$")
QUOTED_SECRET = re.compile(rf"""(?i)\b(?P<name>{_SECRET_NAME})\s*[:=]\s*["'](?![<$])(?P<value>[A-Za-z0-9_\-+/=.]{{16,}})["']""")
NOT_SECRET_NAME = re.compile(
    r"max|min|count|length|limit|expir|ttl|url|uri|name|field|type|header|prefix|path|format|tokens$|_len$", re.IGNORECASE)
PLACEHOLDER = re.compile(r"your|example|sample|changeme|change[_-]me|placeholder|dummy|xxxx|redacted|replace", re.IGNORECASE)
PRIVATE_KEY_BLOCK = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")


def is_secret_file(path: Path) -> bool:
    name = path.name
    return name not in SAFE_ENV_TEMPLATES and bool(SECRET_FILENAMES.match(name))


def _secret_value(name: str, value: str, quoted: bool) -> bool:
    if NOT_SECRET_NAME.search(name) or PLACEHOLDER.search(value) or value.replace(".", "").isdigit():
        return False
    if quoted:
        return len(value) >= 32 or (re.search(r"[A-Za-z]", value) is not None and re.search(r"\d", value) is not None)
    return True


def contains_secret(text: str, code: bool = False) -> bool:
    """A secret-looking value in the text. `code`: the text is source code (env-style lines don't apply)."""
    if PRIVATE_KEY_BLOCK.search(text):
        return True
    if not code and any(_secret_value(m["name"], m["value"], False) for m in ENV_SECRET.finditer(text)):
        return True
    return any(_secret_value(m["name"], m["value"], True) for m in QUOTED_SECRET.finditer(text))


# --------------------------------------------------------------------------- front matter

def parse_front_matter(text: str) -> tuple[dict, int]:
    """Return (meta, index of first body line). Simple `key: value` YAML subset."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, 0
    meta: dict = {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return meta, i + 1
        if ":" in line:
            key, value = line.split(":", 1)
            value = value.strip().strip('"').strip("'")
            meta[key.strip()] = None if value.lower() in {"", "none", "null"} else value
    return {}, 0  # unterminated: treat as body


# --------------------------------------------------------------------------- markdown

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def _split_long(lines: list[tuple[int, str]], section: str | None) -> list[Chunk]:
    """Split a block of (line_no, text) into chunks under MAX_CHUNK_CHARS at line boundaries."""
    chunks, buf, size = [], [], 0
    for ln, text in lines:
        if buf and size + len(text) > MAX_CHUNK_CHARS:
            chunks.append(buf)
            buf, size = [], 0
        buf.append((ln, text))
        size += len(text) + 1
    if buf:
        chunks.append(buf)
    out = []
    for b in chunks:
        # Trim blank lines at both ends so start/end_line point at the first/last real line.
        while b and not b[0][1].strip():
            b = b[1:]
        while b and not b[-1][1].strip():
            b = b[:-1]
        if b:
            out.append(Chunk(content="\n".join(t for _, t in b), section=section, start_line=b[0][0], end_line=b[-1][0]))
    return out


def chunk_markdown(text: str, first_line: int = 0) -> tuple[str | None, list[Chunk]]:
    """Chunk by heading. Returns (first H1 title, chunks). Line numbers are 1-based file lines."""
    lines = text.splitlines()
    stack: list[tuple[int, str]] = []
    title = None
    blocks: list[tuple[str | None, list[tuple[int, str]]]] = [(None, [])]
    in_fence = False
    for idx in range(first_line, len(lines)):
        line = lines[idx]
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else HEADING.match(line)
        if m:
            level, heading = len(m.group(1)), m.group(2)
            if level == 1 and title is None:
                title = heading
            stack = [(lv, h) for lv, h in stack if lv < level] + [(level, heading)]
            blocks.append((" > ".join(h for _, h in stack), [(idx + 1, line)]))
        else:
            blocks[-1][1].append((idx + 1, line))
    chunks: list[Chunk] = []
    for section, block in blocks:
        chunks.extend(_split_long(block, section))
    return title, chunks


# --------------------------------------------------------------------------- code

CODE_BOUNDARY = {
    ".py": re.compile(r"^(@|def |async def |class )"),
    ".ts": re.compile(r"^(export |function |async function |class |const |interface |type )"),
    ".js": re.compile(r"^(export |function |async function |class |const |module\.exports)"),
}
SYMBOL = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:def|class|function|interface|type|const)\s+([A-Za-z_]\w*)", re.MULTILINE
)


def chunk_code(text: str, suffix: str) -> list[Chunk]:
    """Split at top-level definitions; keep the module preamble (imports, constants) as its own chunk."""
    lines = text.splitlines()
    boundary = CODE_BOUNDARY.get(suffix)
    starts = [0]
    if boundary:
        prev_decorator = False
        for i, line in enumerate(lines):
            if i and boundary.match(line) and not prev_decorator:
                starts.append(i)
            prev_decorator = line.startswith("@")
    starts.append(len(lines))

    chunks: list[Chunk] = []
    for a, b in zip(starts, starts[1:]):
        for s in range(a, b, MAX_CODE_LINES):
            e = min(b, s + MAX_CODE_LINES)
            while s < e and not lines[s].strip():
                s += 1
            while e > s and not lines[e - 1].strip():
                e -= 1
            if s >= e:
                continue
            body = "\n".join(lines[s:e])
            m = SYMBOL.search("\n".join(lines[s : min(e, s + 3)]))
            section = m.group(1) if (m and s > 0) else ("module" if s == 0 else None)
            chunks.append(Chunk(content=body, section=section, start_line=s + 1, end_line=e))
    return chunks


# --------------------------------------------------------------------------- binary docs

def parse_pdf(path: Path) -> tuple[str, list[Chunk]]:
    from pypdf import PdfReader

    chunks: list[Chunk] = []
    for page_no, page in enumerate(PdfReader(str(path)).pages, start=1):
        text = page.extract_text() or ""
        for c in _split_long(list(enumerate(text.splitlines(), start=1)), None):
            c.page = page_no
            chunks.append(c)
    return path.stem, chunks


def parse_docx(path: Path) -> tuple[str, list[Chunk]]:
    import docx

    doc = docx.Document(str(path))
    md_lines = []
    for p in doc.paragraphs:
        style = (p.style.name or "").lower() if p.style else ""
        if style.startswith("heading"):
            level = int(style.split()[-1]) if style.split()[-1].isdigit() else 1
            md_lines.append("#" * level + " " + p.text)
        else:
            md_lines.append(p.text)
    title, chunks = chunk_markdown("\n".join(md_lines))
    return title or path.stem, chunks  # line numbers are paragraph numbers for DOCX


# --------------------------------------------------------------------------- dispatcher

TEXT_SUFFIXES = {".md", ".markdown", ".txt", ".rst"}
CODE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".rb", ".cs",
                 ".php", ".dart", ".kt", ".swift", ".rs", ".vue", ".svelte"}
CONFIG_SUFFIXES = {".json", ".toml", ".yaml", ".yml", ".cfg", ".ini", ".example"}


def parse_file(path: Path, text: str | None = None) -> ParsedDocument:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        title, chunks = parse_pdf(path)
        return ParsedDocument(title, {}, chunks)
    if suffix == ".docx":
        title, chunks = parse_docx(path)
        return ParsedDocument(title, {}, chunks)

    text = path.read_text(encoding="utf-8") if text is None else text
    if suffix in TEXT_SUFFIXES:
        meta, body_start = parse_front_matter(text)
        h1, chunks = chunk_markdown(text, body_start)
        return ParsedDocument(meta.get("title") or h1 or path.stem, meta, chunks)
    if suffix in CODE_SUFFIXES:
        return ParsedDocument(path.name, {}, chunk_code(text, ".ts" if suffix == ".tsx" else suffix))
    # config and anything else: one window-split block
    return ParsedDocument(path.name, {}, _split_long(list(enumerate(text.splitlines(), start=1)), None))


SUPPORTED_SUFFIXES = TEXT_SUFFIXES | CODE_SUFFIXES | CONFIG_SUFFIXES | {".pdf", ".docx"}


def classify_doc_type(rel_path: str) -> str:
    """doc_type from the data-relative path. Drives evidence_type, so it is rule-based."""
    p = rel_path.lower()
    name = p.rsplit("/", 1)[-1]
    if p.startswith("project_documents/"):
        if "prd" in name:
            return "prd"
        if name.startswith("adr"):
            return "adr"
        if "architecture" in name:
            return "architecture"
        if "requirement" in name:
            return "requirement"
        if "api" in name and ("spec" in name or name.endswith((".yaml", ".json"))):
            return "api_spec"
        return "project_document"
    if name.startswith("readme"):
        return "readme"
    if name.startswith("changelog") or "release" in name:
        return "release_notes"
    if "/tests/" in p or "/test/" in p or name.startswith("test_") or ".test." in name or ".spec." in name:
        return "test"
    if Path(name).suffix in CODE_SUFFIXES:
        return "code"
    return "config"


EVIDENCE_TYPE = {
    "code": "implementation",
    "test": "test",
    "adr": "decision",
    "config": "dependency",
}


def evidence_type_for(doc_type: str) -> str:
    return EVIDENCE_TYPE.get(doc_type, "documentation")
