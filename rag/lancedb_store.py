"""LanceDB generation store for the RAG rebuild (rag-rebuild-v2).

Mirrors the Chroma generation pattern in rag/generations.py, but for the
LanceDB serving store. Every rebuild writes a NEW table; the active table is
never the target of an overwrite-mode write.

Layout:
  data/lancedb_db/chunks__<gen-id>          one LanceDB table per generation
  data/generations/lancedb/<gen-id>/manifest.json
  data/generations/lancedb/active.json      atomic active pointer
  data/generations/lancedb/revocations.json fail-closed revocation ledger

`data/generations/active.json` belongs to the read-only Chroma rollback and
is NEVER read or written here.

A generation publishes only after its row counts, metadata completeness and
embedding fingerprint verify against the live configuration; the pointer swap
is a single atomic replace. Mismatches fail loud with the generation id and
the reason, never silently serving a mismatched generation.
"""

import hashlib
import json
import math
import re
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

import config
from rag import metadata as metadata_contract

REQUIRED_FINGERPRINT_FIELDS = (
    "model", "revision", "dimensions", "metric",
    "query_instruction", "normalize",
)
# Columns indexed with BTREE scalar indexes on every generation table.
INDEXED_METADATA_COLUMNS = ("site", "audience", "erpnext_version", "visibility")

_GENERATION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


# --- paths -----------------------------------------------------------------

def _checked_id(gen_id: str) -> str:
    """Reject ids that could escape the generations directory or table space."""
    if not isinstance(gen_id, str) or not _GENERATION_ID_RE.match(gen_id):
        raise ValueError(f"invalid generation id {gen_id!r}")
    return gen_id


def _generations_dir() -> Path:
    path = Path(config.LANCEDB_GENERATIONS_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def manifest_path(gen_id: str) -> Path:
    return _generations_dir() / _checked_id(gen_id) / "manifest.json"


def _pointer_path() -> Path:
    return _generations_dir() / config.LANCEDB_ACTIVE_POINTER


def _revocations_path() -> Path:
    return _generations_dir() / "revocations.json"


def generation_table_name(gen_id: str) -> str:
    return f"{config.LANCEDB_TABLE_PREFIX}{_checked_id(gen_id)}"


def _connect():
    import lancedb

    root = Path(config.LANCEDB_DIR)
    root.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(str(root))


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


# --- identifiers and fingerprints -------------------------------------------

def new_generation_id() -> str:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    rand = hashlib.sha256(f"{time.time_ns()}".encode()).hexdigest()[:8]
    return f"lgen-{stamp}-{rand}"


def embedding_fingerprint(model_name: str, dimensions: int, revision: str,
                          query_instruction: str, normalize: bool,
                          metric: str = "cosine") -> dict[str, Any]:
    """Fingerprint record for an embedding configuration.

    Query instruction and normalization are part of the fingerprint: changing
    either silently changes ranking without changing the vector dimension.
    """
    if not isinstance(model_name, str) or not model_name.strip():
        raise ValueError("embedding fingerprint requires a model name")
    if not isinstance(dimensions, int) or isinstance(dimensions, bool) \
            or dimensions <= 0:
        raise ValueError(f"invalid embedding dimensions {dimensions!r}")
    if not isinstance(query_instruction, str):
        raise ValueError("query_instruction must be a string")
    if not isinstance(normalize, bool):
        raise ValueError("normalize must be a bool")
    return {
        "model": model_name,
        "revision": revision or "unknown",
        "dimensions": int(dimensions),
        "metric": metric,
        "query_instruction": query_instruction,
        "normalize": normalize,
    }


def _validate_fingerprint(fingerprint: Mapping) -> dict:
    if not isinstance(fingerprint, Mapping):
        raise ValueError("embedding fingerprint must be a mapping")
    for field in REQUIRED_FINGERPRINT_FIELDS:
        if field not in fingerprint:
            raise ValueError(f"embedding fingerprint missing {field!r}")
    dims = fingerprint["dimensions"]
    if not isinstance(dims, int) or isinstance(dims, bool) or dims <= 0:
        raise ValueError(f"invalid embedding dimensions {dims!r}")
    return dict(fingerprint)


def fingerprint_compatible(stored: Mapping, current: Mapping) -> bool:
    """Strict on model/dimensions/metric/instruction/normalization.

    Revision is enforced when both sides know it (a stored "unknown" never
    blocks legacy data), mirroring rag/generations.py.
    """
    stored, current = dict(stored or {}), dict(current or {})
    for field in ("model", "dimensions", "metric"):
        if stored.get(field) != current.get(field):
            return False
    stored_rev, current_rev = stored.get("revision"), current.get("revision")
    if (stored_rev not in (None, "unknown")
            and current_rev not in (None, "unknown")
            and stored_rev != current_rev):
        return False
    if (stored.get("query_instruction") or "") != \
            (current.get("query_instruction") or ""):
        return False
    if bool(stored.get("normalize")) != bool(current.get("normalize")):
        return False
    return True


# --- writing a generation ----------------------------------------------------

def _validate_vector(vector, dimensions: int, gen_id: str,
                     index: int) -> list[float]:
    if isinstance(vector, (str, bytes)):
        raise ValueError(
            f"Generation {gen_id!r} row {index}: 'vector' must be numeric")
    try:
        values = [float(value) for value in vector]
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Generation {gen_id!r} row {index}: 'vector' is not numeric"
        ) from exc
    if len(values) != dimensions:
        raise ValueError(
            f"Generation {gen_id!r} row {index}: vector has {len(values)} "
            f"dimensions, fingerprint says {dimensions}")
    if not all(math.isfinite(value) for value in values):
        raise ValueError(
            f"Generation {gen_id!r} row {index}: vector has non-finite values")
    return values


