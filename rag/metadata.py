"""Chunk metadata contract for the LanceDB RAG rebuild (rag-rebuild-v2).

Every stored row carries the metadata fields below in addition to its
`vector` and `text`. Ingestion validates each row against this contract
BEFORE writing a generation: a row missing required metadata fails the
build loudly instead of being silently skipped (RAG_REBUILD_SPEC.md §4,
design D4).

Also hosts the corpus-hygiene helpers shared by ingestion and dedupe:
sha256 content hashing and canonical-URL normalization.
"""

import hashlib
from urllib.parse import urlsplit, urlunsplit

# Metadata every row must carry (vector/text are checked by the store).
REQUIRED_METADATA = (
    "doc_id", "document_id", "ref_doc_id", "section", "site",
    "source_type", "title", "updated", "url_or_path", "visibility",
    "audience", "erpnext_version", "hash",
)

SOURCE_TYPES = frozenset({
    "erpnext_docs", "framework_docs", "company_doc", "code",
    "forum_qa", "resolved_issue", "memory",
})
VISIBILITIES = frozenset({"company", "personal"})
AUDIENCES = frozenset({"employee", "developer", "both"})

# Public documentation is identical on every site, so these source types may
# carry an empty `site`. Company knowledge always names its owning site.
PUBLIC_SITE_SOURCE_TYPES = frozenset({"erpnext_docs", "framework_docs"})

_DEFAULT_PORTS = {"http": 80, "https": 443}


def validate_row(meta: dict) -> dict:
    """Validate one row's metadata; raises ValueError naming the field.

    Returns the mapping unchanged so callers can chain validation.
    """
    if not isinstance(meta, dict):
        raise ValueError("row metadata must be a mapping")

    for field in REQUIRED_METADATA:
        if field not in meta:
            raise ValueError(f"row metadata missing required field {field!r}")
        value = meta[field]
        if value is None:
            raise ValueError(f"row metadata field {field!r} is null")
        if not isinstance(value, str):
            raise ValueError(
                f"row metadata field {field!r} must be a string, "
                f"got {type(value).__name__}")
        # `site` is intentionally allowed to be empty for public docs; every
        # other field must carry actual content.
        if field != "site" and not value.strip():
            raise ValueError(f"row metadata field {field!r} is empty")

    if meta["source_type"] not in SOURCE_TYPES:
        raise ValueError(
            f"row metadata field 'source_type' has invalid value "
            f"{meta['source_type']!r}")
    if meta["visibility"] not in VISIBILITIES:
        raise ValueError(
            f"row metadata field 'visibility' has invalid value "
            f"{meta['visibility']!r}")
    if meta["audience"] not in AUDIENCES:
        raise ValueError(
            f"row metadata field 'audience' has invalid value "
            f"{meta['audience']!r}")

    if meta["visibility"] == "personal":
        session_id = meta.get("session_id")
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError(
                "row metadata field 'session_id' is required for personal rows")
    elif (not meta["site"].strip()
          and meta["source_type"] not in PUBLIC_SITE_SOURCE_TYPES):
        raise ValueError(
            "row metadata field 'site' must be non-empty for company rows "
            f"of source_type {meta['source_type']!r}")

    return meta


def hash_text(text: str) -> str:
    """sha256 hex digest of a document's text (dedupe key)."""
    if not isinstance(text, str):
        raise ValueError("hash_text expects a string")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunk_key(row: dict) -> str:
    """Stable identity of one stored chunk.

    The LanceDB rows carry no synthetic primary key (they are columnar
    metadata + text + vector), so retrieval correlates vector and BM25
    candidates by a deterministic digest of the fields that make a chunk
    unique: ``doc_id``, ``section``, ``text``, ``site`` and ``visibility``.
    The same document text may legitimately exist on two sites (or as a
    company and a personal row); without the access fields those rows would
    share one id and fusion would merge chunks a scope may not see together.
    Both the vector pool and ``KeywordIndex.from_lancedb_table`` derive the
    id the same way, so the same stored row always gets the same key.
    """
    if not isinstance(row, dict):
        raise ValueError("chunk_key expects a row mapping")
    payload = "\x00".join(
        str(row.get(field) or "") for field in
        ("doc_id", "section", "text", "site", "visibility"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def canonical_url(url: str) -> str:
    """Normalize a URL for dedupe.

    Lowercases scheme and host, drops the fragment, drops a default port
    (80/443) and strips trailing slashes. Query strings are preserved as-is;
    a bare filesystem path is normalized like a URL path.
    """
    if not isinstance(url, str):
        raise ValueError("canonical_url expects a string")
    raw = url.strip()
    if not raw:
        return ""
    if raw.startswith("//"):
        raw = "http:" + raw  # scheme-relative: parse the host properly

    parts = urlsplit(raw)
    path = parts.path.rstrip("/")
    if not parts.scheme and not parts.netloc:
        # A plain path (local source directory or repo file).
        return path + (f"?{parts.query}" if parts.query else "")

    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    try:
        port = parts.port
    except ValueError:
        port = None
    if port is not None and port != _DEFAULT_PORTS.get(scheme):
        host = f"{host}:{port}"

    return urlunsplit((scheme, host, path, parts.query, ""))
