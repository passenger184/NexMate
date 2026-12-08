"""Knowledge-registry inference API for the RAG rebuild (rag-rebuild-v2).

Company-knowledge administration endpoints backed by the LanceDB generation
store (RAG_REBUILD_SPEC.md §3A/§3C, design D1/D7/D9):

    GET  /knowledge/status   active generation, rows, counts, fingerprint
    POST /knowledge/delete   drop 100% of one doc_id
    POST /knowledge/ingest   chunk/embed documents and replace their doc_ids
    POST /knowledge/reindex  the same for exactly one document
    POST /knowledge/personal/ingest       write Personal Conversation Knowledge
    DELETE /knowledge/personal/{session}  drop one chat's personal table

Every mutation clones the ACTIVE generation into a NEW table, rebuilds its
metadata indexes, verifies it against the live embedding fingerprint and
publishes it by atomic pointer swap; the active table is never the target of
a write (design D1). Personal knowledge has its own scope path and is refused
in the company ingest: nothing personal may enter the company table (design
D7). The personal endpoints write only to the per-session table in
``rag.personal_store`` and never touch the company generation.

Auth is the existing ``ServiceAuthMiddleware`` in service/main.py; this
router adds no second scheme. Every failure is a bounded detail code, never
a traceback, and no secret (the LiteLLM key included) is read or returned.
"""

from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

import config
from ingestion.chunking import chunk_code, chunk_markdown
from rag import lancedb_store, metadata, personal_store
from rag.embedder import get_embedder

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

# --- request bounds (a synchronous request must stay bounded) -----------------
MAX_DOCUMENTS_PER_REQUEST = 200
MAX_REQUEST_TEXT_BYTES = 8 * 1024 * 1024
MAX_TEXT_CHARS_PER_DOCUMENT = MAX_REQUEST_TEXT_BYTES
MAX_DOC_ID_CHARS = 2048
MAX_METADATA_FIELDS = 40
MAX_METADATA_KEY_CHARS = 128
MAX_METADATA_VALUE_CHARS = 8192
# The delete path carries the session id in the URL; the same bound as the
# store applies (the store re-validates it).
MAX_SESSION_ID_CHARS = config.PERSONAL_MAX_SESSION_ID_CHARS
# Code documents are chunked at symbol boundaries; bound the raw file so one
# request cannot hand the chunker an unbounded source.
MAX_CODE_TEXT_BYTES = 2 * 1024 * 1024

# Markdown chunking for ingested documents (Phase 2 defaults; the evaluation
# sweeps tune these through recorded configuration, never per request).
CHUNK_SIZE_TOKENS = 500
CHUNK_OVERLAP_TOKENS = 50
MIN_CHUNK_CHARS = 50
# Code chunking budget (RAG_REBUILD_SPEC.md §4: symbol chunks, 100-400 tokens).
CODE_CHUNK_MAX_TOKENS = 400

# --- read-endpoint bounds -----------------------------------------------------
DEFAULT_SOURCES_LIMIT = 100
MAX_SOURCES_LIMIT = 500
DEFAULT_CHUNKS_LIMIT = 20
MAX_CHUNKS_LIMIT = 100
CHUNK_PREVIEW_CHARS = 400

# Source types that are site-bound company knowledge (§3C). Public docs may
# keep an empty site; company docs and code always name their owning site.
COMPANY_SITE_SOURCE_TYPES = frozenset({"company_doc", "code"})

# One company-table mutation at a time: clone -> publish reads the active
# pointer and swaps it, so concurrent mutations in this process must not lose
# each other's update.
_MUTATION_LOCK = threading.Lock()

MetadataValue = str | int | float | bool | None


# --- bounded request/response models ------------------------------------------

class KnowledgeDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS_PER_DOCUMENT)
    metadata: dict[str, MetadataValue]


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    documents: list[KnowledgeDocument] = Field(
        default_factory=list, max_length=MAX_DOCUMENTS_PER_REQUEST)


class DeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(min_length=1, max_length=MAX_DOC_ID_CHARS)


class ReindexRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(min_length=1, max_length=MAX_DOC_ID_CHARS)


class PersonalIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=MAX_SESSION_ID_CHARS)
    documents: list[KnowledgeDocument] = Field(
        default_factory=list, max_length=MAX_DOCUMENTS_PER_REQUEST)


class PersonalIngestResponse(BaseModel):
    table: str
    rows: int


class PersonalDeleteResponse(BaseModel):
    table: str
    deleted: bool


class StatusResponse(BaseModel):
    generation: str
    rows: int
    counts: dict[str, int]
    fingerprint: dict
    site_scope: list[str] | None = None


class DeleteResponse(BaseModel):
    generation: str
    deleted_rows: int


class IngestResponse(BaseModel):
    generation: str
    rows: int
    counts: dict[str, int]


class SourceSummary(BaseModel):
    doc_id: str
    source_type: str
    site: str
    visibility: str
    audience: str
    erpnext_version: str
    chunks: int
    hash: str


class SourcesResponse(BaseModel):
    generation: str
    total: int
    sources: list[SourceSummary]


class ChunkPreview(BaseModel):
    section: str
    url_or_path: str
    preview: str


class ChunksResponse(BaseModel):
    doc_id: str
    total: int
    chunks: list[ChunkPreview]


# --- generation helpers -------------------------------------------------------

def _active_generation() -> str | None:
    try:
        return lancedb_store.active_generation()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503, detail="generation_unavailable") from exc


def _require_active_generation() -> str:
    active = _active_generation()
    if active is None:
        raise HTTPException(status_code=409, detail="no_active_generation")
    return active


def _current_fingerprint() -> dict:
    try:
        return get_embedder().fingerprint()
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="embedding_unavailable") from exc


def _stage_and_publish(active: str, *, drop_doc_ids: list[str],
                       replace_rows: list[dict] | None) -> dict:
    """Clone the active generation, index/verify it, then publish it.

    The active table is only read (by the clone); a failed verification
    leaves the pointer untouched.
    """
    fingerprint = _current_fingerprint()
    try:
        parent = lancedb_store.read_manifest(active)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503, detail="generation_unavailable") from exc
    if not lancedb_store.fingerprint_compatible(
            parent.get("embedding_fingerprint") or {}, fingerprint):
        raise HTTPException(
            status_code=409, detail="embedding_fingerprint_mismatch")

    new_id = lancedb_store.new_generation_id()
    try:
        manifest = lancedb_store.clone_generation(
            active, new_id, drop_doc_ids=drop_doc_ids,
            replace_rows=replace_rows)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="knowledge_update_failed") from exc

    try:
        table = lancedb_store.open_generation_table(new_id)
        lancedb_store.create_metadata_indexes(table)
        lancedb_store.verify_generation(new_id, fingerprint)
        lancedb_store.publish_generation(
            new_id,
            lambda: lancedb_store.verify_generation(new_id, fingerprint))
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="knowledge_publish_failed") from exc
    return manifest


def _site_scope(table) -> list[str]:
    if "site" not in table.schema.names:
        return []
    column = table.to_lance().to_table(columns=["site"]).column("site")
    return sorted({str(value) for value in column.to_pylist() if value})


# --- document validation and row building ------------------------------------

def _bounded_metadata(meta: dict) -> dict:
    """Enforce the per-request metadata size bounds (shared by both scopes)."""
    if len(meta) > MAX_METADATA_FIELDS:
        raise HTTPException(status_code=422, detail="invalid_metadata")
    for key, value in meta.items():
        if (not isinstance(key, str) or not key
                or len(key) > MAX_METADATA_KEY_CHARS
                or any(ord(char) < 32 for char in key)
                or (isinstance(value, str)
                    and len(value) > MAX_METADATA_VALUE_CHARS)):
            raise HTTPException(status_code=422, detail="invalid_metadata")
    return meta


