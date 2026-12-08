"""Build a LanceDB generation from the v16 public docs and NexMate's docs.

Sources (RAG_REBUILD_SPEC.md §3B):

* Public ERPNext/Frappe v16 documentation cached under ``data/raw_docs``
  (``/erpnext/``, ``/framework/`` and ``/hr/``; versioned subtrees excluded),
  tagged ``erpnext_docs``/``framework_docs`` with site ``""``.
* NexMate's own documentation: root ``*.md``, ``docs/**/*.md`` and
  ``progress/**/*.md``, tagged ``company_doc`` with the owning site.

Every source is chunked with the structure-preserving markdown chunker,
embedded on the GPU with Qwen3, validated against the metadata contract and
written as a NEW LanceDB generation; the active generation is never the target
of a write. Publication (the atomic pointer swap) happens only with
``--publish`` after the generation verifies against the live fingerprint.

Usage:
    python -m ingestion.build_generation --site <site>
    python -m ingestion.build_generation --site <site> --limit 3
    python -m ingestion.build_generation --site <site> --publish
"""

from __future__ import annotations

import argparse
import math
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Mapping

import config
from ingestion.chunking import STATS_KEYS, chunk_markdown, count_tokens
from rag import lancedb_store, metadata
from rag.embedder import get_embedder

FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)

DOCS_BASE_URL = "https://docs.frappe.io"

# Repo documentation set: root *.md plus these subtrees (spec §3B).
REPO_DOC_DIRS = ("docs", "progress")


@dataclass
class SourceDocument:
    """One source file: its raw text plus the metadata every chunk inherits."""

    text: str
    metadata: dict

    @property
    def doc_id(self) -> str:
        return self.metadata["doc_id"]


def _split_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Parse the wiki's flat ``key: value`` front matter (no YAML dependency)."""
    match = FRONT_MATTER_RE.match(text)
    if not match:
        return {}, text
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = (
                value.strip().strip("'\"")
                .replace("\\n", " ").replace("\\t", " ").strip()
            )
    return fields, text[match.end():]


def _updated_for(path: Path, fields: dict[str, str]) -> str:
    """Front-matter ``updated``, else the file date (metadata must be non-empty)."""
    value = str(fields.get("updated") or "").strip()
    if value:
        return value
    return date.fromtimestamp(path.stat().st_mtime).isoformat()


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"unreadable document {path}: {exc}") from exc


def _source_type_for(rel_posix: str) -> str | None:
    """Corpus source_type for a raw-doc path; None outside the doc spaces."""
    if rel_posix.startswith("/framework/"):
        return "framework_docs"
    if rel_posix.startswith(("/erpnext/", "/hr/")):
        # Frappe HR is an ERPNext-product manual, not framework docs.
        return "erpnext_docs"
    return None


# --------------------------------------------------------------------------
# Source loading
# --------------------------------------------------------------------------


def load_markdown_sources(raw_dir: Path, *, site: str) -> list[SourceDocument]:
    """Load the cached public v16 docs under ``raw_dir``.

    Only ``*.md`` is read; versioned subtrees are skipped via
    ``config.is_excluded_doc_path`` and duplicate canonical URLs are embedded
    once. Public documentation is identical on every site, so rows keep
    ``site=""`` (``site`` mirrors the repo loader's signature for call-site
    symmetry; company knowledge is the only site-scoped corpus).
    """
    raw_dir = Path(raw_dir)
    if not raw_dir.is_dir():
        raise RuntimeError(f"raw docs directory not found: {raw_dir}")

    sources: list[SourceDocument] = []
    seen_urls: set[str] = set()
    for path in sorted(raw_dir.rglob("*.md")):
        rel = path.relative_to(raw_dir)
        rel_posix = "/" + rel.as_posix()
        if config.is_excluded_doc_path(rel_posix):
            continue
        source_type = _source_type_for(rel_posix)
        if source_type is None:
            continue
        text = _read_text(path)
        fields, _body = _split_front_matter(text)
        url = (fields.get("url")
               or f"{DOCS_BASE_URL}/{rel.with_suffix('').as_posix()}")
        canonical = metadata.canonical_url(url)
        if not canonical:
            raise RuntimeError(f"document {path} has no canonical URL")
        if canonical in seen_urls:
            # The wiki serves aliases under several paths; embed each
            # canonical page once (verified 2026-08-23: 1,606 -> 1,000).
            continue
        seen_urls.add(canonical)
        sources.append(SourceDocument(
            text=text,
            metadata={
                "doc_id": canonical,
                "document_id": canonical,
                "ref_doc_id": canonical,
                "site": "",
                "source_type": source_type,
                "title": str(fields.get("title") or rel.with_suffix("").as_posix()),
                "updated": _updated_for(path, fields),
                "url_or_path": canonical,
                "visibility": "company",
                "audience": "both",
                "erpnext_version": "16",
                "hash": metadata.hash_text(text),
            },
        ))
    return sources


