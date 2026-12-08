"""Serving retrieval path for the LanceDB RAG rebuild (rag-rebuild-v2).

The Phase 3 pipeline (RAG_REBUILD_SPEC.md §4, design D6):

    query -> Qwen3 query embedding
          -> ACL-filtered LanceDB vector pool (top-30)  ┐
          -> ACL-filtered BM25 pool                    ─┤-> weighted RRF top-30
                                                         -> Qwen3 reranker (top-4)
                                                         -> confidence classify
                                                         -> DeepSeek generation

Authorization predicates are applied INSIDE the vector query
(``where(..., prefilter=True)``) and to every lexical candidate BEFORE
fusion; denied content never enters a candidate list. ``scope=None``
degrades to the legacy public-only scope - it never means unscoped company
access. The company serving filter always pins ``visibility = 'company'``.

Personal Conversation Knowledge (Phase 4, design D7) is a SEPARATE pool: it
is only searched when the caller passes its own ``personal_session_id``, and
the per-session table is queried with ``session_id = '<caller>'`` prefiltered
inside LanceDB (defense in depth on top of the per-session table). Personal
rows are fused into the same RRF as their own weighted list and are never
reachable without that session id.

Audience routing (Phase 4, RAG_REBUILD_SPEC.md §3D): when the caller does not
pass an explicit ``audience``, the question is classified developer/employee
with the deterministic lexicon in ``rag.intent`` and the audience filter
becomes ``(intent, "both")``. The classification is recorded in the trace;
it is a routing hint only and never widens the authorization scope.

The legacy Chroma path stays in ``rag/retriever.py`` as read-only rollback.

Confidence decision (recorded, per design D6): the classifier's signal is
the **reranker score** after reranking (``confidence_signal="rerank"``).
Both signals - reranker score and cosine similarity - are written to the
trace, so the decision can be re-examined against the other signal without
re-running retrieval. Cosine is measured for every candidate whose text can
be embedded (lexical-only candidates are embedded in one batch); a signal
that could not be measured is recorded as null, never as 0.0. The threshold
values are INITIAL PLACEHOLDERS: Phase 5 calibrates them on the dev split
(should-answer vs should-refuse) and records the calibration in the phase
evidence.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

import config
from rag import (acl, intent, keyword_index, lancedb_store, metadata,
                 personal_store, tracing)
from rag.embedder import get_embedder
from rag.reranker import get_reranker

# Public documentation source types (identical on every site). The legacy
# public scope and ``include_company=False`` restrict retrieval to these.
# Derived from the metadata contract, never hand-duplicated: it is the same
# public-site set the ingestion contract validates against.
PUBLIC_SOURCE_TYPES = tuple(sorted(metadata.PUBLIC_SITE_SOURCE_TYPES))
COMPANY_SOURCE_TYPES = tuple(sorted(
    metadata.SOURCE_TYPES - set(PUBLIC_SOURCE_TYPES)))

# Columns read from LanceDB for a vector hit (vector itself is never needed
# after search). ``_distance`` is selected explicitly to opt out of the
# deprecated implicit scoring autoprojection.
_SELECT_COLUMNS = (
    "doc_id", "document_id", "ref_doc_id", "section", "site", "source_type",
    "title", "updated", "url_or_path", "visibility", "audience",
    "erpnext_version", "hash", "text",
)

_CONFIDENCE_SIGNALS = ("rerank", "cosine")


class ScopeNotSupported(ValueError):
    """The authorization scope asks for something row metadata cannot enforce.

    A typed client error (not a bare ``ValueError``): callers map it to a
    bounded refusal instead of letting it surface as an uncaught 500.
    """


# --- settings ----------------------------------------------------------------

@dataclass(frozen=True)
class RetrievalSettings:
    """Tunables of the serving retrieval path (one variable per sweep round).

    Phase 5 sweeps these on the dev split; defaults are the Phase 3
    starting point from RAG_REBUILD_SPEC.md §4/§6.
    """

    # Pools and fusion.
    vector_top_k: int = 30
    bm25_top_k: int = 30
    rrf_k: int = 60
    vector_weight: float = 1.0
    keyword_weight: float = 2.0  # round 5: correctness 0.582 -> 0.599 on dev
    # Corpus version served by the version filter. The shipping corpus is
    # official ERPNext/Frappe v16 docs (RAG_REBUILD_SPEC.md §3B); a sweep or
    # an admin-added corpus pins a different value here instead of editing
    # the filter code.
    erpnext_version: str = "16"
    # Reranking.
    rerank_pool: int = 30
    rerank_top_k: int = 12  # rounds: gold hit 0.929(k=8) -> 0.970(k=12), saturates
    rerank_enabled: bool = True
    # Personal Conversation Knowledge pool (Phase 4): its own weighted RRF
    # list, fused with the company lists. Only used when the caller supplies
    # a personal_session_id; both are Phase 5 sweep variables.
    personal_top_k: int = config.PERSONAL_TOP_K
    personal_weight: float = config.PERSONAL_FUSION_WEIGHT
    # TTL override for the bounded personal purge (None = config default).
    personal_ttl_hours: float | None = None
    # Confidence: the signal is an explicit decision (rerank score after
    # reranking); both signals are computed and traced either way.
    confidence_signal: str = "rerank"
    # INITIAL PLACEHOLDERS, not calibrated: Phase 5 fits these bands on the
    # dev split and updates this record (design D6, "threshold drift").
    # The reranker emits raw CrossEncoder scores (unbounded logits; the
    # Phase 3 dev probe observed roughly 0..8 for top candidates), so the
    # rerank bands live on that logit scale - NOT on probabilities. Cosine
    # is on the Qwen3 embedding scale, which differs from the legacy
    # bge-small one, so the legacy numbers are not carried over.
    confidence_high_rerank: float = 3.0
    confidence_low_rerank: float = 0.0
    confidence_high_cosine: float = 0.60
    confidence_low_cosine: float = 0.40
    confidence_rescue_min_cosine: float = 0.45
    confidence_rescue_min_coverage: float = 0.45
    confidence_no_match_max_coverage: float = 0.05
    confidence_rare_term_df_max: int = 4
    confidence_calibrated: bool = False
    # Tracing: one bounded JSONL line per query; tests disable it or point
    # trace_dir at a temporary directory.
    trace_enabled: bool = True
    trace_dir: str | None = None

    def __post_init__(self) -> None:
        if self.confidence_signal not in _CONFIDENCE_SIGNALS:
            raise ValueError(
                f"confidence_signal must be one of {_CONFIDENCE_SIGNALS}, "
                f"got {self.confidence_signal!r}")
        if not isinstance(self.erpnext_version, str) \
                or not self.erpnext_version.strip():
            raise ValueError("erpnext_version must be a non-empty string")
        for name in ("vector_top_k", "bm25_top_k", "rerank_pool",
                     "rerank_top_k", "rrf_k", "personal_top_k"):
            if int(getattr(self, name)) < 0:
                raise ValueError(f"{name} must be >= 0")
        for name in ("vector_weight", "keyword_weight", "personal_weight"):
            if float(getattr(self, name)) < 0.0:
                raise ValueError(f"{name} must be >= 0")
        if (self.personal_ttl_hours is not None
                and float(self.personal_ttl_hours) <= 0.0):
            raise ValueError("personal_ttl_hours must be positive when set")


# --- SQL filter ---------------------------------------------------------------

def _sql_literal(value: Any) -> str:
    """DataFusion string literal: single quotes, embedded quote doubled."""
    if not isinstance(value, str):
        raise ValueError(
            f"SQL filter values must be strings, got {type(value).__name__}")
    if "\x00" in value:
        raise ValueError("SQL filter values must not contain NUL")
    return "'" + value.replace("'", "''") + "'"


def _in_list(values: Iterable[str]) -> str:
    return ", ".join(_sql_literal(value) for value in values)


def _audience_values(audience: str | Iterable[str] | None) -> tuple[str, ...]:
    if audience is None:
        return ()
    if isinstance(audience, str):
        values = (audience,)
    else:
        values = tuple(audience)
    if not values:
        return ()
    for value in values:
        if value not in metadata.AUDIENCES:
            raise ValueError(f"invalid audience {value!r}")
    return values


def _source_type_values(source_types: str | Iterable[str]) -> tuple[str, ...]:
    values = (source_types,) if isinstance(source_types, str) else tuple(source_types)
    if not values:
        raise ValueError("source_types must not be empty")
    for value in values:
        if value not in metadata.SOURCE_TYPES:
            raise ValueError(f"invalid source_type {value!r}")
    return values


def build_filter(*, site: str | None = None,
                 audience: str | Iterable[str] | None = None,
                 erpnext_version: str | None = "16",
                 visibility: str | None = "company",
                 source_types: str | Iterable[str] | None = None) -> str:
    """Compile the serving predicate as a DataFusion SQL string.

    Every value goes through ``_sql_literal`` (quote-escaped) - raw input is
    never interpolated. A ``site`` is the caller's own site: it matches that
    site's rows plus global public rows (``site = ''``); it never widens to
    another site.
    """
    clauses: list[str] = []
    if visibility is not None:
        if visibility not in metadata.VISIBILITIES:
            raise ValueError(f"invalid visibility {visibility!r}")
        clauses.append(f"visibility = {_sql_literal(visibility)}")
    if erpnext_version is not None:
        clauses.append(
            f"erpnext_version = {_sql_literal(str(erpnext_version))}")
    if site is not None:
        if not isinstance(site, str):
            raise ValueError("site must be a string")
        clauses.append(f"(site = '' OR site = {_sql_literal(site)})")
    audiences = _audience_values(audience)
    if audiences:
        clauses.append(f"audience IN ({_in_list(audiences)})")
    if source_types is not None:
        clauses.append(
            f"source_type IN ({_in_list(_source_type_values(source_types))})")
    if not clauses:
        raise ValueError("build_filter would match every row; refusing")
    return " AND ".join(clauses)


def _normalized_scope(scope: dict | None) -> dict:
    if scope is None:
        return acl.legacy_public_scope()
    if not acl.valid_scope(scope):
        raise ValueError("retrieve() requires a valid authorization scope")
    return scope


def _scope_source_types(scope: dict,
                        include_company: bool) -> tuple[str, ...] | None:
    """Source-type restriction implied by scope + include_company.

    Row metadata has no public/site/restricted tier column: ``visibility``
    is company/personal and the public/company split lives in
    ``source_type``. Mapped explicitly:

    - the legacy public scope never sees company material;
    - ``include_company=False`` restricts to public docs;
    - a scope limited to the ``public`` tier restricts to public source
      types even when ``include_company`` is true (the tier is the narrower
      authorization);
    - ANY scope naming the ``restricted`` tier is refused: Phase 3 row
      metadata has no role column, so a restricted scope (with or without
      roles) cannot be enforced. Serving it would silently widen access to
      every company row of the site. Role-aware isolation is deferred to the
    Phase 5/6 security review; refusing is the fail-closed behaviour.
    """
    tiers = tuple(scope.get("tiers") or ())
    if "restricted" in tiers:
        raise ScopeNotSupported(
            "restricted-tier scopes are not supported by Phase 3 row "
            "metadata; refusing rather than ignoring the tier. Role mapping "
            "is deferred to the Phase 5/6 security review")
    if scope.get("derived_by") == acl.LEGACY_DERIVED_BY_MARKER:
        return PUBLIC_SOURCE_TYPES
    if not include_company:
        return PUBLIC_SOURCE_TYPES
    if tiers and set(tiers) <= {"public"}:
        return PUBLIC_SOURCE_TYPES
    return None


def _scope_filter(*, scope: dict | None, include_company: bool,
                  audience: str | Iterable[str] | None,
                  settings: "RetrievalSettings",
                  source_types: tuple[str, ...] | None = None) -> str:
    normalized = _normalized_scope(scope)
    if source_types is None:
        source_types = _scope_source_types(normalized, include_company)
    return build_filter(
        site=normalized.get("site"),
        audience=audience,
        erpnext_version=settings.erpnext_version,
        visibility="company",
        source_types=source_types,
    )


def _row_matches(row: dict, *, scope: dict | None, include_company: bool,
                 audience: str | Iterable[str] | None,
                 settings: "RetrievalSettings",
                 source_types: tuple[str, ...] | None = None) -> bool:
    """Python mirror of ``_scope_filter`` for lexical candidates.

    BM25 hits are filtered BEFORE fusion with the same rules the SQL
    predicate applies to the vector pool; a test pins that both agree.
    """
    normalized = _normalized_scope(scope)
    if str(row.get("visibility") or "") != "company":
        return False
    if str(row.get("erpnext_version") or "") != settings.erpnext_version:
        return False
    site = normalized.get("site")
    if site is not None and str(row.get("site") or "") not in ("", site):
        return False
    if source_types is None:
        source_types = _scope_source_types(normalized, include_company)
    if source_types is not None \
            and str(row.get("source_type") or "") not in source_types:
        return False
    audiences = _audience_values(audience)
    if audiences and str(row.get("audience") or "") not in audiences:
        return False
    return True


# --- active generation -------------------------------------------------------

@dataclass
class ActiveIndex:
    """The serving snapshot: one LanceDB generation table + its BM25 index."""

    generation: str
    table: Any
    keyword: "keyword_index.KeywordIndex"
    manifest: dict = field(default_factory=dict)


_ACTIVE_LOCK = threading.Lock()
_ACTIVE: ActiveIndex | None = None


def get_active_index() -> ActiveIndex:
    """Open the active LanceDB generation (fails loud when none is published).

    The snapshot is cached per generation id; a pointer swap or rollback
    rebuilds it. A revoked generation, or one whose embedding fingerprint
    does not match the configured embedder, refuses to serve.
    """
    global _ACTIVE
    generation = lancedb_store.active_generation()
    if generation is None:
        raise RuntimeError(
            "No active LanceDB generation is published; build and publish "
            "one before serving retrieval")
    # Fail closed even when the snapshot is cached: a generation revoked
    # after publication must stop serving without a restart.
    if lancedb_store.is_revoked(generation):
        raise RuntimeError(
            f"Active LanceDB generation {generation!r} is revoked; "
            "serving it is refused")
    with _ACTIVE_LOCK:
        if _ACTIVE is not None and _ACTIVE.generation == generation:
            return _ACTIVE
        manifest = lancedb_store.read_manifest(generation)
        stored = manifest.get("embedding_fingerprint") or {}
        current = get_embedder().fingerprint()
        if not lancedb_store.fingerprint_compatible(stored, current):
            raise RuntimeError(
                f"Active LanceDB generation {generation!r} is incompatible "
                "with the configured embedding model; a controlled rebuild "
                "is required")
        table = lancedb_store.open_generation_table(generation)
        _ACTIVE = ActiveIndex(
            generation=generation,
            table=table,
            keyword=keyword_index.KeywordIndex.from_lancedb_table(table),
            manifest=manifest,
        )
        return _ACTIVE


def invalidate_active_index() -> None:
    """Drop the serving snapshot (rollback/revocation support)."""
    global _ACTIVE
    with _ACTIVE_LOCK:
        _ACTIVE = None


# --- candidate pools ---------------------------------------------------------

def _vector_pool(table, query_vector: list[float], where: str,
                 limit: int) -> list[dict[str, Any]]:
    """Filtered cosine vector pool from the active LanceDB table."""
    if limit <= 0:
        return []
    rows = (
        table.search(query_vector)
        .distance_type("cosine")
        .where(where, prefilter=True)
        .select(list(_SELECT_COLUMNS) + ["_distance"])
        .limit(limit)
        .to_list()
    )
    pool: list[dict[str, Any]] = []
    for row in rows:
        row = dict(row)
        distance = row.pop("_distance", None)
        # LanceDB cosine distance = 1 - cosine similarity.
        score = 0.0 if distance is None else 1.0 - float(distance)
        pool.append({**row, "vector_score": max(-1.0, min(1.0, score))})
    return pool


def _new_candidate(row: dict, generation: str) -> dict[str, Any]:
    chunk = {
        "chunk_id": metadata.chunk_key(row),
        "text": str(row.get("text") or ""),
        "doc_id": str(row.get("doc_id") or ""),
        "document_id": str(row.get("document_id") or ""),
        "ref_doc_id": str(row.get("ref_doc_id") or ""),
        "section": str(row.get("section") or ""),
        "site": str(row.get("site") or ""),
        "source_type": str(row.get("source_type") or ""),
        "title": str(row.get("title") or ""),
        "updated": str(row.get("updated") or ""),
        "url_or_path": str(row.get("url_or_path") or ""),
        "visibility": str(row.get("visibility") or ""),
        "audience": str(row.get("audience") or ""),
        "erpnext_version": str(row.get("erpnext_version") or ""),
        "hash": str(row.get("hash") or ""),
        "generation": generation,
        "vector_rank": None,
        "bm25_rank": None,
        # None = not measured. A lexical-only candidate used to carry a
        # fabricated 0.0, which the trace then reported as a real cosine.
        "vector_score": None,
        "bm25_score": 0.0,
        "rrf_score": 0.0,
        "rerank_score": None,
    }
    return chunk


def _cosine(a, b) -> float | None:
    """True cosine similarity, or None when either vector is unusable."""
    try:
        left = [float(value) for value in a]
        right = [float(value) for value in b]
    except (TypeError, ValueError):
        return None
    if not left or len(left) != len(right):
        return None
    dot = sum(x * y for x, y in zip(left, right))
    norm_left = math.sqrt(sum(x * x for x in left))
    norm_right = math.sqrt(sum(y * y for y in right))
    if not norm_left or not norm_right:
        return None
    return max(-1.0, min(1.0, dot / (norm_left * norm_right)))


def _lexical_cosines(query_vector, hits: list[dict], vector_ids: set[str],
                     active: ActiveIndex) -> dict[str, float]:
    """Measured cosine for BM25-only candidates (one batched encode).

    The legacy path scored every candidate on both signals; a candidate that
    came only from BM25 must not pretend its cosine is 0.0. Its text is
    embedded here with the document prompt (the query vector already used the
    query prompt) and the true cosine is recorded. Entries that cannot be
    measured are omitted, and the trace reports None rather than a number.
    """
    ids: list[str] = []
    texts: list[str] = []
    for hit in hits:
        if hit["id"] in vector_ids:
            continue
        text = active.keyword.text_by_id.get(hit["id"], "")
        if text:
            ids.append(hit["id"])
            texts.append(text)
    if not texts:
        return {}
    vectors = get_embedder().encode_documents(texts)
    cosines: dict[str, float] = {}
    for chunk_id, vector in zip(ids, vectors):
        value = _cosine(query_vector, vector)
        if value is not None:
            cosines[chunk_id] = value
    return cosines


def _fuse(vector_rows: list[dict], bm25_hits: list[dict], active: ActiveIndex,
          settings: RetrievalSettings,
          lexical_cosines: dict[str, float] | None = None,
          personal_rows: list[dict] | None = None,
          personal_generation: str | None = None,
          ) -> list[dict[str, Any]]:
    """Weighted Reciprocal Rank Fusion of the company and personal pools.

    The personal pool is its own ranked list with ``personal_weight``: it
    shares the RRF formula but never the company candidate identity, and its
    rows keep ``visibility = "personal"`` whatever the stored value says.
    """
    lexical_cosines = lexical_cosines or {}
    candidates: dict[str, dict[str, Any]] = {}
    for rank, row in enumerate(vector_rows, start=1):
        candidate = _new_candidate(row, active.generation)
        candidate["vector_rank"] = rank
        candidate["vector_score"] = float(row.get("vector_score") or 0.0)
        candidate["rrf_score"] = settings.vector_weight / (
            settings.rrf_k + rank)
        candidates[candidate["chunk_id"]] = candidate

    for rank, hit in enumerate(bm25_hits, start=1):
        chunk_id = hit["id"]
        candidate = candidates.get(chunk_id)
        if candidate is None:
            row = dict(active.keyword.row_by_id.get(chunk_id) or {})
            row["text"] = active.keyword.text_by_id.get(chunk_id, "")
            candidate = _new_candidate(row, active.generation)
            candidate["chunk_id"] = chunk_id
            candidate["vector_score"] = lexical_cosines.get(chunk_id)
            candidates[chunk_id] = candidate
        candidate["bm25_rank"] = rank
        candidate["bm25_score"] = float(hit.get("bm25_score") or 0.0)
        candidate["rrf_score"] += settings.keyword_weight / (
            settings.rrf_k + rank)

    generation = personal_generation or "personal"
    for rank, row in enumerate(personal_rows or (), start=1):
        # Namespaced id: a personal candidate can never merge into a company
        # candidate even if the stored fields somehow collide.
        chunk_id = "personal:" + metadata.chunk_key(row)
        candidate = candidates.get(chunk_id)
        if candidate is None:
            candidate = _new_candidate(row, generation)
            candidate["chunk_id"] = chunk_id
            candidate["vector_score"] = (
                None if row.get("vector_score") is None
                else float(row["vector_score"]))
            candidates[chunk_id] = candidate
        candidate["visibility"] = "personal"
        candidate["personal_rank"] = rank
        candidate["rrf_score"] += settings.personal_weight / (
            settings.rrf_k + rank)

    return sorted(
        candidates.values(),
        key=lambda c: (
            c["rrf_score"],
            -1.0 if c["vector_score"] is None else c["vector_score"],
        ),
        reverse=True,
    )


# --- confidence --------------------------------------------------------------

def _confidence_evidence(chunks: list[dict[str, Any]], question: str,
                         settings: RetrievalSettings) -> dict[str, Any]:
    """Both signals plus the coverage/unseen-term evidence, computed where measurable.

    ``cosine_score`` is the max MEASURED cosine, or None when no candidate has
    one - never a fabricated 0.0 for an unmeasured signal.
    """
    index = get_active_index().keyword
    cosine_values = [
        float(chunk["vector_score"]) for chunk in chunks
        if chunk.get("vector_score") is not None
    ]
    cosine = max(cosine_values) if cosine_values else None
    rerank_scores = [
        float(chunk["rerank_score"]) for chunk in chunks
        if chunk.get("rerank_score") is not None
    ]
    rerank_top = max(rerank_scores) if rerank_scores else None
    if settings.confidence_signal == "rerank" and rerank_top is not None:
        signal = "rerank"
        score = rerank_top
        high = settings.confidence_high_rerank
        low = settings.confidence_low_rerank
    else:
        # Cosine is the recorded fallback when reranking did not run (for
        # example a vector-only probe); the signal name says which was used.
        signal = "cosine"
        score = cosine
        high = settings.confidence_high_cosine
        low = settings.confidence_low_cosine
    coverage = max(
        (index.term_coverage(question, str(chunk.get("text") or ""))
         for chunk in chunks[:3]),
        default=0.0,
    )
    rare_terms = [
        term for term in sorted(set(keyword_index.tokenize(question)))
        if 0 < index.corpus_df(term) <= settings.confidence_rare_term_df_max
    ]
    return {
        "signal": signal,
        "signal_score": score,
        "high": high,
        "low": low,
        "cosine_score": cosine,
        "rerank_score": rerank_top,
        "coverage": coverage,
        "unseen_terms": index.unseen_query_terms(question),
        "rare_terms": rare_terms,
    }


def _band(evidence: dict[str, Any],
          settings: RetrievalSettings) -> str:
    """Band decision from precomputed evidence (single source of truth)."""
    score = evidence["signal_score"]
    if score is None:
        # No measured signal (for example a lexical-only probe with no
        # computable cosine): refuse instead of inventing a number.
        return "no_match"
    if evidence["unseen_terms"] and score < evidence["high"]:
        # A fabricated feature name appears nowhere in the corpus; only
        # overwhelming evidence can override one unknown token.
        return "no_match"
    if evidence["coverage"] <= settings.confidence_no_match_max_coverage:
        return "no_match"
    if score >= evidence["high"]:
        return "high"
    if (evidence["cosine_score"] is not None
            and evidence["cosine_score"] >= settings.confidence_rescue_min_cosine
            and evidence["coverage"] >= settings.confidence_rescue_min_coverage
            and not evidence["rare_terms"]):
        return "high"
    if score >= evidence["low"]:
        return "low"
    return "no_match"


def classify_confidence(chunks: list[dict[str, Any]], question: str, *,
                        settings: RetrievalSettings | None = None,
                        ) -> str:
    """Map reranked retrieval results to ``high`` / ``low`` / ``no_match``.

    The primary signal is the reranker score (``confidence_signal``,
    explicitly decided); cosine is always computed alongside it for the
    trace. The legacy coverage/unseen-term veto is preserved: a question
    naming something absent from the entire corpus refuses unless the
    semantic evidence is overwhelming, and a top-3 whose IDF-weighted term
    coverage is near zero is keyword-overlap noise, not a match.

    Only ``high`` reaches the generator.
    """
    settings = settings or RetrievalSettings()
    if not chunks:
        return "no_match"
    return _band(_confidence_evidence(chunks, question, settings), settings)


# --- tracing -----------------------------------------------------------------

def _trace_candidate(rank: int, chunk: dict[str, Any]) -> dict[str, Any]:
    rerank = chunk.get("rerank_score")
    vector = chunk.get("vector_score")
    personal = chunk.get("visibility") == "personal"
    return {
        "rank": rank,
        "chunk_id": chunk.get("chunk_id", ""),
        # Personal provenance (file path, heading breadcrumb) is content:
        # redacted because the trace file outlives the TTL-deleted table.
        "doc_id": None if personal else chunk.get("doc_id", ""),
        "section": None if personal else chunk.get("section", ""),
        "url_or_path": None if personal else chunk.get("url_or_path", ""),
        "source_type": chunk.get("source_type", ""),
        "visibility": chunk.get("visibility", ""),
        "vector_rank": chunk.get("vector_rank"),
        "bm25_rank": chunk.get("bm25_rank"),
        "personal_rank": chunk.get("personal_rank"),
        "vector_score": None if vector is None else round(float(vector), 6),
        "bm25_score": round(float(chunk.get("bm25_score") or 0.0), 6),
        "rrf_score": round(float(chunk.get("rrf_score") or 0.0), 6),
        "rerank_score": None if rerank is None else round(float(rerank), 6),
        # Bounded preview, never the full chunk text. Personal content is
        # redacted: its table is TTL-deleted but the trace file is not, so the
        # trace must not outlive the session's data.
        "text_preview": None if personal else str(chunk.get("text") or "")[
            :config.TRACE_TEXT_PREVIEW_CHARS],
    }


def _rounded(value: Any) -> float | None:
    return None if value is None else round(float(value), 6)


def _build_trace_record(*, question: str, active: ActiveIndex,
                        settings: RetrievalSettings, scope: dict | None,
                        where: str, fused: list[dict],
                        reranked_pool: list[dict], final: list[dict],
                        confidence: str, evidence: dict,
                        latency_ms: float,
                        intent_result: intent.Intent | None = None,
                        audience: tuple[str, ...] | None = None,
                        personal_table: str | None = None) -> dict[str, Any]:
    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        # A personal-session query is redacted to a correlation hash: the
        # per-session table is TTL-deleted, the trace file is not.
        "question": (
            "sha256:" + hashlib.sha256(question.encode("utf-8")).hexdigest()[:16]
            if personal_table is not None else question[:500]),
        "generation": active.generation,
        "settings": asdict(settings),
        "scope": scope,
        "filter": where,
        # Intent routing evidence: classification is a hint, never authority.
        # For a personal-session query the matched terms are question-derived
        # and redacted like the question itself.
        "intent": None if intent_result is None else intent_result.intent,
        "intent_terms": ([] if intent_result is None or personal_table is not None
                         else list(intent_result.matched_terms)),
        "audience": None if audience is None else list(audience),
        # Hashed personal table name only: never the raw session id.
        "personal_table": personal_table,
        "candidates": [
            _trace_candidate(rank, chunk)
            for rank, chunk in enumerate(
                fused[:config.TRACE_MAX_CANDIDATES], start=1)
        ],
        "rerank_scores": [
            None if chunk.get("rerank_score") is None
            else round(float(chunk["rerank_score"]), 6)
            for chunk in reranked_pool
        ],
        "final": [chunk["chunk_id"] for chunk in final],
        # Full-fidelity detail for every final chunk, so `final` joins to
        # `candidates` even when a chunk falls past the candidate cap.
        "final_detail": [
            {
                "chunk_id": chunk["chunk_id"],
                "doc_id": (None if chunk.get("visibility") == "personal"
                           else chunk.get("doc_id", "")),
                "section": (None if chunk.get("visibility") == "personal"
                            else chunk.get("section", "")),
                "visibility": chunk.get("visibility", ""),
                "vector_score": _rounded(chunk.get("vector_score")),
                "bm25_score": _rounded(chunk.get("bm25_score")),
                "rrf_score": _rounded(chunk.get("rrf_score")),
                "rerank_score": _rounded(chunk.get("rerank_score")),
            }
            for chunk in final
        ],
        "confidence": confidence,
        "signal": evidence["signal"],
        "signal_score": _rounded(evidence["signal_score"]),
        "cosine_score": _rounded(evidence["cosine_score"]),
        "coverage": round(float(evidence["coverage"]), 6),
        # Question-derived tokens are personal content: redacted for a
        # personal-session query (the trace file outlives the session table).
        "unseen_terms": ([] if personal_table is not None
                         else list(evidence["unseen_terms"])),
        "latency_ms": round(latency_ms, 2),
    }


# --- retrieval ---------------------------------------------------------------

def retrieve(question: str, *, scope: dict | None = None,
             include_company: bool = True,
             audience: str | Iterable[str] | None = None,
             k: int | None = None,
             settings: RetrievalSettings | None = None,
             trace: dict | None = None,
             personal_session_id: str | None = None,
             ) -> list[dict[str, Any]]:
    """Hybrid retrieve -> fuse -> rerank; returns the final top-k chunks.

    Each result carries the stored metadata plus ``vector_score`` (cosine),
    ``bm25_score``, ``rrf_score``, ``rerank_score`` and ``generation``.

    ``personal_session_id`` adds that chat's Personal Conversation Knowledge
    pool (its own RRF list). It is the ONLY way personal rows can enter the
    result: without it no personal table is opened and no personal chunk is
    returned. The id is bounded and hashed into the table name; the raw id is
    never traced.

    ``audience``, when omitted, is derived from the deterministic
    developer/employee intent classification (``rag.intent``); the intent and
    its matched terms are recorded in the trace.

    ``trace``, when given, is filled in place with the bounded trace record
    (also appended to the JSONL trace file unless tracing is disabled in
    ``settings``). The record includes the confidence band, which is
    computed here with the same deterministic classifier callers use.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("retrieve() requires a non-empty question")
    settings = settings or RetrievalSettings()
    started = time.perf_counter()
    normalized = _normalized_scope(scope)
    # Resolved once: raises ScopeNotSupported for a scope the row metadata
    # cannot honour (any restricted tier) before any model or index work.
    source_types = _scope_source_types(normalized, include_company)

    if personal_session_id is not None:
        personal_session_id = personal_store.validate_session_id(
            personal_session_id)
    # Intent routing only fills in an audience the caller did not decide.
    intent_result: intent.Intent | None = None
    if audience is None:
        intent_result = intent.classify_intent_detail(question)
        audience_values: tuple[str, ...] | str | Iterable[str] = \
            intent.audience_filter(intent_result.intent)
    else:
        audience_values = audience
    # Normalize once: generators must not be half-consumed by the filter and
    # then empty in the trace.
    audience_trace: tuple[str, ...] | None = (
        (audience_values,) if isinstance(audience_values, str)
        else tuple(audience_values))
    audience_trace = audience_trace or None

    active = get_active_index()
    where = _scope_filter(scope=normalized, include_company=include_company,
                          audience=audience_values, settings=settings,
                          source_types=source_types)

    query_vector = get_embedder().encode_query(question)
    vector_rows = _vector_pool(active.table, query_vector, where,
                               settings.vector_top_k)
    vector_ids = {metadata.chunk_key(row) for row in vector_rows}

    bm25_hits: list[dict] = []
    if settings.bm25_top_k and settings.keyword_weight > 0.0:
        # Over-fetch the complete ranked list, filter, then cap: denied or
        # other-site rows must never crowd allowed rows out of the top-k.
        for hit in active.keyword.search(question, None):
            row = active.keyword.row_by_id.get(hit["id"], {})
            if _row_matches(row, scope=normalized,
                            include_company=include_company,
                            audience=audience_values, settings=settings,
                            source_types=source_types):
                bm25_hits.append(hit)
                if len(bm25_hits) >= settings.bm25_top_k:
                    break

    personal_rows: list[dict] = []
    personal_table: str | None = None
    if personal_session_id is not None:
        personal_table = personal_store.session_table_name(
            personal_session_id)
        personal_rows = personal_store.search_personal(
            personal_session_id, query_vector,
            top_k=settings.personal_top_k, settings=settings)
        # Defense in depth: the store already prefilters and re-checks.
        personal_rows = [
            row for row in personal_rows
            if str(row.get("session_id") or "") == personal_session_id
        ]

    lexical_cosines = _lexical_cosines(
        query_vector, bm25_hits, vector_ids, active)
    fused = _fuse(vector_rows, bm25_hits, active, settings, lexical_cosines,
                  personal_rows=personal_rows,
                  personal_generation=personal_table)

    pool = fused[:settings.rerank_pool]
    if settings.rerank_enabled and pool:
        scores = get_reranker().rerank(
            question, [chunk["text"] for chunk in pool])
        for chunk, score in zip(pool, scores):
            chunk["rerank_score"] = float(score)
        pool = sorted(
            pool,
            key=lambda c: (c["rerank_score"], c["rrf_score"]),
            reverse=True,
        )

    top_k = settings.rerank_top_k if k is None else k
    final = pool[:max(0, top_k)]

    # Confidence is deterministic and cheap: compute it once here so the
    # trace records the same band the caller will get from
    # classify_confidence (which reuses _band on the same evidence).
    evidence = _confidence_evidence(final, question, settings)
    confidence = _band(evidence, settings)
    latency_ms = (time.perf_counter() - started) * 1000.0

    if trace is not None or settings.trace_enabled:
        record = _build_trace_record(
            question=question, active=active, settings=settings,
            scope=scope, where=where, fused=fused, reranked_pool=pool,
            final=final, confidence=confidence, evidence=evidence,
            latency_ms=latency_ms, intent_result=intent_result,
            audience=audience_trace, personal_table=personal_table)
        if trace is not None:
            trace.update(record)
        if settings.trace_enabled:
            tracing.append_trace(record, settings.trace_dir)

    return final
