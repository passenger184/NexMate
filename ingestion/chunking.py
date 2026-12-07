"""Structure-preserving chunking for the NexMate RAG rebuild.

Two entry points:

``chunk_markdown``
    Heading-aware markdown chunking built on llama-index's
    ``MarkdownNodeParser`` (pinned llama-index-core).  Fenced code blocks and
    markdown tables are masked with placeholders before parsing and restored
    afterwards, so they can never be split -- not even by a heading-looking
    line inside a fence.  Every emitted chunk carries the full
    ``H1 > H2 > H3`` breadcrumb in ``section`` and as a prefix of ``text``.

``chunk_code``
    Symbol-per-chunk code chunking.  Python is parsed with the stdlib
    ``ast``: one chunk per top-level function, one per class method with a
    ``Class.method`` symbol path.  Anything else -- non-Python files or
    unparsable Python -- falls back to bounded line windows.

Token counting uses exactly one tokenizer for every decision:
``llama_index.core.utils.get_tokenizer()`` (tiktoken ``cl100k_base`` in this
environment).  No embedding model is loaded here, so chunking stays CPU-only
and deterministic.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any, Callable

from llama_index.core import Document
from llama_index.core.node_parser import MarkdownNodeParser
from llama_index.core.utils import get_tokenizer

# --------------------------------------------------------------------------
# Shared constants
# --------------------------------------------------------------------------

FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
# Multi-KB inline screenshots become unsplittable gibberish chunks whose
# embeddings flood top-k for unrelated queries; replace them with a stub.
BASE64_DATA_URI_RE = re.compile(r"!?\[[^\]]*\]\(data:[^)]*\)")
HTML_BASE64_SRC_RE = re.compile(
    r"(src\s*=\s*[\"'])data:[^\"']+\1", re.IGNORECASE
)

_HEADING_RE = re.compile(r"^(#+)\s(.*)$")
_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_TABLE_LINE_RE = re.compile(r"^[ \t]*\|")
_WORD_RE = re.compile(r"\S+\s*")

# Sentinel used as MarkdownNodeParser's header separator so a heading that
# itself contains "/" or ">" can never corrupt the breadcrumb.
_HEADER_PATH_SEP = "\x1f"

_PLACEHOLDER_TEMPLATE = "\x00ATOMIC{}\x00"
_PLACEHOLDER_RE = re.compile(r"\x00ATOMIC(\d+)\x00")

# Stats keys reported through ``chunk_markdown(..., stats=...)``:
# documents, sections, chunks, atomic_blocks, oversize_atomic, dropped_stubs.
STATS_KEYS = (
    "documents",
    "sections",
    "chunks",
    "atomic_blocks",
    "oversize_atomic",
    "dropped_stubs",
)

_LANG_BY_SUFFIX = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".md": "markdown",
    ".markdown": "markdown",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
    ".sql": "sql",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".rb": "ruby",
    ".php": "php",
}

_TOKENIZER: Callable[[str], list] | None = None


def count_tokens(text: str) -> int:
    """Token count with the single chunking tokenizer (deterministic)."""
    global _TOKENIZER
    if _TOKENIZER is None:
        _TOKENIZER = get_tokenizer()
    return len(_TOKENIZER(text))


# --------------------------------------------------------------------------
# Markdown: masking atomic blocks
# --------------------------------------------------------------------------


def _strip_front_matter(text: str) -> str:
    match = FRONT_MATTER_RE.match(text)
    return text[match.end():] if match else text


def _clean_markdown(text: str) -> str:
    """Strip front matter and inline base64 screenshots."""
    body = _strip_front_matter(text)
    body = BASE64_DATA_URI_RE.sub("[image]", body)
    return HTML_BASE64_SRC_RE.sub(r"\1[image]\1", body)


def _mask_atomic_blocks(text: str) -> tuple[str, list[str]]:
    """Replace fenced code blocks and tables with single-line placeholders.

    Returns ``(masked_text, atomic_blocks)``.  A fence opens with at least
    three backticks or tildes and closes with a run of the same character at
    least as long (an unclosed fence runs to EOF, as in CommonMark).  Tables
    are runs of lines whose first non-space character is ``|``.
    """
    lines = text.splitlines(keepends=True)
    blocks: list[str] = []
    out: list[str] = []

    def mask(block: str) -> None:
        index = len(blocks)
        blocks.append(block)
        out.append(_PLACEHOLDER_TEMPLATE.format(index) + "\n")

    i = 0
    total = len(lines)
    while i < total:
        line = lines[i]
        fence = _FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)
            char = marker[0]
            size = len(marker)
            block = [line]
            i += 1
            while i < total:
                block.append(lines[i])
                stripped = lines[i].strip()
                if stripped.startswith(char * size) and set(stripped) == {char}:
                    i += 1
                    break
                i += 1
            mask("".join(block))
            continue
        if _TABLE_LINE_RE.match(line):
            block = [line]
            i += 1
            while i < total and _TABLE_LINE_RE.match(lines[i]):
                block.append(lines[i])
                i += 1
            mask("".join(block))
            continue
        out.append(line)
        i += 1
    return "".join(out), blocks


def _own_heading(node_text: str) -> str | None:
    """Heading carried by the node itself (MarkdownNodeParser keeps it)."""
    first_line = node_text.split("\n", 1)[0]
    match = _HEADING_RE.match(first_line)
    if not match:
        return None
    heading = match.group(2).strip()
    # Closed ATX headings: "## Title ##" -> "Title".
    return re.sub(r"\s+#+\s*$", "", heading).strip() or None


# --------------------------------------------------------------------------
# Markdown: packing
# --------------------------------------------------------------------------


def _word_pieces(text: str) -> list[str]:
    """Split prose into word-with-trailing-space pieces that rejoin exactly."""
    pieces = _WORD_RE.findall(text)
    if not pieces:
        return []
    leading = text[: len(text) - len(text.lstrip())]
    if leading:
        pieces[0] = leading + pieces[0]
    return pieces


def _hard_split_text(text: str, max_tokens: int) -> list[str]:
    """Split one oversized blob by characters, each piece <= max_tokens."""
    pieces: list[str] = []
    remaining = text
    while remaining:
        if count_tokens(remaining) <= max_tokens:
            pieces.append(remaining)
            break
        low, high = 1, len(remaining)
        while low < high:
            mid = (low + high + 1) // 2
            if count_tokens(remaining[:mid]) <= max_tokens:
                low = mid
            else:
                high = mid - 1
        pieces.append(remaining[:low])
        remaining = remaining[low:]
    return pieces


def _overlap_tail(
    pieces: list[tuple[str, str, int]], overlap_tokens: int
) -> list[tuple[str, str, int]]:
    """Last prose pieces of a chunk worth at most ``overlap_tokens``.

    No overlap is carried out of a chunk that ends with an atomic block, and
    never across an atomic block inside the chunk: an atomic block is never
    duplicated for overlap.
    """
    if overlap_tokens <= 0 or not pieces or pieces[-1][0] != "prose":
        return []
    tail: list[tuple[str, str, int]] = []
    total = 0
    for kind, text, tokens in reversed(pieces):
        if kind != "prose" or total + tokens > overlap_tokens:
            break
        tail.insert(0, (kind, text, tokens))
        total += tokens
    return tail


def _segments_from_placeholders(
    node_text: str, atomic_blocks: list[str]
) -> list[tuple[str, str]]:
    """Alternating ("prose", text) / ("atomic", block) segments of a node."""
    segments: list[tuple[str, str]] = []
    position = 0
    for match in _PLACEHOLDER_RE.finditer(node_text):
        before = node_text[position:match.start()]
        if before.strip():
            segments.append(("prose", before))
        segments.append(("atomic", atomic_blocks[int(match.group(1))]))
        position = match.end()
    after = node_text[position:]
    if after.strip():
        segments.append(("prose", after))
    return segments


def _pack_markdown_node(
    node_text: str,
    atomic_blocks: list[str],
    *,
    section: str,
    prefix: str,
    metadata: dict[str, Any],
    max_tokens: int,
    overlap_tokens: int,
    min_chars: int,
    stats: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    segments = _segments_from_placeholders(node_text, atomic_blocks)
    packed: list[list[tuple[str, str, int]]] = []
    current: list[tuple[str, str, int]] = []
    current_tokens = 0
    pending_overlap: list[tuple[str, str, int]] = []

    def flush() -> None:
        nonlocal current, current_tokens, pending_overlap
        if not current:
            return
        packed.append(current)
        pending_overlap = _overlap_tail(current, overlap_tokens)
        current = []
        current_tokens = 0

    for kind, segment in segments:
        if kind == "atomic":
            tokens = count_tokens(segment)
            if stats is not None:
                stats["atomic_blocks"] += 1
            if current and current_tokens + tokens > max_tokens:
                flush()
            if not current:
                # Never prepend overlap to a chunk that starts with an
                # atomic block: it could only duplicate prose from before
                # the block for no structural benefit.
                pending_overlap = []
            if tokens > max_tokens and not current:
                packed.append([("atomic", segment, tokens)])
                if stats is not None:
                    stats["oversize_atomic"] += 1
                continue
            current.append(("atomic", segment, tokens))
            current_tokens += tokens
            continue

        pieces = _word_pieces(segment)
        if not current and pending_overlap:
            for piece in pending_overlap:
                current.append(piece)
                current_tokens += piece[2]
            pending_overlap = []
        for piece in pieces:
            tokens = count_tokens(piece)
            if tokens > max_tokens:
                flush()
                pending_overlap = []
                for sub in _hard_split_text(piece, max_tokens):
                    packed.append([("prose", sub, count_tokens(sub))])
                continue
            if current and current_tokens + tokens > max_tokens:
                flush()
                if (
                    pending_overlap
                    and sum(p[2] for p in pending_overlap) + tokens <= max_tokens
                ):
                    for piece_overlap in pending_overlap:
                        current.append(piece_overlap)
                        current_tokens += piece_overlap[2]
                pending_overlap = []
            current.append(("prose", piece, tokens))
            current_tokens += tokens
    flush()

    chunks: list[dict[str, Any]] = []
    for piece_list in packed:
        body = "".join(piece[1] for piece in piece_list).strip()
        if len(body) < min_chars:
            if stats is not None:
                stats["dropped_stubs"] += 1
            continue
        chunks.append({**metadata, "section": section, "text": prefix + body})
    return chunks


def chunk_markdown(
    text: str,
    base_metadata: dict[str, Any],
    *,
    chunk_size_tokens: int = 500,
    overlap_tokens: int = 50,
    min_chars: int = 50,
    stats: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Chunk one markdown document, preserving structure.

    ``chunk_size_tokens`` is the ceiling for a whole emitted chunk, including
    the breadcrumb prefix.  Fenced code blocks and tables are atomic: they are
    never split and may exceed the ceiling, in which case
    ``stats["oversize_atomic"]`` counts them.  Chunks whose body is shorter
    than ``min_chars`` are dropped and counted in ``stats["dropped_stubs"]``.

    Raises ``ValueError`` for empty/whitespace input (or a document that is
    only front matter), never silently returning ``[]``.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("chunk_markdown: empty document text")
    if chunk_size_tokens <= 0:
        raise ValueError("chunk_size_tokens must be positive")
    if overlap_tokens < 0 or overlap_tokens >= chunk_size_tokens:
        raise ValueError("overlap_tokens must be >= 0 and < chunk_size_tokens")

    if stats is not None:
        for key in STATS_KEYS:
            stats.setdefault(key, 0)
        stats["documents"] += 1

    body = _clean_markdown(text)
    if not body.strip():
        raise ValueError(
            "chunk_markdown: document has no content after front matter"
        )

    masked, atomic_blocks = _mask_atomic_blocks(body)
    document = Document(text=masked, metadata=dict(base_metadata))
    parser = MarkdownNodeParser(header_path_separator=_HEADER_PATH_SEP)
    nodes = parser.get_nodes_from_documents([document])

    chunks: list[dict[str, Any]] = []
    for node in nodes:
        if stats is not None:
            stats["sections"] += 1
        node_text = node.get_content()
        header_path = str(node.metadata.get("header_path") or "")
        ancestors = [part for part in header_path.split(_HEADER_PATH_SEP) if part]
        own = _own_heading(node_text)
        parts = ancestors + ([own] if own else [])
        section = " > ".join(parts) if parts else "(top)"
        prefix = f"{section}\n\n" if section != "(top)" else ""
        max_tokens = max(1, chunk_size_tokens - count_tokens(prefix))
        metadata = {
            key: value
            for key, value in node.metadata.items()
            if key != "header_path"
        }
        chunks.extend(
            _pack_markdown_node(
                node_text,
                atomic_blocks,
                section=section,
                prefix=prefix,
                metadata=metadata,
                max_tokens=max_tokens,
                overlap_tokens=overlap_tokens,
                min_chars=min_chars,
                stats=stats,
            )
        )

    if stats is not None:
        stats["chunks"] += len(chunks)
    return chunks


# --------------------------------------------------------------------------
# Code chunking
# --------------------------------------------------------------------------


def _language_for_path(path: str) -> str:
    suffix = Path(str(path)).suffix.lower()
    if suffix in _LANG_BY_SUFFIX:
        return _LANG_BY_SUFFIX[suffix]
    return suffix.lstrip(".") or "text"


def _node_start(node: ast.AST) -> int:
    """First source line of a statement, decorators included."""
    start = getattr(node, "lineno", 1)
    for decorator in getattr(node, "decorator_list", ()):  # type: ignore[attr-defined]
        start = min(start, decorator.lineno)
    return start


def _statement_breaks(text: str) -> set[int]:
    """0-based line indexes that start an AST statement (preferred cuts)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    breaks: set[int] = set()

    def walk(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.stmt):
                breaks.add(max(0, _node_start(child) - 1))
            walk(child)

    walk(tree)
    return breaks