def load_repo_docs(repo_root: Path, *, site: str) -> list[SourceDocument]:
    """Load NexMate's built-in docs: root ``*.md``, ``docs/`` and ``progress/``.

    These are company knowledge and therefore require the owning ``site``.
    """
    if not isinstance(site, str) or not site.strip():
        raise ValueError("load_repo_docs requires a non-empty site")
    repo_root = Path(repo_root)
    if not repo_root.is_dir():
        raise RuntimeError(f"repository root not found: {repo_root}")

    paths = sorted(repo_root.glob("*.md"))
    for directory in REPO_DOC_DIRS:
        subtree = repo_root / directory
        if subtree.is_dir():
            paths.extend(sorted(subtree.rglob("*.md")))

    sources: list[SourceDocument] = []
    for path in paths:
        rel_posix = path.relative_to(repo_root).as_posix()
        text = _read_text(path)
        fields, _body = _split_front_matter(text)
        sources.append(SourceDocument(
            text=text,
            metadata={
                "doc_id": rel_posix,
                "document_id": rel_posix,
                "ref_doc_id": rel_posix,
                "site": site,
                "source_type": "company_doc",
                "title": str(fields.get("title") or rel_posix),
                "updated": _updated_for(path, fields),
                "url_or_path": rel_posix,
                "visibility": "company",
                "audience": "both",
                "erpnext_version": "16",
                "hash": metadata.hash_text(text),
            },
        ))
    return sources


# --------------------------------------------------------------------------
# Rows and generations
# --------------------------------------------------------------------------


def _percentile(ordered: list[int], fraction: float) -> float:
    """Linear-interpolated percentile of an already sorted list."""
    if not ordered:
        return 0.0
    if len(ordered) == 1:
        return float(ordered[0])
    position = fraction * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return float(ordered[lower])
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def token_distribution(rows: list[dict]) -> dict:
    """Token min/median/p95/max over the chunks of one build."""
    tokens = sorted(count_tokens(str(row.get("text") or "")) for row in rows)
    if not tokens:
        return {"min": 0, "median": 0, "p95": 0, "max": 0}
    return {
        "min": tokens[0],
        "median": round(_percentile(tokens, 0.5), 1),
        "p95": round(_percentile(tokens, 0.95), 1),
        "max": tokens[-1],
    }


def format_chunk_summary(stats: Mapping) -> str:
    """One-line build summary: chunk count, token spread, atomic/stub counts."""
    tokens = stats.get("tokens") or {}
    return (
        f"Chunk stats: {int(stats.get('chunks') or 0)} chunks, "
        f"tokens min={tokens.get('min', 0)} "
        f"median={tokens.get('median', 0)} "
        f"p95={tokens.get('p95', 0)} max={tokens.get('max', 0)}, "
        f"oversize_atomic={int(stats.get('oversize_atomic') or 0)}, "
        f"dropped_stubs={int(stats.get('dropped_stubs') or 0)}"
    )