def _validated_metadata(meta: dict) -> dict:
    """Bound-check caller metadata and enforce the company-scope contract.

    Personal rows belong to the per-session personal scope (Phase 4), so they
    are refused here (RAG_REBUILD_SPEC.md §3C). Company rows must name their
    owning site: a non-empty ``site`` for ``company_doc``/``code`` rows. Public
    docs may keep an empty site. The authenticated Frappe caller derives the
    site from the session and sets the row metadata; this service does not
    compare it to a process-wide configured site, and the query-time site
    filter (Phase 4) is the enforcement point. A ``session_id`` is a
    personal-scope marker and is refused in the company table.
    """
    result = dict(meta)
    if result.get("visibility") == "personal":
        raise HTTPException(
            status_code=422, detail="personal_scope_not_supported")
    if result.get("session_id") not in (None, ""):
        raise HTTPException(status_code=422, detail="session_id_not_allowed")
    if result.get("source_type") in COMPANY_SITE_SOURCE_TYPES:
        site = result.get("site")
        if not isinstance(site, str) or not site.strip():
            raise HTTPException(
                status_code=422, detail="company_site_required")
    return _bounded_metadata(result)


def _validated_personal_metadata(meta: dict, session_id: str) -> dict:
    """Personal-scope metadata: personal visibility, the caller's session.

    Company metadata is refused: a row destined for the personal table may
    not claim company visibility, and a session id that differs from the
    authenticated caller's is a cross-session write attempt.
    """
    result = dict(meta)
    if result.get("visibility") not in (None, "personal"):
        raise HTTPException(
            status_code=422, detail="personal_visibility_required")
    existing = result.get("session_id")
    if existing not in (None, "") and existing != session_id:
        raise HTTPException(status_code=422, detail="session_id_mismatch")
    result["visibility"] = "personal"
    result["session_id"] = session_id
    return _bounded_metadata(result)


def _code_chunk_rows(text: str, meta: dict, doc_id: str) -> list[dict]:
    """Symbol-per-chunk rows for a code document (never one row per file).

    The chunker owns ``symbol``/``file``/``lang`` per chunk; ``section`` is the
    symbol (``"(module)"`` for module-level spans) so every row still traces to
    a section. The raw file is bounded before chunking.
    """
    if len(text.encode("utf-8")) > MAX_CODE_TEXT_BYTES:
        raise HTTPException(status_code=413, detail="code_document_too_large")
    try:
        chunks = chunk_code(text, path=doc_id, max_tokens=CODE_CHUNK_MAX_TOKENS)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid_document") from exc
    rows = []
    for chunk in chunks:
        row = {**meta, **chunk}
        row["section"] = str(chunk.get("symbol") or "(module)")
        rows.append(row)
    return rows


def _prepare_metadata(document: KnowledgeDocument, meta: dict) -> tuple[str, dict]:
    """Stamp document identity + content hash on one document's metadata."""
    doc_id = str(meta.get("doc_id") or "")
    if not doc_id.strip():
        raise HTTPException(status_code=422, detail="invalid_metadata")
    return doc_id, {
        **meta,
        "doc_id": doc_id,
        "document_id": doc_id,
        "ref_doc_id": doc_id,
        "hash": metadata.hash_text(document.text),
    }


def _chunk_rows(document: KnowledgeDocument, meta: dict) -> list[dict]:
    """Chunk one document (markdown or code) and validate every row."""
    doc_id = meta["doc_id"]
    if meta.get("source_type") == "code":
        chunk_rows = _code_chunk_rows(document.text, meta, doc_id)
    else:
        try:
            chunk_rows = chunk_markdown(
                document.text, meta,
                chunk_size_tokens=CHUNK_SIZE_TOKENS,
                overlap_tokens=CHUNK_OVERLAP_TOKENS,
                min_chars=MIN_CHUNK_CHARS)
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="invalid_document") from exc
    if not chunk_rows:
        raise HTTPException(
            status_code=422, detail="document_produced_no_chunks")
    for row in chunk_rows:
        row["doc_id"] = doc_id
        row["document_id"] = doc_id
        row["ref_doc_id"] = doc_id
        row["hash"] = meta["hash"]
        try:
            metadata.validate_row(row)
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="invalid_metadata") from exc
    return chunk_rows


