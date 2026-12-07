"""Bounded per-query tracing for the RAG rebuild (rag-rebuild-v2).

One JSONL record per query, appended to ``config.TRACE_DIR`` (default
``data/traces``, gitignored): question, generation, settings, the bounded
candidate list with vector/BM25/RRF/rerank scores, the confidence band and
the signal it was read from, and latency. Full chunk text is never written
- each candidate carries only a short preview - so a trace file stays a
diagnostic log instead of a second copy of the corpus.

Appends are thread-safe (the service is threaded) and the directory is
configurable; retrieval settings can disable tracing entirely (tests do).
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

import config

_APPEND_LOCK = threading.Lock()


def trace_directory(directory: str | Path | None = None) -> Path:
    """Trace directory (configured default), created on demand."""
    path = Path(directory) if directory is not None else Path(config.TRACE_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def trace_path(directory: str | Path | None = None,
               when: float | None = None) -> Path:
    """Per-day JSONL file: traces stay bounded and rotate naturally."""
    stamp = time.strftime("%Y%m%d", time.gmtime(when))
    return trace_directory(directory) / f"retrieval-{stamp}.jsonl"


def append_trace(record: dict,
                 directory: str | Path | None = None) -> Path | None:
    """Append one record as one JSON line; returns the file written or None.

    Tracing is diagnostics, never correctness: an unwritable trace directory
    (read-only volume, a path that is a file, a full disk) must not turn a
    working query into a 500. ``default=str`` keeps a non-JSON value from
    raising inside the serving path, and an I/O error is logged to stderr in
    one bounded line (error type and message only - never the record or any
    payload) and dropped.
    """
    if not isinstance(record, dict):
        raise TypeError("trace record must be a mapping")
    try:
        path = trace_path(directory)
        line = json.dumps(record, ensure_ascii=False, default=str)
        with _APPEND_LOCK:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        return path
    except (OSError, TypeError, ValueError) as exc:
        print(f"nexmate trace: dropped a trace record "
              f"({type(exc).__name__}: {exc})", file=sys.stderr)
        return None


def read_traces(path: str | Path) -> list[dict[str, Any]]:
    """Read back a JSONL trace file (diagnostics and tests)."""
    records = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records
