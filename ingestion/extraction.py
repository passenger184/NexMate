"""Multi-format text extraction for the NexMate RAG rebuild.

``extract_text`` turns one document into an ordered list of blocks::

    [{"text": str, "section": str, "page": int | None, "source_type": str}]

Format handling follows the measured decision recorded in
``openspec/changes/rag-rebuild-v2/evidence/extraction-comparison.md``:

* ``.md`` / ``.txt`` -- native read.  The markdown chunker derives heading
  breadcrumbs later, so ``section`` stays empty.
* code suffixes -- native read with ``section = "(module)"``; the code chunker
  derives symbol boundaries later.
* ``.pdf`` -- Docling when it is importable in-process (best table/layout
  fidelity, markdown export unescaped); otherwise one block per page via
  pypdf, OCR-ing pages whose text layer is empty (Tesseract through
  pytesseract on pdf2image renders).
* ``.docx`` -- Docling only.  Without it the call fails loudly instead of
  silently returning nothing.

Nothing here downloads models, touches the network or loads a generation
model.  The ``docling`` import is lazy and guarded so this module works in the
locked CUDA venv, where Docling is not installed; ``ingestion/extract_cli.py``
is the entry point for the separate Docling extraction environment.
"""

from __future__ import annotations

import html
import logging
import re
from importlib.util import find_spec
from pathlib import Path
from typing import Any

try:  # OCR is optional: a Docling-only environment may not have it.
    import pytesseract
except ImportError:
    pytesseract = None

try:
    from pdf2image import convert_from_path
except ImportError:
    convert_from_path = None

logger = logging.getLogger(__name__)

MARKDOWN_SUFFIXES = frozenset({".md", ".markdown"})
TEXT_SUFFIXES = frozenset({".txt", ".text"})
CODE_SUFFIXES = frozenset(
    {
        ".py",
        ".pyi",
        ".js",
        ".mjs",
        ".cjs",
        ".jsx",
        ".ts",
        ".tsx",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".sh",
        ".bash",
        ".zsh",
        ".sql",
        ".html",
        ".htm",
        ".css",
        ".xml",
        ".java",
        ".kt",
        ".go",
        ".rs",
        ".c",
        ".h",
        ".cc",
        ".cpp",
        ".hpp",
        ".rb",
        ".php",
        ".lua",
        ".r",
        ".pl",
        ".dart",
        ".ex",
        ".exs",
        ".swift",
        ".scala",
    }
)

_SUPPORTED_SUFFIXES = (
    MARKDOWN_SUFFIXES | TEXT_SUFFIXES | CODE_SUFFIXES | {".pdf", ".docx"}
)

# Hard bound so one pathological document cannot exhaust memory downstream.
MAX_DOCUMENT_CHARS = 2_000_000
# OCR cost is bounded by a fixed render resolution and a page cap.
OCR_DPI = 300
OCR_MAX_PAGES = 50

# Docling's markdown export escapes markdown characters (``\_``, ``\*``, ...)
# and HTML entities (``&gt;``); both are undone before the text is chunked.
_MARKDOWN_ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~])")


# --------------------------------------------------------------------------
# Availability helpers (import checks only, no model load)
# --------------------------------------------------------------------------


def _module_available(name: str) -> bool:
    try:
        return find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def docling_available() -> bool:
    """True when Docling can be imported in this process."""
    return _module_available("docling")


def ocr_available() -> bool:
    """True when the OCR Python stack (pytesseract + pdf2image) is importable."""
    return pytesseract is not None and convert_from_path is not None


# --------------------------------------------------------------------------
# Docling helpers (lazy import: the module must import without Docling)
# --------------------------------------------------------------------------


def _unescape_markdown(text: str) -> str:
    return _MARKDOWN_ESCAPE_RE.sub(r"\1", html.unescape(text))


def _convert_with_docling(path: Path) -> Any:
    from docling.document_converter import DocumentConverter

    return DocumentConverter().convert(str(path)).document


def _docling_markdown(document: Any) -> str:
    export = getattr(document, "export_to_markdown", None)
    if export is not None:
        return _unescape_markdown(export())
    return _unescape_markdown(document.export_to_text())


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------


def _ocr_page(path: Path, page: int) -> str:
    missing = []
    if pytesseract is None:
        missing.append("pytesseract")
    if convert_from_path is None:
        missing.append("pdf2image")
    if missing:
        raise RuntimeError(
            f"OCR is required for page {page} of {path} (its text layer is "
            f"empty) but missing: {', '.join(missing)}. Install the OCR "
            "dependencies (pytesseract and pdf2image, plus the Tesseract "
            "binary and poppler-utils) or provide a PDF with a text layer."
        )
    images = convert_from_path(
        str(path), dpi=OCR_DPI, first_page=page, last_page=page
    )
    if not images:
        return ""
    try:
        return pytesseract.image_to_string(images[0], lang="eng")
    except Exception as exc:
        raise RuntimeError(f"OCR failed for page {page} of {path}: {exc}") from exc