def _embed_rows(rows: list[dict]) -> list[dict]:
    """Embed every chunk text in one batch; fails bounded, never silently."""
    try:
        vectors = get_embedder().encode_documents(
            [row["text"] for row in rows])
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="embedding_unavailable") from exc
    if len(vectors) != len(rows):
        raise HTTPException(status_code=503, detail="embedding_unavailable")
    for row, vector in zip(rows, vectors):
        row["vector"] = vector
    return rows


def _rows_for_documents(
        documents: list[KnowledgeDocument]) -> tuple[list[dict], list[str]]:
    """Chunk, validate and embed every company document; (rows, doc_ids)."""
    rows: list[dict] = []
    doc_ids: list[str] = []
    seen: set[str] = set()
    for document in documents:
        meta = _validated_metadata(document.metadata)
        doc_id, meta = _prepare_metadata(document, meta)
        if doc_id in seen:
            raise HTTPException(status_code=422, detail="duplicate_doc_id")
        seen.add(doc_id)
        doc_ids.append(doc_id)
        rows.extend(_chunk_rows(document, meta))
    return _embed_rows(rows), doc_ids


def _personal_rows_for_documents(
        session_id: str,
        documents: list[KnowledgeDocument]) -> list[dict]:
    """Chunk, validate and embed personal documents; rows stay personal.

    Nothing here can reach the company generation: metadata is forced to
    ``visibility="personal"`` with the caller's session id, and the rows are
    written by ``personal_store`` to the per-session table only.
    """
    rows: list[dict] = []
    seen: set[str] = set()
    for document in documents:
        meta = _validated_personal_metadata(document.metadata, session_id)
        doc_id, meta = _prepare_metadata(document, meta)
        if doc_id in seen:
            raise HTTPException(status_code=422, detail="duplicate_doc_id")
        seen.add(doc_id)
        rows.extend(_chunk_rows(document, meta))
    return _embed_rows(rows)


# --- endpoints -----------------------------------------------------------------

@router.get("/status", response_model=StatusResponse)
def knowledge_status() -> StatusResponse:
    """Active company generation summary; fails loud when none is published."""
    active = _active_generation()
    if active is None:
        raise HTTPException(status_code=503, detail="no_active_generation")
    try:
        manifest = lancedb_store.read_manifest(active)
        table = lancedb_store.open_generation_table(active)
        rows = int(table.count_rows())
        site_scope = _site_scope(table)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="generation_unavailable") from exc
    return StatusResponse(
        generation=active,
        rows=rows,
        counts={str(key): int(value)
                for key, value in (manifest.get("counts") or {}).items()},
        fingerprint=dict(manifest.get("embedding_fingerprint") or {}),
        site_scope=site_scope,
    )


@router.post("/delete", response_model=DeleteResponse)
def knowledge_delete(req: DeleteRequest) -> DeleteResponse:
    """Delete 100% of a source's chunks by cloning without its doc_id."""
    if not req.doc_id.strip():
        raise HTTPException(status_code=422, detail="invalid_doc_id")
    with _MUTATION_LOCK:
        active = _require_active_generation()
        try:
            table = lancedb_store.open_generation_table(active)
            existing = lancedb_store.count_by_doc_id(table, req.doc_id)
            total = int(table.count_rows())
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="generation_unavailable") from exc
        if existing == 0:
            raise HTTPException(status_code=404, detail="document_not_found")
        if existing >= total:
            # A zero-row generation can never be verified/published.
            raise HTTPException(
                status_code=409, detail="cannot_delete_last_document")
        manifest = _stage_and_publish(
            active, drop_doc_ids=[req.doc_id], replace_rows=None)
    return DeleteResponse(generation=manifest["id"], deleted_rows=existing)