def _validate_rows(gen_id: str, rows: Iterable[Mapping],
                   fingerprint: Mapping) -> list[dict]:
    """Validate every row (metadata contract + embedded vector) up front.

    Fails on the FIRST invalid row; a partially valid generation is never
    created.
    """
    if rows is None:
        raise ValueError(f"Generation {gen_id!r}: rows are required")
    dimensions = int(fingerprint["dimensions"])
    validated: list[dict] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(
                f"Generation {gen_id!r} row {index}: row must be a mapping")
        row = dict(row)
        if "vector" not in row or row["vector"] is None:
            raise ValueError(
                f"Generation {gen_id!r} row {index}: missing 'vector'")
        row["vector"] = _validate_vector(
            row["vector"], dimensions, gen_id, index)
        text = row.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(
                f"Generation {gen_id!r} row {index}: field 'text' must be "
                "a non-empty string")
        try:
            metadata_contract.validate_row(row)
        except ValueError as exc:
            raise ValueError(
                f"Generation {gen_id!r} row {index}: {exc}") from exc
        validated.append(row)
    return validated


def _count_source_types(rows: Iterable[Mapping]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        key = str(row["source_type"])
        counts[key] = counts.get(key, 0) + 1
    return counts


def write_generation(gen_id: str, rows: Iterable[Mapping], *,
                     parent: str | None,
                     fingerprint: Mapping,
                     sources: Mapping[str, str],
                     counts: Mapping[str, int]) -> dict[str, Any]:
    """Create a NEW generation table and persist its manifest.

    Refuses an existing generation id or table (never overwrites). Every row
    is validated (metadata contract, vector dimension) before anything is
    written; `counts` must equal the per-source_type counts of `rows`.
    """
    gen_id = _checked_id(gen_id)
    fingerprint = _validate_fingerprint(fingerprint)
    if not isinstance(sources, Mapping):
        raise ValueError("sources must be a mapping")
    sources = {str(key): str(value) for key, value in sources.items()}

    validated = _validate_rows(gen_id, rows, fingerprint)
    if not validated:
        raise ValueError(f"Generation {gen_id!r}: no rows to write")

    actual_counts = _count_source_types(validated)
    expected_counts = {str(key): int(value)
                       for key, value in dict(counts or {}).items()}
    if actual_counts != expected_counts:
        raise ValueError(
            f"Generation {gen_id!r}: count mismatch (rows {actual_counts} "
            f"vs manifest {expected_counts})")

    if parent is not None:
        read_manifest(parent)  # lineage must name a real generation

    path = manifest_path(gen_id)
    if path.exists():
        raise RuntimeError(
            f"Generation {gen_id!r} already has a manifest; "
            "refusing to overwrite it")

    db = _connect()
    table_name = generation_table_name(gen_id)
    if table_name in db.list_tables().tables:
        raise RuntimeError(
            f"Generation {gen_id!r}: table {table_name!r} already exists; "
            "refusing to overwrite it")

    db.create_table(table_name, data=validated, mode="create")
    manifest = {
        "id": gen_id,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "parent": parent,
        "sources": sources,
        "embedding_fingerprint": fingerprint,
        "counts": actual_counts,
        "table": table_name,
        "rows": len(validated),
    }
    try:
        _write_json_atomic(path, manifest)
    except OSError:
        # Never leave a table whose manifest does not exist.
        db.drop_table(table_name)
        raise
    return manifest


# --- reading generations -----------------------------------------------------

def read_manifest(gen_id: str) -> dict[str, Any]:
    path = manifest_path(gen_id)
    if not path.exists():
        raise RuntimeError(f"Unknown LanceDB generation {gen_id!r}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(
            f"Generation {gen_id!r}: unreadable manifest: {exc}") from exc


def open_generation_table(gen_id: str):
    """Open a generation's LanceDB table (fails loud when it is missing)."""
    gen_id = _checked_id(gen_id)
    table_name = generation_table_name(gen_id)
    try:
        return _connect().open_table(table_name)
    except Exception as exc:
        raise RuntimeError(
            f"Generation {gen_id!r}: table {table_name!r} is missing") from exc


def active_generation() -> str | None:
    """Active LanceDB generation id, or None when nothing is published."""
    pointer = _pointer_path()
    if not pointer.exists():
        return None
    try:
        data = json.loads(pointer.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(
            f"Unreadable LanceDB generation pointer: {exc}") from exc
    gen_id = data.get("active")
    if not gen_id:
        raise RuntimeError(
            "LanceDB generation pointer has no active generation")
    return gen_id


# --- publication lifecycle -----------------------------------------------------

def publish_generation(gen_id: str,
                       verify: Callable[[], bool]) -> dict[str, Any]:
    """Activate a staged generation; the pointer swap happens only on True.

    `verify` is a zero-arg callable (normally `verify_generation` bound to the
    live fingerprint). A False result, or an exception, never touches the
    active pointer. Revoked generations are refused.
    """
    manifest = read_manifest(gen_id)
    if is_revoked(gen_id):
        raise RuntimeError(
            f"Generation {gen_id!r} is revoked; publication refused")
    if not callable(verify):
        raise TypeError("verify must be a zero-arg callable")
    if verify() is not True:
        raise RuntimeError(
            f"Generation {gen_id!r} failed publication verification")
    _write_json_atomic(_pointer_path(), {"active": gen_id})
    return manifest


def rollback_generation() -> dict[str, Any]:
    """Reactivate the parent of the active generation (one step back)."""
    active = active_generation()
    if active is None:
        raise RuntimeError("No active LanceDB generation to roll back from")
    parent = read_manifest(active).get("parent")
    if not parent:
        raise RuntimeError(
            f"Generation {active!r} has no parent to roll back to")
    if is_revoked(parent):
        raise RuntimeError(
            f"Generation {parent!r} is revoked; rollback refused")
    parent_manifest = read_manifest(parent)
    _write_json_atomic(_pointer_path(), {"active": parent})
    return parent_manifest


# --- revocation ledger ---------------------------------------------------------

def _read_revocations() -> dict[str, Any]:
    path = _revocations_path()
    if not path.exists():
        return {}
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        # Fail closed: a corrupt ledger must not silently un-revoke anything.
        raise RuntimeError(f"Unreadable revocation ledger: {exc}") from exc
    if not isinstance(record, dict):
        raise RuntimeError("Unreadable revocation ledger: not a mapping")
    return record


def revoke_generation(gen_id: str, reason: str = "acl") -> dict[str, Any]:
    """Retire a generation so it can never be published or rolled back to."""
    read_manifest(gen_id)  # fail loud on unknown generations
    record = _read_revocations()
    record[gen_id] = {
        "reason": str(reason),
        "at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write_json_atomic(_revocations_path(), record)
    return {"id": gen_id, "revoked": True, "reason": str(reason)}


def is_revoked(gen_id: str) -> bool:
    return gen_id in _read_revocations()


# --- verification --------------------------------------------------------------

def _table_source_counts(gen_id: str, table) -> dict[str, int]:
    try:
        column = table.to_lance().to_table(columns=["source_type"])
    except Exception as exc:
        raise RuntimeError(
            f"Generation {gen_id!r}: cannot read 'source_type' column: "
            f"{exc}") from exc
    counts: dict[str, int] = {}
    for value in column.column("source_type").to_pylist():
        key = str(value)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _verify_metadata_completeness(gen_id: str, table) -> None:
    columns = list(metadata_contract.REQUIRED_METADATA)
    try:
        arrow = table.to_lance().to_table(columns=columns)
    except Exception as exc:
        raise RuntimeError(
            f"Generation {gen_id!r}: cannot read metadata columns: "
            f"{exc}") from exc
    for field in columns:
        if field not in arrow.column_names:
            raise RuntimeError(
                f"Generation {gen_id!r}: metadata column {field!r} missing")
        null_count = arrow.column(field).null_count
        if null_count:
            raise RuntimeError(
                f"Generation {gen_id!r}: metadata field {field!r} has "
                f"{null_count} null value(s)")


def verify_generation(gen_id: str,
                      current_fingerprint: Mapping) -> bool:
    """Publication gate: fingerprint, counts, non-emptiness, metadata.

    Returns True only when everything checks out; raises RuntimeError with
    the generation id and the first failure otherwise.
    """
    manifest = read_manifest(gen_id)
    stored = manifest.get("embedding_fingerprint") or {}
    if not fingerprint_compatible(stored, current_fingerprint or {}):
        raise RuntimeError(
            f"Generation {gen_id!r}: embedding fingerprint mismatch "
            f"(stored {stored} vs current {dict(current_fingerprint or {})})")

    table_name = generation_table_name(gen_id)
    if manifest.get("table") != table_name:
        raise RuntimeError(
            f"Generation {gen_id!r}: manifest names table "
            f"{manifest.get('table')!r}, expected {table_name!r}")
    table = open_generation_table(gen_id)

    total = int(table.count_rows())
    if total <= 0:
        raise RuntimeError(f"Generation {gen_id!r}: table is empty")

    expected_counts = {str(key): int(value)
                       for key, value in (manifest.get("counts") or {}).items()}
    actual_counts = _table_source_counts(gen_id, table)
    if actual_counts != expected_counts:
        raise RuntimeError(
            f"Generation {gen_id!r}: count mismatch (actual {actual_counts} "
            f"vs manifest {expected_counts})")

    dimensions = int(stored.get("dimensions") or 0)
    if "vector" not in table.schema.names:
        raise RuntimeError(f"Generation {gen_id!r}: 'vector' column missing")
    vector_type = table.schema.field("vector").type
    list_size = getattr(vector_type, "list_size", None)
    if list_size is not None and list_size != dimensions:
        raise RuntimeError(
            f"Generation {gen_id!r}: vector dimension {list_size} does not "
            f"match fingerprint dimensions {dimensions}")

    _verify_metadata_completeness(gen_id, table)
    return True


# --- metadata indexes and source deletion --------------------------------------

def create_metadata_indexes(table) -> list[str]:
    """BTREE scalar indexes on the ACL/filter columns of a generation table."""
    created = []
    for column in INDEXED_METADATA_COLUMNS:
        if column not in table.schema.names:
            raise ValueError(
                f"metadata index column {column!r} missing from table schema")
        # Pinned lancedb 0.42.1 API (verified 2026-12-07); it warns that
        # create_index(config=...) supersedes it, but the pinned contract and
        # signatures are what this rebuild runs on.
        table.create_scalar_index(column, index_type="BTREE", exist_ok=True)
        created.append(column)
    return created


def _sql_literal(value: str) -> str:
    # DataFusion string literal: single quotes, embedded quote doubled.
    return "'" + value.replace("'", "''") + "'"


def _doc_id_filter(doc_id: str) -> str:
    if not isinstance(doc_id, str) or not doc_id.strip():
        raise ValueError("doc_id must be a non-empty string")
    return f"doc_id = {_sql_literal(doc_id)}"


def count_by_doc_id(table, doc_id: str) -> int:
    """Number of stored rows belonging to one source document."""
    return int(table.count_rows(filter=_doc_id_filter(doc_id)))


def delete_by_doc_id(table, doc_id: str) -> int:
    """Delete 100% of a source's rows; returns how many were removed.

    Re-counts after the delete and fails loud if any row survived, so a
    registry record is never marked deleted while chunks linger.
    """
    before = count_by_doc_id(table, doc_id)
    if before == 0:
        return 0
    table.delete(_doc_id_filter(doc_id))
    remaining = count_by_doc_id(table, doc_id)
    if remaining:
        raise RuntimeError(
            f"Source deletion incomplete for doc_id {doc_id!r}: "
            f"{remaining} of {before} rows remain")
    return before
