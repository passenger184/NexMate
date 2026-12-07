"""Docling extraction CLI for the NexMate RAG rebuild.

Run from the repository root inside the Docling extraction environment::

    python -m ingestion.extract_cli <path> [<path>...]

Each path prints one JSON list ``[{"text", "section", "page"}]`` built from
Docling's plain-text export.  The CLI is stdlib-only apart from the guarded
Docling import, so it exits non-zero with a clear message when Docling is not
installed in the running environment.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

EVIDENCE_NOTE = "openspec/changes/rag-rebuild-v2/evidence/extraction-comparison.md"


def _docling_available() -> bool:
    try:
        import docling  # noqa: F401
    except ImportError:
        return False
    return True


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ingestion.extract_cli",
        description="Extract documents with Docling and print JSON blocks.",
    )
    parser.add_argument("paths", nargs="+", metavar="PATH")
    args = parser.parse_args(argv)

    if not _docling_available():
        print(
            "error: Docling is not importable in this Python environment. "
            "Run this CLI from the Docling extraction environment (see "
            f"{EVIDENCE_NOTE}).",
            file=sys.stderr,
        )
        return 2

    from docling.document_converter import DocumentConverter

    converter = DocumentConverter()
    for raw in args.paths:
        path = Path(raw)
        if not path.is_file():
            print(f"error: not a file: {path}", file=sys.stderr)
            return 2
        result = converter.convert(str(path))
        text = result.document.export_to_text()
        print(
            json.dumps(
                [{"text": text, "section": "", "page": None}],
                ensure_ascii=False,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