@router.post("/ingest", response_model=IngestResponse)
def knowledge_ingest(req: IngestRequest) -> IngestResponse:
    """Chunk, embed and (re)index company documents into a new generation."""
    documents = list(req.documents)
    if not documents:
        raise HTTPException(status_code=422, detail="empty_documents")
    total_bytes = sum(
        len(document.text.encode("utf-8")) for document in documents)
    if total_bytes > MAX_REQUEST_TEXT_BYTES:
        raise HTTPException(status_code=413, detail="documents_too_large")

    _require_active_generation()  # fail fast before the GPU work
    rows, doc_ids = _rows_for_documents(documents)

    with _MUTATION_LOCK:
        # Re-read under the lock: a concurrent request may have published a
        # new active generation while this one was embedding.
        active = _require_active_generation()
        manifest = _stage_and_publish(
            active, drop_doc_ids=doc_ids, replace_rows=rows)
    return IngestResponse(
        generation=manifest["id"],
        rows=int(manifest["rows"]),
        counts={str(key): int(value)
                for key, value in (manifest.get("counts") or {}).items()},
    )


@router.post("/reindex", response_model=IngestResponse)
def knowledge_reindex(req: ReindexRequest) -> IngestResponse:
    """Re-embed one document's stored chunks with the CURRENT configuration.

    Needs only the doc_id: the text and metadata are read back from the active
    generation and re-embedded with the embedding configuration loaded right
    now (for example after a local model-cache repair). It never migrates a
    generation to a different embedding configuration: a changed embedding
    model, dimension, metric, query instruction or normalization is refused
    by the fingerprint guard with 409 (embedding_fingerprint_mismatch) before
    anything is staged. The active generation is never mutated.
    """
    if not req.doc_id.strip():
        raise HTTPException(status_code=422, detail="invalid_doc_id")
    with _MUTATION_LOCK:
        active = _require_active_generation()
        try:
            table = lancedb_store.open_generation_table(active)
            stored = lancedb_store.rows_for_doc_id(table, req.doc_id)
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="generation_unavailable") from exc
        if not stored:
            raise HTTPException(status_code=404, detail="document_not_found")
        try:
            vectors = get_embedder().encode_documents(
                [str(row.get("text") or "") for row in stored])
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="embedding_unavailable") from exc
        if len(vectors) != len(stored):
            raise HTTPException(status_code=503, detail="embedding_unavailable")
        rows = [{**row, "vector": vector}
                for row, vector in zip(stored, vectors)]
        for row in rows:
            try:
                metadata.validate_row(row)
            except ValueError as exc:
                raise HTTPException(
                    status_code=503, detail="generation_unavailable") from exc
        manifest = _stage_and_publish(
            active, drop_doc_ids=[req.doc_id], replace_rows=rows)
    return IngestResponse(
        generation=manifest["id"],
        rows=int(manifest["rows"]),
        counts={str(key): int(value)
                for key, value in (manifest.get("counts") or {}).items()},
    )


# --- personal conversation knowledge (Phase 4, design D7) ---------------------

@router.post("/personal/ingest", response_model=PersonalIngestResponse)
def knowledge_personal_ingest(
        req: PersonalIngestRequest) -> PersonalIngestResponse:
    """Write one chat's personal documents to its ephemeral session table.

    Independent of the company scope: no active company generation is
    required, and the company generation is never read or written. Metadata
    is forced to personal visibility with the caller's session id; company
    metadata is refused. The response names the hashed table, never the raw
    session id.
    """
    try:
        session_id = personal_store.validate_session_id(req.session_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="invalid_session_id") from exc
    documents = list(req.documents)
    if not documents:
        raise HTTPException(status_code=422, detail="empty_documents")
    total_bytes = sum(
        len(document.text.encode("utf-8")) for document in documents)
    if total_bytes > MAX_REQUEST_TEXT_BYTES:
        raise HTTPException(status_code=413, detail="documents_too_large")

    fingerprint = _current_fingerprint()  # fail fast before chunking
    rows = _personal_rows_for_documents(session_id, documents)
    try:
        result = personal_store.write_personal_rows(
            session_id, rows, fingerprint=fingerprint)
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="invalid_personal_rows") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="personal_store_failed") from exc
    return PersonalIngestResponse(table=result["table"], rows=result["rows"])