def _extract_pdf_pages(path: Path, *, source_type: str) -> list[dict[str, Any]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            f"PDF extraction of {path} needs pypdf, which is not installed."
        ) from exc

    reader = PdfReader(str(path))
    blocks: list[dict[str, Any]] = []
    skipped = 0
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception as exc:
            raise RuntimeError(
                f"Could not read page {index} of {path}: {exc}"
            ) from exc
        if not text:
            if index > OCR_MAX_PAGES:
                skipped += 1
                continue
            text = _ocr_page(path, index).strip()
        if not text:
            skipped += 1
            continue
        blocks.append(
            {
                "text": text,
                "section": "",
                "page": index,
                "source_type": source_type,
            }
        )
    if skipped:
        logger.warning("Skipped %d empty page(s) in %s", skipped, path)
    return blocks


def _extract_pdf(path: Path, *, source_type: str) -> list[dict[str, Any]]:
    if docling_available():
        document = _convert_with_docling(path)
        text = _docling_markdown(document)
        if text.strip():
            # Docling converts the whole document, so page attribution is
            # lost; the pypdf path below is the one that keeps page numbers.
            return [
                {
                    "text": text,
                    "section": "",
                    "page": None,
                    "source_type": source_type,
                }
            ]
        logger.warning(
            "Docling produced no text for %s; falling back to pypdf", path
        )
    return _extract_pdf_pages(path, source_type=source_type)


# --------------------------------------------------------------------------
# DOCX
# --------------------------------------------------------------------------


def _extract_docx(path: Path, *, source_type: str) -> list[dict[str, Any]]:
    if not docling_available():
        raise RuntimeError(
            f"DOCX extraction of {path} needs Docling, which is not "
            "importable in this environment. Run it in the Docling extraction "
            "environment (see "
            "openspec/changes/rag-rebuild-v2/evidence/extraction-comparison.md; "
            "entry point: python -m ingestion.extract_cli) or convert the "
            "document to PDF or Markdown first."
        )
    document = _convert_with_docling(path)
    text = _docling_markdown(document)
    if not text.strip():
        raise RuntimeError(f"Docling extracted no text from {path}")
    return [
        {
            "text": text,
            "section": "",
            "page": None,
            "source_type": source_type,
        }
    ]


# --------------------------------------------------------------------------
# Native text / code
# --------------------------------------------------------------------------


def _extract_native(
    path: Path, *, source_type: str, section: str
) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        return []
    return [
        {
            "text": text,
            "section": section,
            "page": None,
            "source_type": source_type,
        }
    ]


# --------------------------------------------------------------------------
# Output bound
# --------------------------------------------------------------------------


def _truncate(
    blocks: list[dict[str, Any]], path: Path
) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    remaining = MAX_DOCUMENT_CHARS
    truncated = False
    for block in blocks:
        text = block["text"]
        if remaining <= 0:
            truncated = True
            break
        if len(text) > remaining:
            kept.append({**block, "text": text[:remaining]})
            remaining = 0
            truncated = True
            break
        kept.append(block)
        remaining -= len(text)
    if truncated:
        logger.warning(
            "Truncated extraction of %s to %d characters",
            path,
            MAX_DOCUMENT_CHARS,
        )
    return kept


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------


def extract_text(
    path: str | Path, *, source_type: str = "company_doc"
) -> list[dict[str, Any]]:
    """Extract ``path`` into ordered ``{text, section, page, source_type}`` blocks.

    ``source_type`` is the corpus origin supplied by the registry
    (``erpnext_docs``, ``company_doc``, ``code``, ...) and is echoed on every
    block.  Raises ``ValueError`` for an unsupported suffix, ``FileNotFoundError``
    for a missing file and ``RuntimeError`` when a document yields no text --
    an empty result is never returned silently.
    """
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix not in _SUPPORTED_SUFFIXES:
        raise ValueError(
            f"Unsupported file type {suffix or '(no suffix)'!r} for {file_path}; "
            "supported: "
            + ", ".join(sorted(_SUPPORTED_SUFFIXES))
        )
    if not file_path.is_file():
        raise FileNotFoundError(f"No such file: {file_path}")

    if suffix in MARKDOWN_SUFFIXES or suffix in TEXT_SUFFIXES:
        blocks = _extract_native(file_path, source_type=source_type, section="")
    elif suffix in CODE_SUFFIXES:
        blocks = _extract_native(
            file_path, source_type=source_type, section="(module)"
        )
    elif suffix == ".pdf":
        blocks = _extract_pdf(file_path, source_type=source_type)
    else:  # .docx
        blocks = _extract_docx(file_path, source_type=source_type)

    blocks = _truncate(blocks, file_path)
    if not blocks:
        raise RuntimeError(
            f"Extraction of {file_path} produced no text; refusing to return "
            "an empty result (fail loud, per the ingestion spec)."
        )
    return blocks