def _pack_code_lines(
    lines: list[str], max_tokens: int, preferred: set[int]
) -> list[str]:
    """Greedy line packing under ``max_tokens``, preferring statement cuts."""
    chunks: list[str] = []
    start = 0
    total_lines = len(lines)
    while start < total_lines:
        if count_tokens(lines[start]) > max_tokens:
            chunks.extend(_hard_split_text(lines[start], max_tokens))
            start += 1
            continue
        end = start
        tokens = 0
        last_break: int | None = None
        while end < total_lines:
            line_tokens = count_tokens(lines[end])
            if tokens + line_tokens > max_tokens:
                break
            tokens += line_tokens
            end += 1
            if (
                end in preferred
                and end < total_lines
                and tokens >= max_tokens // 2
            ):
                last_break = end
        if end < total_lines and last_break is not None and last_break > start:
            end = last_break
        chunks.append("".join(lines[start:end]))
        start = end
    return chunks


def _is_import_debris(text: str) -> bool:
    """True for text that is only imports/comments/blank lines.

    This is the documented debris rule for ``min_tokens``: a chunk under the
    minimum is dropped only when it carries no definition and no meaningful
    statement -- never a real function, method or class.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False
    if not tree.body:
        return True
    return all(isinstance(node, (ast.Import, ast.ImportFrom)) for node in tree.body)


def _python_spans(text: str) -> list[dict[str, Any]]:
    """Ordered (symbol, text) spans covering every line of a Python file."""
    tree = ast.parse(text)
    lines = text.splitlines(keepends=True)
    spans: list[dict[str, Any]] = []

    def add(symbol: str, start: int, end: int) -> None:
        start = max(1, start)
        end = min(end, len(lines))
        if end < start:
            return
        chunk = "".join(lines[start - 1:end])
        if chunk.strip():
            spans.append({"symbol": symbol, "text": chunk})

    def add_class(node: ast.ClassDef) -> None:
        cursor = _node_start(node)
        for statement in node.body:
            start = _node_start(statement)
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbol = f"{node.name}.{statement.name}"
            else:
                symbol = node.name
            # The gap before a statement (class header, docstring,
            # attributes) rides along with that statement so no fragment is
            # emitted on its own.
            add(symbol, cursor, statement.end_lineno)
            cursor = statement.end_lineno + 1
        if cursor <= node.end_lineno:
            add(node.name, cursor, node.end_lineno)

    cursor = 1
    for node in tree.body:
        start = _node_start(node)
        if start > cursor:
            add("(module)", cursor, start - 1)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            add(node.name, start, node.end_lineno)
        elif isinstance(node, ast.ClassDef):
            add_class(node)
        else:
            add("(module)", start, node.end_lineno)
        cursor = max(cursor, node.end_lineno + 1)
    if cursor <= len(lines):
        add("(module)", cursor, len(lines))

    # Module preamble merges into the first real chunk.
    first_real = next(
        (i for i, span in enumerate(spans) if span["symbol"] != "(module)"),
        None,
    )
    if first_real is not None and first_real > 0:
        preamble = "".join(span["text"] for span in spans[:first_real])
        if preamble.strip():
            spans[first_real]["text"] = preamble + spans[first_real]["text"]
        spans = spans[first_real:]
    return spans


def chunk_code(
    text: str,
    path: str,
    *,
    min_tokens: int = 100,
    max_tokens: int = 400,
) -> list[dict[str, Any]]:
    """Chunk one code file at symbol boundaries.

    Python is parsed with ``ast``: one chunk per top-level function and per
    class method (``Class.method`` symbol), with the module preamble merged
    into the first real chunk.  Symbols larger than ``max_tokens`` are
    re-split at statement boundaries (line boundaries when a statement itself
    is bigger than the cap).

    Non-Python files, and Python that fails to parse, fall back to line
    windows with symbol ``(module)``.

    ``min_tokens`` only prunes pure debris: a ``(module)`` chunk made only of
    imports/comments smaller than the minimum is dropped.  A real function,
    method or class is never dropped for being small, and fallback windows
    are always kept so a non-empty file never yields zero chunks.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("chunk_code: empty source text")
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if min_tokens < 0:
        raise ValueError("min_tokens must be >= 0")

    lang = _language_for_path(path)
    if lang == "python":
        try:
            spans = _python_spans(text)
        except SyntaxError:
            spans = None
        if spans is not None:
            chunks: list[dict[str, Any]] = []
            for span in spans:
                symbol = span["symbol"]
                body = span["text"].strip("\n")
                if not body.strip():
                    continue
                lines = body.splitlines(keepends=True)
                preferred = _statement_breaks(body)
                for piece in _pack_code_lines(lines, max_tokens, preferred):
                    piece = piece.strip("\n")
                    if not piece.strip():
                        continue
                    if (
                        symbol == "(module)"
                        and count_tokens(piece) < min_tokens
                        and _is_import_debris(piece)
                    ):
                        continue
                    chunks.append(
                        {
                            "text": piece,
                            "symbol": symbol,
                            "file": str(path),
                            "lang": "python",
                            "section": symbol,
                        }
                    )
            return chunks

    chunks = []
    for piece in _pack_code_lines(
        text.splitlines(keepends=True), max_tokens, set()
    ):
        piece = piece.strip("\n")
        if not piece.strip():
            continue
        chunks.append(
            {
                "text": piece,
                "symbol": "(module)",
                "file": str(path),
                "lang": lang,
                "section": "(module)",
            }
        )
    return chunks