def build_rows(
    sources: list[SourceDocument],
    *,
    chunk_size: int = 500,
    overlap: int = 50,
    min_chars: int = 50,
    embedder=None,
    skipped: list[tuple[str, str]] | None = None,
    stats: dict | None = None,
) -> list[dict]:
    """Chunk every source, embed the chunks and validate each row.

    A cached page that is legitimately empty (front matter only, or a body
    below the stub threshold) is reported through ``skipped`` and excluded
    from the generation; a corpus that yields no rows at all fails loud. A
    silently partial generation is never published.

    When ``stats`` is given it is filled with the aggregated chunker counters
    (documents/sections/chunks/atomic_blocks/oversize_atomic/dropped_stubs)
    and the token distribution (min/median/p95/max) of the emitted rows, so
    oversized atomic tables/fences are reported, never silently accepted.
    """
    sources = list(sources)
    if not sources:
        raise RuntimeError("build_rows: no source documents")
    embedder = embedder or get_embedder()

    rows: list[dict] = []
    chunk_stats: dict = {key: 0 for key in STATS_KEYS}
    for source in sources:
        if not isinstance(source.text, str) or not source.text.strip():
            if skipped is not None:
                skipped.append((source.doc_id, "no text"))
            continue
        base = dict(source.metadata)
        base["hash"] = metadata.hash_text(source.text)
        document_stats: dict = {}
        try:
            chunks = chunk_markdown(
                source.text,
                base,
                chunk_size_tokens=chunk_size,
                overlap_tokens=overlap,
                min_chars=min_chars,
                stats=document_stats,
            )
        except ValueError as exc:
            # Empty document / front-matter-only page: exclude it loudly.
            if skipped is not None:
                skipped.append((source.doc_id, str(exc)))
            continue
        for key, value in document_stats.items():
            chunk_stats[key] = chunk_stats.get(key, 0) + value
        if not chunks:
            if skipped is not None:
                skipped.append((source.doc_id, "no chunks above the stub floor"))
            continue
        for chunk in chunks:
            row = dict(chunk)
            row["doc_id"] = base["doc_id"]
            row["document_id"] = base["doc_id"]
            row["ref_doc_id"] = base["doc_id"]
            row["hash"] = base["hash"]
            metadata.validate_row(row)
            rows.append(row)

    if not rows:
        raise RuntimeError("build_rows: no chunks produced")
    vectors = embedder.encode_documents([row["text"] for row in rows])
    if len(vectors) != len(rows):
        raise RuntimeError(
            f"embedder returned {len(vectors)} vectors for {len(rows)} chunks")
    for row, vector in zip(rows, vectors):
        row["vector"] = vector
    if stats is not None:
        stats.update({**chunk_stats, "tokens": token_distribution(rows)})
        print(format_chunk_summary(stats))
    return rows


