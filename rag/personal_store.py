"""Personal Conversation Knowledge store (rag-rebuild-v2 Phase 4).

Personal attachments live in an ephemeral LanceDB table per chat, named by a
one-way hash of the session id::

    data/lancedb_db/personal__<sha256(session_id)[:16]>
    data/generations/lancedb/personal/personal__<hash>.json   TTL sidecar

Design D7 / RAG_REBUILD_SPEC.md §3C:

- A personal row is ``visibility = "personal"`` and carries its
  ``session_id``; it is never written to a company generation table
  (``rag.lancedb_store`` refuses personal rows there, and this module refuses
  company rows here).
- The table name is a hash, never the raw session id: a session id is a
  person-linked identifier and must not become a path or table name. Every
  table-name input is re-validated against the ``personal__<16 hex>`` shape,
  so no caller-supplied name can traverse out of the LanceDB directory.
- Reads ALWAYS filter ``session_id = '<caller>'`` inside the query
  (``prefilter=True``) even though the table is already per-session: defense
  in depth, so a row written by a bug or a stale table can never cross a
  session boundary.
- TTL: each table has a sidecar JSON with its last write/access time; a
  bounded purge drops tables untouched for ``config.PERSONAL_TTL_HOURS``.
  Purge runs on every personal write and read.


Session key: the personal table is named by the session id, which the
chat path takes from the Frappe-owned conversation id. Frappe names
conversations with a per-site global series (`NM-#####`), so ids are unique
on a served site; a future change to a per-user series must not break that
uniqueness assumption."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import config
from rag import lancedb_store, metadata

# Columns read back from a personal table for a vector hit (the vector itself
# is never needed after search; ``_distance`` is explicit, not autoprojected).
_SELECT_COLUMNS = tuple(metadata.REQUIRED_METADATA) + ("text", "session_id")

# Session ids are free-form but bounded: printable, trimmed, no NUL/control
# characters, at most config.PERSONAL_MAX_SESSION_ID_CHARS characters.
_MAX_SESSION_ID_CHARS_DEFAULT = 200

# One personal-table operation at a time in this process: purge drops tables
# while write/read open them, so they must not interleave.
_PERSONAL_LOCK = threading.Lock()

_HEX16_RE = re.compile(r"^[0-9a-f]{16}$")


def _max_session_id_chars() -> int:
    return int(getattr(config, "PERSONAL_MAX_SESSION_ID_CHARS",
                       _MAX_SESSION_ID_CHARS_DEFAULT))


# --- session and table identifiers ------------------------------------------

def validate_session_id(session_id: Any) -> str:
    """Bound-check a session id; returns it unchanged.

    Raises ``ValueError`` for anything that is not a bounded, printable,
    trimmed string. The id is never used as a path or table name directly
    (it is hashed), but it is interpolated into the SQL prefilter, so NUL and
    control characters are refused outright.
    """
    if not isinstance(session_id, str):
        raise ValueError("session_id must be a string")
    if not session_id or session_id != session_id.strip():
        raise ValueError("session_id must be a non-empty, trimmed string")
    limit = _max_session_id_chars()
    if len(session_id) > limit:
        raise ValueError(
            f"session_id exceeds the {limit}-character bound")
    for char in session_id:
        if ord(char) < 32 or ord(char) == 127:
            raise ValueError(
                "session_id must not contain control characters")
    try:
        session_id.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("session_id must be valid UTF-8 text") from exc
    return session_id


def _table_prefix() -> str:
    prefix = str(getattr(config, "PERSONAL_TABLE_PREFIX", "personal__"))
    if (not prefix or "/" in prefix or "\\" in prefix or ".." in prefix
            or "\x00" in prefix):
        raise ValueError(f"invalid personal table prefix {prefix!r}")
    return prefix


def checked_table_name(table_name: Any) -> str:
    """Validate a personal table name; it can never name a company table."""
    if not isinstance(table_name, str):
        raise ValueError("personal table name must be a string")
    prefix = _table_prefix()
    if not table_name.startswith(prefix):
        raise ValueError(
            f"invalid personal table name {table_name!r}: must start with "
            f"{prefix!r}")
    suffix = table_name[len(prefix):]
    if not _HEX16_RE.match(suffix):
        raise ValueError(
            f"invalid personal table name {table_name!r}: suffix must be "
            "16 lowercase hex characters")
    return table_name


def session_table_name(session_id: Any) -> str:
    """Deterministic hashed table name for one chat session."""
    session_id = validate_session_id(session_id)
    digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]
    return checked_table_name(f"{_table_prefix()}{digest}")


# --- paths and the LanceDB handle --------------------------------------------

def _sidecar_dir() -> Path:
    path = Path(config.PERSONAL_SIDECAR_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sidecar_path(table_name: str) -> Path:
    table_name = checked_table_name(table_name)
    root = _sidecar_dir().resolve()
    path = (root / f"{table_name}.json").resolve()
    # checked_table_name already forbids separators, but resolving and
    # re-checking the parent is the property that matters, not the regex.
    if path.parent != root:
        raise ValueError("personal sidecar path escapes its directory")
    return path


def _connect():
    import lancedb

    root = Path(config.LANCEDB_DIR)
    root.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(str(root))


def _table_names(db) -> list[str]:
    return list(db.list_tables().tables)


# --- sidecar timestamps -------------------------------------------------------

def _as_utc(value: datetime | float | int | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(float(value), timezone.utc)
    raise ValueError("now must be a datetime, epoch seconds or None")


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True),
                   encoding="utf-8")
    tmp.replace(path)


def _read_sidecar(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _record_timestamp(record: Mapping) -> datetime | None:
    for key in ("last_access_utc", "last_write_utc", "created_utc"):
        raw = record.get(key)
        if not isinstance(raw, str) or not raw:
            continue
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            continue
        return _as_utc(parsed)
    return None


def _touch_sidecar(table_name: str, *, write: bool,
                   fingerprint: Mapping | None = None) -> None:
    path = _sidecar_path(table_name)
    stamp = _as_utc(None).isoformat(timespec="seconds")
    record = _read_sidecar(path) or {}
    record.setdefault("created_utc", stamp)
    record["table"] = table_name
    record["last_access_utc"] = stamp
    if write:
        record["last_write_utc"] = stamp
    if fingerprint is not None:
        record["embedding_fingerprint"] = dict(fingerprint)
    _write_json_atomic(path, record)


def _check_embedding_fingerprint(table_name: str,
                                 fingerprint: Mapping) -> None:
    """Refuse to append vectors from a different embedding configuration.

    The company generation has the same guard at publication; a personal
    table silently mixing two embedding spaces would make cosine scores
    meaningless. A missing sidecar (crash) accepts and records the current
    configuration.
    """
    record = _read_sidecar(_sidecar_path(table_name)) or {}
    stored = record.get("embedding_fingerprint")
    if isinstance(stored, dict) and not lancedb_store.fingerprint_compatible(
            stored, fingerprint):
        raise ValueError(
            f"personal table {table_name!r} was written with an incompatible "
            "embedding configuration; refusing to append")


def _check_query_dimensions(table_name: str, dimensions: int) -> None:
    record = _read_sidecar(_sidecar_path(table_name)) or {}
    stored = record.get("embedding_fingerprint")
    stored_dims = stored.get("dimensions") if isinstance(stored, dict) else None
    if isinstance(stored_dims, int) and stored_dims != dimensions:
        raise ValueError(
            f"query vector has {dimensions} dimensions but personal table "
            f"{table_name!r} was written with {stored_dims}")


def _delete_sidecar(table_name: str) -> bool:
    path = _sidecar_path(table_name)
    if not path.exists():
        return False
    path.unlink()
    return True


# --- TTL purge ----------------------------------------------------------------

def ttl_hours(settings: Any = None) -> float:
    """TTL from a duck-typed settings object, else the configured default.

    ``settings`` is read with ``getattr`` so this module never imports
    ``rag.retrieval`` (which imports this module).
    """
    value = getattr(settings, "personal_ttl_hours", None)
    if value is None:
        value = getattr(config, "PERSONAL_TTL_HOURS", 24.0)
    hours = float(value)
    if not math.isfinite(hours) or hours <= 0:
        raise ValueError("personal TTL hours must be a positive number")
    return hours


def _sidecar_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0  # gone already: sorted first, then treated as expired


def purge_expired_personal(ttl_hours: float,
                           now: datetime | float | int | None = None,
                           ) -> list[str]:
    """Drop personal tables untouched for ``ttl_hours``; bounded per call.

    Reads at most ``config.PERSONAL_PURGE_MAX_TABLES`` sidecars (oldest first,
    so repeated calls make progress). A missing or corrupt sidecar is treated
    as expired: for personal data the fail-safe direction is deletion. Only
    tables whose *sidecar file name* validates as a personal table are ever
    dropped; stray files in the directory are ignored.
    """
    hours = float(ttl_hours)
    if not math.isfinite(hours) or hours <= 0:
        raise ValueError("personal TTL hours must be a positive number")
    current = _as_utc(now)
    cap = int(getattr(config, "PERSONAL_PURGE_MAX_TABLES", 64))
    if cap <= 0:
        return []

    purged: list[str] = []
    with _PERSONAL_LOCK:
        root = _sidecar_dir()
        candidates = sorted(
            (path for path in root.glob("*.json") if path.is_file()),
            key=_sidecar_mtime)
        if not candidates:
            return []
        db = _connect()
        existing = set(_table_names(db))
        for path in candidates[:cap]:
            try:
                table_name = checked_table_name(path.stem)
            except ValueError:
                continue  # not ours: never drop a table from a stray name
            record = _read_sidecar(path)
            last = _record_timestamp(record) if record else None
            expired = last is None or (current - last) >= timedelta(hours=hours)
            if not expired:
                continue
            if table_name in existing:
                db.drop_table(table_name)
                existing.discard(table_name)
            _delete_sidecar(table_name)
            purged.append(table_name)
    return purged


# --- row validation -----------------------------------------------------------

def _validate_fingerprint(fingerprint: Any) -> dict:
    if not isinstance(fingerprint, Mapping):
        raise ValueError("embedding fingerprint must be a mapping")
    for field in lancedb_store.REQUIRED_FINGERPRINT_FIELDS:
        if field not in fingerprint:
            raise ValueError(f"embedding fingerprint missing {field!r}")
    dimensions = fingerprint["dimensions"]
    if (not isinstance(dimensions, int) or isinstance(dimensions, bool)
            or dimensions <= 0):
        raise ValueError(f"invalid embedding dimensions {dimensions!r}")
    return dict(fingerprint)


def _validate_vector(vector: Any, dimensions: int, index: int) -> list[float]:
    if isinstance(vector, (str, bytes)):
        raise ValueError(f"row {index}: 'vector' must be numeric")
    try:
        values = [float(value) for value in vector]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"row {index}: 'vector' is not numeric") from exc
    if len(values) != dimensions:
        raise ValueError(
            f"row {index}: vector has {len(values)} dimensions, the "
            f"fingerprint says {dimensions}")
    if not all(math.isfinite(value) for value in values):
        raise ValueError(f"row {index}: vector has non-finite values")
    return values


def _validate_rows(session_id: str, rows: Iterable[Mapping],
                   fingerprint: Mapping, site: str) -> list[dict]:
    dimensions = int(fingerprint["dimensions"])
    validated: list[dict] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(f"row {index}: row must be a mapping")
        row = dict(row)
        if row.get("vector") is None:
            raise ValueError(f"row {index}: missing 'vector'")
        row["vector"] = _validate_vector(row["vector"], dimensions, index)
        text = row.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"row {index}: 'text' must be a non-empty string")
        visibility = row.get("visibility")
        if visibility not in (None, "personal"):
            raise ValueError(
                f"row {index}: visibility {visibility!r} is refused; company "
                "rows belong to the company generation, never a personal table")
        row_session = row.get("session_id")
        if row_session not in (None, "") and row_session != session_id:
            raise ValueError(
                f"row {index}: session_id does not match the target session")
        row["visibility"] = "personal"
        row["session_id"] = session_id
        # The session table owns its site label when one is given; an empty
        # argument preserves whatever the row already names (personal rows
        # may legitimately have no site at all).
        row["site"] = str(site) if site else str(row.get("site") or "")
        try:
            metadata.validate_row(row)
        except ValueError as exc:
            raise ValueError(f"row {index}: {exc}") from exc
        validated.append(row)
    return validated


def _validate_query_vector(query_vec: Any) -> list[float]:
    if isinstance(query_vec, (str, bytes)):
        raise ValueError("query_vec must be a sequence of numbers")
    try:
        values = [float(value) for value in query_vec]
    except (TypeError, ValueError) as exc:
        raise ValueError("query_vec must be a sequence of numbers") from exc
    if not values:
        raise ValueError("query_vec must not be empty")
    if not all(math.isfinite(value) for value in values):
        raise ValueError("query_vec has non-finite values")
    return values


def _sql_literal(value: str) -> str:
    """DataFusion string literal: single quotes, embedded quote doubled."""
    if not isinstance(value, str):
        raise ValueError("SQL filter values must be strings")
    if "\x00" in value:
        raise ValueError("SQL filter values must not contain NUL")
    return "'" + value.replace("'", "''") + "'"


def session_filter(session_id: str) -> str:
    """The mandatory prefilter: caller session AND personal visibility."""
    session_id = validate_session_id(session_id)
    return (f"session_id = {_sql_literal(session_id)} "
            f"AND visibility = {_sql_literal('personal')}")


# --- public operations --------------------------------------------------------

def personal_table_exists(session_id: Any) -> bool:
    """Whether this chat already has a personal table."""
    table_name = session_table_name(session_id)
    return table_name in _table_names(_connect())


def write_personal_rows(session_id: Any, rows: Iterable[Mapping], *,
                        fingerprint: Mapping,
                        site: str = "") -> dict[str, Any]:
    """Create or append to one chat's personal table.

    Every row is validated up front (metadata contract, vector dimension
    against ``fingerprint``, personal visibility, matching session id); a
    partially valid batch is never written. The company generation table is
    never a target here. Returns ``{"table", "rows", "created"}``.
    """
    session_id = validate_session_id(session_id)
    fingerprint = _validate_fingerprint(fingerprint)
    if not isinstance(site, str):
        raise ValueError("site must be a string")
    purge_expired_personal(ttl_hours(None))

    table_name = session_table_name(session_id)
    validated = _validate_rows(session_id, rows, fingerprint, site)
    if not validated:
        raise ValueError("no personal rows to write")
    cap = int(getattr(config, "PERSONAL_MAX_ROWS_PER_WRITE", 1000))
    if len(validated) > cap:
        raise ValueError(
            f"too many personal rows in one write ({len(validated)} > {cap})")

    with _PERSONAL_LOCK:
        _check_embedding_fingerprint(table_name, fingerprint)
        db = _connect()
        created = table_name not in _table_names(db)
        if created:
            # TTL marker BEFORE the table exists: a crash between the two
            # leaves an expiring sidecar, never an unreachable orphan table.
            _touch_sidecar(table_name, write=True)
            try:
                table = db.create_table(
                    table_name, data=validated, mode="create")
            except BaseException:
                _delete_sidecar(table_name)
                raise
        else:
            table = db.open_table(table_name)
            table.add(validated)
        # Same ACL/filter indexes as a company generation table.
        lancedb_store.create_metadata_indexes(table)
        _touch_sidecar(table_name, write=True, fingerprint=fingerprint)
    return {"table": table_name, "rows": len(validated), "created": created}


def search_personal(session_id: Any, query_vec: Any, *, top_k: int = 10,
                    settings: Any = None) -> list[dict[str, Any]]:
    """Filtered cosine search inside ONE chat's personal table.

    The caller's ``session_id`` is always part of the SQL predicate
    (prefiltered inside LanceDB), and every returned row is re-checked in
    Python before it is handed back. No table -> no results. Rows carry
    ``vector_score`` (cosine similarity) like the company vector pool.
    """
    session_id = validate_session_id(session_id)
    vector = _validate_query_vector(query_vec)
    limit = int(top_k)
    if limit < 0:
        raise ValueError("top_k must be >= 0")
    purge_expired_personal(ttl_hours(settings))

    table_name = session_table_name(session_id)
    if limit == 0:
        return []
    with _PERSONAL_LOCK:
        db = _connect()
        if table_name not in _table_names(db):
            return []
        _check_query_dimensions(table_name, len(vector))
        table = db.open_table(table_name)
        rows = (
            table.search(vector)
            .distance_type("cosine")
            .where(session_filter(session_id), prefilter=True)
            .select(list(_SELECT_COLUMNS) + ["_distance"])
            .limit(limit)
            .to_list()
        )
        _touch_sidecar(table_name, write=False)

    results: list[dict[str, Any]] = []
    for row in rows:
        row = dict(row)
        # Defense in depth: the SQL prefilter already pinned both values.
        if str(row.get("session_id") or "") != session_id:
            continue
        if str(row.get("visibility") or "") != "personal":
            continue
        distance = row.pop("_distance", None)
        score = 0.0 if distance is None else 1.0 - float(distance)
        results.append({**row, "vector_score": max(-1.0, min(1.0, score))})
    return results


def delete_personal_session(session_id: Any) -> bool:
    """Drop one chat's personal table and its sidecar; True if it existed."""
    table_name = session_table_name(session_id)
    with _PERSONAL_LOCK:
        db = _connect()
        existed = table_name in _table_names(db)
        if existed:
            db.drop_table(table_name)
        _delete_sidecar(table_name)
    return existed