@router.delete("/personal/{session_id}", response_model=PersonalDeleteResponse)
def knowledge_personal_delete(session_id: str) -> PersonalDeleteResponse:
    """Drop one chat's personal table (idempotent) and its TTL sidecar."""
    try:
        session_id = personal_store.validate_session_id(session_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="invalid_session_id") from exc
    try:
        table = personal_store.session_table_name(session_id)
        deleted = personal_store.delete_personal_session(session_id)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="personal_store_failed") from exc
    return PersonalDeleteResponse(table=table, deleted=deleted)


# --- read endpoints for the registry dashboard ---------------------------------

@router.get("/sources", response_model=SourcesResponse)
def knowledge_sources(
        limit: int = DEFAULT_SOURCES_LIMIT,
        offset: int = 0) -> SourcesResponse:
    """Company knowledge sources aggregated per doc_id from the active table.

    One entry per doc_id (chunks = its row count; hash = the source hash its
    rows share), ordered by doc_id and paginated by ``offset``/``limit``.
    """
    if limit < 1 or limit > MAX_SOURCES_LIMIT or offset < 0:
        raise HTTPException(status_code=422, detail="invalid_bounds")
    active = _active_generation()
    if active is None:
        raise HTTPException(status_code=503, detail="no_active_generation")
    try:
        table = lancedb_store.open_generation_table(active)
        arrow = table.to_lance().to_table(columns=[
            "doc_id", "source_type", "site", "visibility", "audience",
            "erpnext_version", "hash"])
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="generation_unavailable") from exc

    aggregated: dict[str, SourceSummary] = {}
    for row in arrow.to_pylist():
        doc_id = str(row.get("doc_id") or "")
        if not doc_id:
            continue
        entry = aggregated.get(doc_id)
        if entry is None:
            entry = SourceSummary(
                doc_id=doc_id,
                source_type=str(row.get("source_type") or ""),
                site=str(row.get("site") or ""),
                visibility=str(row.get("visibility") or ""),
                audience=str(row.get("audience") or ""),
                erpnext_version=str(row.get("erpnext_version") or ""),
                chunks=0,
                hash=str(row.get("hash") or ""),
            )
            aggregated[doc_id] = entry
        entry.chunks += 1

    ordered = [aggregated[key] for key in sorted(aggregated)]
    return SourcesResponse(
        generation=active,
        total=len(ordered),
        sources=ordered[offset:offset + limit],
    )


@router.get("/chunks", response_model=ChunksResponse)
def knowledge_chunks(
        doc_id: str = "",
        limit: int = DEFAULT_CHUNKS_LIMIT) -> ChunksResponse:
    """First ``limit`` stored chunks of one source, previewed for the dashboard."""
    if not doc_id.strip():
        raise HTTPException(status_code=422, detail="invalid_doc_id")
    if limit < 1 or limit > MAX_CHUNKS_LIMIT:
        raise HTTPException(status_code=422, detail="invalid_bounds")
    active = _active_generation()
    if active is None:
        raise HTTPException(status_code=503, detail="no_active_generation")
    try:
        table = lancedb_store.open_generation_table(active)
        rows = lancedb_store.rows_for_doc_id(table, doc_id)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="generation_unavailable") from exc
    if not rows:
        raise HTTPException(status_code=404, detail="document_not_found")
    return ChunksResponse(
        doc_id=doc_id,
        total=len(rows),
        chunks=[ChunkPreview(
            section=str(row.get("section") or ""),
            url_or_path=str(row.get("url_or_path") or ""),
            preview=str(row.get("text") or "")[:CHUNK_PREVIEW_CHARS],
        ) for row in rows[:limit]],
    )