def _counts_for(rows: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        key = str(row["source_type"])
        counts[key] = counts.get(key, 0) + 1
    return counts


def build_generation(
    *,
    site: str,
    limit: int | None = None,
    publish: bool = False,
    gen_id: str | None = None,
    chunk_size: int | None = None,
    overlap: int | None = None,
    embed_dim: int | None = None,
) -> dict:
    """Build, verify and (optionally) publish one LanceDB generation.

    Always writes a NEW generation table; the active generation is never
    overwritten. ``limit`` caps the number of SOURCE documents (smoke runs).

    ``chunk_size``, ``overlap`` and ``embed_dim`` are the Phase 5 sweep
    overrides: chunk knobs go to the chunker, and an embedding-dimension
    override temporarily reconfigures ``config.EMBED_DIM`` and reloads the
    embedder (1024 native or 512 truncated) for this build only, restoring
    both afterwards. The generation fingerprint records the dimension used,
    so serving a mismatched index fails loud instead of silently ranking
    with the wrong vectors. Returns the written manifest.
    """
    if not isinstance(site, str) or not site.strip():
        raise ValueError("build_generation requires a non-empty site")
    if limit is not None and limit < 1:
        raise ValueError(f"limit must be >= 1, got {limit!r}")
    if chunk_size is not None and int(chunk_size) < 1:
        raise ValueError(f"chunk_size must be >= 1, got {chunk_size!r}")
    if overlap is not None and int(overlap) < 0:
        raise ValueError(f"overlap must be >= 0, got {overlap!r}")

    from rag import embedder as embedder_module

    previous_dim = config.EMBED_DIM
    try:
        if embed_dim is not None:
            if int(embed_dim) not in (1024, 512):
                raise ValueError(
                    f"embed_dim must be 1024 or 512, got {embed_dim!r}")
            if int(embed_dim) != previous_dim:
                config.EMBED_DIM = int(embed_dim)
                embedder_module.reset_embedder()

        sources = load_markdown_sources(config.RAW_DOCS_DIR, site="")
        sources.extend(load_repo_docs(config.ROOT_DIR, site=site))
        if limit is not None:
            sources = sources[:limit]
        if not sources:
            raise RuntimeError(
                "build_generation: no source documents found under "
                f"{config.RAW_DOCS_DIR} or {config.ROOT_DIR}")

        embedder = embedder_module.get_embedder()
        fingerprint = embedder.fingerprint()
        skipped: list[tuple[str, str]] = []
        chunk_stats: dict = {}
        chunk_kwargs = {}
        if chunk_size is not None:
            chunk_kwargs["chunk_size"] = int(chunk_size)
        if overlap is not None:
            chunk_kwargs["overlap"] = int(overlap)
        rows = build_rows(sources, embedder=embedder, skipped=skipped,
                          stats=chunk_stats, **chunk_kwargs)
        if skipped:
            print(f"Skipped {len(skipped)} empty source(s) (fail-loud list):")
            for doc_id, reason in skipped[:20]:
                print(f"  - {doc_id}: {reason}")
            if len(skipped) > 20:
                print(f"  ... and {len(skipped) - 20} more")
        counts = _counts_for(rows)
        source_roots = {
            source_type: str(config.ROOT_DIR if source_type == "company_doc"
                             else config.RAW_DOCS_DIR)
            for source_type in counts
        }

        gen_id = gen_id or lancedb_store.new_generation_id()
        parent = lancedb_store.active_generation()
        manifest = lancedb_store.write_generation(
            gen_id,
            rows,
            parent=parent,
            fingerprint=fingerprint,
            sources=source_roots,
            counts=counts,
            extra={"chunk_stats": chunk_stats},
        )
        table = lancedb_store.open_generation_table(gen_id)
        lancedb_store.create_metadata_indexes(table)
        lancedb_store.verify_generation(gen_id, fingerprint)
        if publish:
            lancedb_store.publish_generation(
                gen_id,
                lambda: lancedb_store.verify_generation(gen_id, fingerprint),
            )
        return manifest
    finally:
        if config.EMBED_DIM != previous_dim:
            config.EMBED_DIM = previous_dim
            embedder_module.reset_embedder()


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", required=True,
                        help="owning site for company knowledge")
    parser.add_argument("--limit", type=int, default=None,
                        help="only the first N source documents (smoke test)")
    parser.add_argument("--publish", action="store_true",
                        help="activate the generation after verification")
    parser.add_argument("--gen-id", default=None,
                        help="explicit generation id (default: timestamped)")
    parser.add_argument("--chunk-size", type=int, default=None,
                        help="sweep override: chunker token ceiling")
    parser.add_argument("--chunk-overlap", type=int, default=None,
                        help="sweep override: chunker token overlap")
    parser.add_argument("--embed-dim", type=int, default=None,
                        choices=(1024, 512),
                        help="sweep override: embedding dimension")
    args = parser.parse_args(argv)

    manifest = build_generation(
        site=args.site,
        limit=args.limit,
        publish=args.publish,
        gen_id=args.gen_id,
        chunk_size=args.chunk_size,
        overlap=args.chunk_overlap,
        embed_dim=args.embed_dim,
    )
    print(f"Generation {manifest['id']}: {manifest['rows']} rows "
          f"{manifest['counts']} (parent {manifest['parent']})")
    if args.publish:
        print(f"Published {manifest['id']} as the active LanceDB generation")
    else:
        print("Not published (pass --publish to activate)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
