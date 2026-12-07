"""Knowledge-registry inference API for the RAG rebuild (rag-rebuild-v2).

Company-knowledge administration endpoints backed by the LanceDB generation
store (RAG_REBUILD_SPEC.md §3A/§3C, design D1/D7/D9):

    GET  /knowledge/status   active generation, rows, counts, fingerprint
    POST /knowledge/delete   drop 100% of one doc_id
    POST /knowledge/ingest   chunk/embed documents and replace their doc_ids
    POST /knowledge/reindex  the same for exactly one document

Every mutation clones the ACTIVE generation into a NEW table, rebuilds its
metadata indexes, verifies it against the live embedding fingerprint and
publishes it by atomic pointer swap; the active table is never the target of
a write (design D1). Personal knowledge has its own scope path and is refused
here: nothing personal may enter the company table (design D7).

Auth is the existing ``ServiceAuthMiddleware`` in service/main.py; this
router adds no second scheme. Every failure is a bounded detail code, never
a traceback, and no secret (the LiteLLM key included) is read or returned.
"""

from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ingestion.chunking import chunk_markdown
from rag import lancedb_store, metadata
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

# Markdown chunking for ingested documents (Phase 2 defaults; the evaluation
# sweeps tune these through recorded configuration, never per request).
CHUNK_SIZE_TOKENS = 500
CHUNK_OVERLAP_TOKENS = 50
MIN_CHUNK_CHARS = 50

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

def _validated_metadata(meta: dict) -> dict:
    """Bound-check caller metadata; personal rows belong to the other scope."""
    result = dict(meta)
    if result.get("visibility") == "personal":
        raise HTTPException(
            status_code=422, detail="personal_scope_not_supported")
    if len(result) > MAX_METADATA_FIELDS:
        raise HTTPException(status_code=422, detail="invalid_metadata")
    for key, value in result.items():
        if (not isinstance(key, str) or not key
                or len(key) > MAX_METADATA_KEY_CHARS
                or any(ord(char) < 32 for char in key)
                or (isinstance(value, str)
                    and len(value) > MAX_METADATA_VALUE_CHARS)):
            raise HTTPException(status_code=422, detail="invalid_metadata")
    return result


def _code_row(text: str, meta: dict) -> dict:
    """Code arrives already symbol-chunked: accepted as-is, one row.

    A code document without an explicit section falls back to its symbol so
    the metadata contract (every chunk traces to a section) still holds.
    """
    row = {**meta, "text": text}
    row["section"] = str(meta.get("section") or meta.get("symbol") or "(module)")
    return row


def _rows_for_documents(
        documents: list[KnowledgeDocument]) -> tuple[list[dict], list[str]]:
    """Chunk, validate and embed every document; returns (rows, doc_ids)."""
    rows: list[dict] = []
    doc_ids: list[str] = []
    seen: set[str] = set()
    for document in documents:
        meta = _validated_metadata(document.metadata)
        doc_id = str(meta.get("doc_id") or "")
        if not doc_id.strip():
            raise HTTPException(status_code=422, detail="invalid_metadata")
        if doc_id in seen:
            raise HTTPException(status_code=422, detail="duplicate_doc_id")
        seen.add(doc_id)
        doc_ids.append(doc_id)
        meta = {
            **meta,
            "doc_id": doc_id,
            "document_id": doc_id,
            "ref_doc_id": doc_id,
            "hash": metadata.hash_text(document.text),
        }
        if meta.get("source_type") == "code":
            chunk_rows = [_code_row(document.text, meta)]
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
            rows.append(row)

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
    return rows, doc_ids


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
    """Re-embed one document's stored chunks with the current embedding config.

    Needs only the doc_id: the text and metadata are read back from the active
    generation, re-embedded (for example after an embedding change) and
    published as a new generation. The active generation is never mutated.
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
