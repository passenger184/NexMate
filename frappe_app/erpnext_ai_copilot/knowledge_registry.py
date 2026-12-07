"""Knowledge Source registry for the NexMate RAG rebuild (Frappe side).

The ``NexMate Knowledge Document`` DocType is the registry of truth for
``doc_id`` -> chunks: one row per document, repository or documentation
collection. Ingestion writes through :func:`upsert_document`; chunk storage
(LanceDB, owned by the inference service) is never written from here.

Lifecycle, enforced both by the DocType controller and by this module::

    active     -> superseded | failed | deleted
    failed     -> active | deleted
    superseded -> (terminal)
    deleted    -> (terminal: never resurrected)

``delete_source`` marks a row deleted only after the inference service has
confirmed that 100% of the ``doc_id``'s chunks are gone. A failed service call
leaves the row in place with a bounded ``failure_reason``.

Realtime progress channel, consumed by the Desk dashboard: event
``nexmate_knowledge_indexing`` published to the requesting user's room
(``user:<user>``) with the payload ``{"doc_id", "done", "total", "percent"}``.
Only the codebase indexing job calls :func:`publish_indexing_progress` (once
per ingested batch); the registry sync publishes no progress. Publishing is
display-only and never fatal.

Audit: each dashboard mutation records one metadata-only ``security_event``
entry (``doc_id``, the specific action and the outcome) in the existing NexMate
audit ledger. The ledger write is best-effort here and a failure is logged: a
storage deletion the service already confirmed must never be rolled back into
an inconsistent registry row.

Case sensitivity: ``doc_id`` matches exactly. MariaDB's default collation is
case-insensitive, so a value that differs only by case from an existing row is
refused with an explicit error instead of silently matching (or hitting the
database's unique index with an opaque SQL error).
"""

import hashlib
import ipaddress
import logging
import os
import re
import socket
import subprocess
import tempfile
from datetime import datetime, timezone
from urllib.parse import urlsplit

import frappe
import requests

KNOWLEDGE_DOCTYPE = "NexMate Knowledge Document"
#: App role granted read/write on the registry (created idempotently by
#: :func:`ensure_knowledge_role` through the install/migrate hooks).
KNOWLEDGE_ROLE = "NexMate User"
KNOWLEDGE_PROGRESS_EVENT = "nexmate_knowledge_indexing"
AUDIT_CORRELATION = "nexmate-knowledge"
#: Existing audit vocabulary value: a registry mutation is an administrative
#: security event. The specific action travels in the redacted details.
AUDIT_ACTION = "security_event"

SOURCE_TYPES = (
    "erpnext_docs", "framework_docs", "company_doc", "code",
    "forum_qa", "resolved_issue", "memory",
)
AUDIENCES = ("employee", "developer", "both")
STATUSES = ("active", "superseded", "failed", "deleted")
#: Company knowledge always names its owning site; public docs may not.
SITE_REQUIRED_SOURCE_TYPES = frozenset({"company_doc", "code"})
#: Source types that count as company knowledge (onboarding gate and KPIs).
COMPANY_SOURCE_TYPES = frozenset({"company_doc", "code"})

ALLOWED_TRANSITIONS = {
    "active": frozenset({"superseded", "failed", "deleted"}),
    "failed": frozenset({"active", "deleted"}),
    "superseded": frozenset(),
    "deleted": frozenset(),
}

MAX_DOC_ID_CHARS = 140
MAX_TITLE_CHARS = 140
MAX_SHORT_TEXT = 500
MAX_SOURCE_CHARS = 2000
#: Rows rendered by the dashboard payload.
MAX_DASHBOARD_ROWS = 100
#: Hard bound on the registry query behind the dashboard. The table shows at
#: most MAX_DASHBOARD_ROWS; KPIs are database aggregates, never a full read.
MAX_DASHBOARD_QUERY_ROWS = 500

HASH_PATTERN = re.compile(r"[0-9a-f]{64}")

#: Inference endpoints owned by ``service/knowledge.py``. The Frappe side only
#: forwards the doc_id; the service owns chunk storage and decides whether the
#: request can be served.
SOURCES_PATH = "/knowledge/sources"
CHUNKS_PATH = "/knowledge/chunks"
INGEST_PATH = "/knowledge/ingest"
REINDEX_PATH = "/knowledge/reindex"
DELETE_PATH = "/knowledge/delete"
SERVICE_CONNECT_TIMEOUT = 5
SERVICE_READ_TIMEOUT = 60
#: Ingestion embeds a whole batch on the GPU; it may outlive a normal read.
INGEST_READ_TIMEOUT = 300

# --- registry sync (the generation is the storage truth) --------------------
SYNC_PAGE_SIZE = 200
MAX_SYNC_PAGES = 1000
MAX_SYNC_REGISTRY_ROWS = 50000
DEFAULT_CHUNK_ROWS = 20
MAX_CHUNK_ROWS = 50
MAX_PREVIEW_CHARS = 500

# --- codebase onboarding ----------------------------------------------------
CODEBASE_JOB_TIMEOUT = 3600
CODEBASE_CLONE_TIMEOUT = 300
CODEBASE_BATCH_SIZE = 10
CODEBASE_MAX_FILES = 2000
CODEBASE_MAX_FILE_BYTES = 2 * 1024 * 1024
#: The service refuses a request over 8 MB of document text; stay below it
#: even when every file in a batch is at its own cap.
CODEBASE_MAX_BATCH_BYTES = 6 * 1024 * 1024
CODEBASE_MAX_CONSECUTIVE_FAILURES = 3
CODEBASE_ALLOWED_SUFFIXES = frozenset({
    ".py", ".js", ".ts", ".md", ".json", ".yaml", ".yml", ".sh", ".sql",
    ".html", ".css", ".vue", ".txt",
})
CODEBASE_IGNORED_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "env", "dist", "build", ".tox", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".cache", "site-packages", "vendor",
})
#: Local onboarding may only read inside these roots. Configured per site as
#: ``nexmate_code_source_roots``; the default is the owning user's home.
DEFAULT_CODE_SOURCE_ROOTS = ("/home/nexmate",)
#: GitHub onboarding may only clone from these hosts. Configured per site as
#: ``nexmate_code_github_hosts``.
DEFAULT_GITHUB_HOSTS = ("github.com",)
#: Longest repository key kept verbatim in a doc_id; a longer key is hashed.
MAX_REPO_KEY_CHARS = 80
HASHED_REPO_PREFIX = "repo:hashed:"

logger = logging.getLogger("nexmate.knowledge")

DASHBOARD_FIELDS = (
    "name", "doc_id", "title", "source_type", "audience", "version",
    "chunks", "status", "site", "updated_at",
)


class KnowledgeRegistryError(Exception):
    """Safe, throw-ready registry failure (never carries a secret)."""


class KnowledgeServiceError(KnowledgeRegistryError):
    """The inference service refused the action or was unreachable."""


# --- value validation -------------------------------------------------------

def valid_doc_id(value: object) -> bool:
    """A bounded, trimmed identifier with no control characters."""
    return (isinstance(value, str)
            and 0 < len(value) <= MAX_DOC_ID_CHARS
            and value == value.strip()
            and not any(ord(char) < 32 or ord(char) == 127 for char in value))


def hash_is_valid(value: object) -> bool:
    """True for an absent hash or a 64-character lowercase sha256 hex digest."""
    if value in (None, ""):
        return True
    return isinstance(value, str) and HASH_PATTERN.fullmatch(value) is not None


def _valid_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _require_text(value: object, label: str, limit: int = MAX_SHORT_TEXT) -> str:
    if not isinstance(value, str) or not value.strip():
        frappe.throw(f"{label} is required.")
    if len(value) > limit:
        frappe.throw(f"{label} must be at most {limit} characters.")
    return value


def _bounded(value: object, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _now():
    try:
        return frappe.utils.now_datetime()
    except Exception:
        return datetime.now(timezone.utc).replace(tzinfo=None)


# --- registry rows ----------------------------------------------------------

def _exact_row(doc_id: str):
    """The row whose doc_id matches exactly, refusing case-only variants."""
    rows = frappe.get_all(
        KNOWLEDGE_DOCTYPE, filters={"doc_id": doc_id},
        fields=["name", "doc_id", "hash", "status", "version", "chunks", "site"],
        limit=5, ignore_permissions=True)
    exact = None
    variant = None
    for row in rows:
        if row.get("doc_id") == doc_id:
            exact = row
        elif variant is None:
            variant = row
    if exact is not None:
        return exact
    if variant is not None:
        frappe.throw(
            f"doc_id {doc_id!r} differs only by case from existing "
            f"Knowledge Source {variant.get('doc_id')!r}; doc_id matching is "
            "case-sensitive.")
    return None


def document_name_for(doc_id: str) -> str | None:
    """Registry record name for an exact doc_id, or None."""
    if not valid_doc_id(doc_id):
        return None
    row = _exact_row(doc_id)
    return row.get("name") if row else None


def get_document(doc_id: str):
    """The registry document for an exact doc_id, or None."""
    name = document_name_for(doc_id)
    if name is None:
        return None
    return frappe.get_doc(KNOWLEDGE_DOCTYPE, name)


def _site_in_scope(doc) -> bool:
    """Public docs (no site) or rows bound to the caller's site only."""
    doc_site = doc.get("site") or ""
    if not doc_site:
        return True
    site = getattr(frappe.local, "site", None)
    return isinstance(site, str) and bool(site) and doc_site == site


def _require_site_access(doc) -> None:
    if not _site_in_scope(doc):
        frappe.throw("Not permitted.", frappe.PermissionError)


def _required_document(doc_id: str):
    if not valid_doc_id(doc_id):
        frappe.throw("Invalid doc_id.")
    doc = get_document(doc_id)
    if doc is None:
        frappe.throw(f"Unknown Knowledge Source for doc_id {doc_id!r}.")
    _require_site_access(doc)
    return doc


def _require_transition(before: str, after: str) -> None:
    if before == after:
        return
    if after not in ALLOWED_TRANSITIONS.get(before, frozenset()):
        frappe.throw(
            f"Invalid Knowledge Source status transition: {before} to {after}.")


def _require_actionable(doc) -> None:
    status = doc.get("status") or "active"
    if status not in ("active", "failed"):
        frappe.throw(
            f"Knowledge Source is {status}; only active or failed sources can "
            "be acted on.")


def _caller_roles() -> set[str]:
    """The session user's live roles; a failed lookup yields no roles."""
    user = getattr(frappe.session, "user", None)
    if not user or user == "Guest":
        return set()
    try:
        return {role for role in (frappe.get_roles(user) or [])
                if isinstance(role, str)}
    except Exception:
        logger.warning("knowledge_role_lookup_failed")
        return set()


def require_destructive_access(doc) -> None:
    """Authority for delete/deactivate of one registry row.

    Destructive actions are bound to the row's owning site: a row may only be
    destroyed by the site it belongs to. Shared public rows (empty site) are
    readable from every site, so only a System Manager may destroy them.
    Raises a permission error otherwise; the caller's site comes from the
    server session, never from the request.
    """
    doc_site = doc.get("site") or ""
    caller_site = getattr(frappe.local, "site", None)
    if doc_site:
        if (not isinstance(caller_site, str) or not caller_site
                or doc_site != caller_site):
            frappe.throw("Not permitted.", frappe.PermissionError)
        return
    if "System Manager" not in _caller_roles():
        frappe.throw("Not permitted.", frappe.PermissionError)


def upsert_document(doc_id: str, *, title: str, source: str,
                    source_type: str, audience: str, version: int,
                    chunks: int, hash: str, site: str,
                    uploaded_by: str | None = None,
                    refresh_counts: bool = False) -> str:
    """Create or update the registry row for ``doc_id``; returns its name.

    Unchanged content (same non-empty sha256) on an active row is a no-op that
    returns the existing name, so re-ingestion never duplicates a source. A
    changed document updates the same row (version/hash/chunk count) and, when
    the row was ``failed``, returns it to ``active``. Deleted and superseded
    rows are not resurrected. ``refresh_counts`` lets a caller that mirrors
    storage (the registry sync) refresh a stale chunk count without pretending
    the content hash changed.
    """
    if not valid_doc_id(doc_id):
        frappe.throw("Invalid doc_id.")
    _require_text(title, "title", MAX_TITLE_CHARS)
    if not isinstance(source, str):
        frappe.throw("source must be a string.")
    if len(source) > MAX_SOURCE_CHARS:
        frappe.throw(f"source must be at most {MAX_SOURCE_CHARS} characters.")
    if source_type not in SOURCE_TYPES:
        frappe.throw(f"Invalid source_type: {source_type!r}.")
    if audience not in AUDIENCES:
        frappe.throw(f"Invalid audience: {audience!r}.")
    if not _valid_count(version):
        frappe.throw("version must be a non-negative integer.")
    if not _valid_count(chunks):
        frappe.throw("chunks must be a non-negative integer.")
    if not hash_is_valid(hash):
        frappe.throw("hash must be a 64-character lowercase sha256 hex digest.")
    if not isinstance(site, str):
        frappe.throw("site must be a string.")
    if source_type in SITE_REQUIRED_SOURCE_TYPES and not site.strip():
        frappe.throw(f"site is required for source_type {source_type!r}.")
    if uploaded_by is None:
        uploaded_by = getattr(frappe.session, "user", None)
    if not isinstance(uploaded_by, str) or not uploaded_by:
        frappe.throw("uploaded_by is required.")

    existing = _exact_row(doc_id)
    if existing is not None:
        if (existing.get("hash") and hash
                and existing.get("hash") == hash
                and (existing.get("status") or "active") == "active"
                and (not refresh_counts
                     or _as_count(existing.get("chunks")) == chunks)):
            return existing["name"]
        doc = frappe.get_doc(KNOWLEDGE_DOCTYPE, existing["name"])
        _require_site_access(doc)
        current_status = doc.get("status") or "active"
        _require_transition(current_status, "active")
        current_version = doc.get("version")
        if _valid_count(current_version) and version < current_version:
            frappe.throw(
                f"version must not decrease (current {current_version}, "
                f"requested {version}).")
        doc.update({
            "title": title, "source": source, "source_type": source_type,
            "audience": audience, "version": version, "chunks": chunks,
            "hash": hash or "", "site": site, "uploaded_by": uploaded_by,
            "status": "active", "failure_reason": "", "updated_at": _now(),
        })
        doc.save()
        return doc.name

    doc = frappe.get_doc({
        "doctype": KNOWLEDGE_DOCTYPE, "title": title, "doc_id": doc_id,
        "source": source, "source_type": source_type, "audience": audience,
        "version": version, "chunks": chunks, "hash": hash or "",
        "status": "active", "uploaded_by": uploaded_by, "site": site,
        "updated_at": _now(), "failure_reason": "",
    })
    doc.insert()
    return doc.name


def mark_superseded(doc_id: str, version: int) -> str:
    """active -> superseded, recording the replacement version."""
    if not _valid_count(version):
        frappe.throw("version must be a non-negative integer.")
    doc = _required_document(doc_id)
    _require_transition(doc.get("status") or "active", "superseded")
    doc.update({"status": "superseded", "version": version,
                "updated_at": _now()})
    doc.save()
    return doc.name


def mark_failed(doc_id: str, reason: str) -> str:
    """active -> failed (or refresh the reason on an already failed row)."""
    reason = _require_text(reason, "failure reason")
    doc = _required_document(doc_id)
    _require_transition(doc.get("status") or "active", "failed")
    doc.update({"status": "failed", "failure_reason": reason,
                "updated_at": _now()})
    doc.save()
    return doc.name


def mark_deleted(doc_id: str, storage_confirmed: bool = False) -> str:
    """Mark a row deleted, only after storage deletion was confirmed.

    ``storage_confirmed`` must be exactly ``True``: the registry never claims
    chunks are gone on the strength of an unverified call.
    """
    if storage_confirmed is not True:
        frappe.throw(
            "Storage deletion must be confirmed before the registry row is "
            "marked deleted.")
    doc = _required_document(doc_id)
    _require_transition(doc.get("status") or "active", "deleted")
    doc.update({"status": "deleted", "updated_at": _now()})
    doc.save()
    return doc.name


# --- dashboard --------------------------------------------------------------

def _caller() -> tuple[str, str]:
    user = getattr(frappe.session, "user", None)
    if not user or user == "Guest":
        frappe.throw("Authentication required.", frappe.PermissionError)
    site = getattr(frappe.local, "site", None)
    if not isinstance(site, str):
        frappe.throw("NexMate knowledge configuration error.")
    return user, site


def _visible_rows(site: str) -> list[dict]:
    """Rows the caller may read, always bounded to the caller's site.

    ``frappe.get_list`` applies DocType and User permissions; the site filter
    is enforced again here because site isolation is absolute and does not
    depend on role configuration. Public rows (empty site) are identical on
    every site and stay visible. The query is hard-bounded: the payload only
    ever renders MAX_DASHBOARD_ROWS and the KPIs never depend on this read.
    """
    rows = frappe.get_list(
        KNOWLEDGE_DOCTYPE, filters=_site_filter(site),
        fields=list(DASHBOARD_FIELDS), limit=MAX_DASHBOARD_QUERY_ROWS)
    return [row for row in rows
            if not row.get("site") or row.get("site") == site]


def _site_filter(site: str) -> dict:
    """Rows owned by this site plus the shared public rows (empty site)."""
    return {"site": ["in", ["", site]]}


def _as_count(value: object) -> int:
    return value if _valid_count(value) else 0


def _as_total(value: object) -> int:
    """A non-negative integer from a database aggregate (int/float/Decimal)."""
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return max(0, value)
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, number)


def _kpi_counts(site: str) -> dict:
    """KPIs from database aggregates, scoped to the caller's site.

    ``frappe.db.count``/``get_value`` are aggregate reads: they never load the
    registry rows into the process, so the dashboard stays cheap as the corpus
    grows. Per-row user permissions are applied to the listing below; the KPI
    aggregate is site-scoped like every other knowledge read.
    """
    scope = _site_filter(site)
    sources = frappe.db.count(KNOWLEDGE_DOCTYPE, {**scope, "status": "active"})
    failed = frappe.db.count(KNOWLEDGE_DOCTYPE, {**scope, "status": "failed"})
    # Company knowledge (uploaded documents and indexed code) drives the
    # onboarding prompt: public baseline docs alone must not hide it.
    company = frappe.db.count(KNOWLEDGE_DOCTYPE, {
        **scope, "status": "active",
        "source_type": ["in", list(COMPANY_SOURCE_TYPES)],
    })
    # Frappe v16 refuses SQL functions as strings in a SELECT; its documented
    # aggregate form is the function dict.
    chunks = frappe.db.get_value(
        KNOWLEDGE_DOCTYPE, {**scope, "status": "active"}, {"SUM": "chunks"})
    return {"sources": _as_total(sources), "chunks": _as_total(chunks),
            "failed_jobs": _as_total(failed),
            "company_sources": _as_total(company)}


def _as_select(value: object, allowed: tuple[str, ...]) -> str:
    return value if value in allowed else ""


def dashboard_data() -> dict:
    """Dashboard payload for the caller's permitted rows.

    KPIs count ``active`` sources and their chunks plus ``failed`` jobs, all
    from database aggregates; ``company_sources`` counts only active company
    knowledge (uploaded documents and indexed code) so the onboarding prompt
    can be gated on it. The per-source list is read through one bounded
    query and capped at :data:`MAX_DASHBOARD_ROWS`; every value is bounded, so
    the payload stays small as the corpus grows.
    """
    _user, site = _caller()
    rows = _visible_rows(site)
    return {
        "kpis": _kpi_counts(site),
        "sources": [{
            "doc_id": _bounded(row.get("doc_id"), MAX_DOC_ID_CHARS),
            "title": _bounded(row.get("title"), MAX_TITLE_CHARS),
            "source_type": _as_select(row.get("source_type"), SOURCE_TYPES),
            "audience": _as_select(row.get("audience"), AUDIENCES),
            "version": _as_count(row.get("version")),
            "chunks": _as_count(row.get("chunks")),
            "status": _as_select(row.get("status"), STATUSES),
            "site": _bounded(row.get("site"), 255),
            "updated_at": _bounded(str(row.get("updated_at") or ""), 40),
        } for row in rows[:MAX_DASHBOARD_ROWS]],
    }


# --- inference service actions ---------------------------------------------

def _service_target() -> tuple[str, str]:
    """(base URL, service key) from the existing gateway configuration.

    Reuses ``copilot_api_base`` and ``nexmate_service_key`` (``X-NexMate-Key``):
    no new credential is introduced. The URL/key validation is the same helper
    the gateway uses.
    """
    from . import api as api_module

    base = api_module._inference_base()
    key = frappe.conf.get("nexmate_service_key")
    if base is None or not api_module._valid_key(key):
        raise KnowledgeServiceError("NexMate gateway configuration error.")
    return base, key


def _service_payload(response) -> dict:
    """Validate one service response body; bounded detail codes only."""
    if response.status_code != 200:
        raise KnowledgeServiceError(_service_detail(response))
    try:
        data = response.json()
    except ValueError:
        raise KnowledgeServiceError(
            "Inference service returned an invalid response.") from None
    if not isinstance(data, dict):
        raise KnowledgeServiceError(
            "Inference service returned an invalid response.")
    return data


def _service_request(path: str, payload: dict, *,
                     read_timeout: float = SERVICE_READ_TIMEOUT) -> dict:
    """POST one bounded action to the inference service."""
    base, key = _service_target()
    try:
        response = requests.post(
            base + path, json=payload,
            headers={"X-NexMate-Key": key},
            timeout=(SERVICE_CONNECT_TIMEOUT, read_timeout),
            allow_redirects=False)
    except requests.RequestException:
        raise KnowledgeServiceError("Inference service unreachable.") from None
    return _service_payload(response)


def _service_get(path: str, params: dict | None = None) -> dict | None:
    """GET one bounded read from the inference service.

    Returns the JSON object, or ``None`` when the service answers 404: the
    resource simply does not exist (an empty chunk listing), which the
    dashboard reports as "no chunks" instead of an error.
    """
    base, key = _service_target()
    try:
        response = requests.get(
            base + path, params=params,
            headers={"X-NexMate-Key": key},
            timeout=(SERVICE_CONNECT_TIMEOUT, SERVICE_READ_TIMEOUT),
            allow_redirects=False)
    except requests.RequestException:
        raise KnowledgeServiceError("Inference service unreachable.") from None
    if response.status_code == 404:
        return None
    return _service_payload(response)


def _service_detail(response) -> str:
    """A bounded detail code from the service, never a raw body."""
    try:
        data = response.json()
    except ValueError:
        data = None
    detail = data.get("detail") if isinstance(data, dict) else None
    if isinstance(detail, str) and re.fullmatch(r"[a-z0-9_]{1,64}", detail):
        return detail
    status = getattr(response, "status_code", 0)
    return f"http_{status}" if _valid_count(status) else "service_error"


def _service_message(data: dict) -> str:
    """Bounded, non-echoing summary of a service response."""
    parts = []
    generation = data.get("generation")
    if isinstance(generation, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", generation):
        parts.append(f"generation={generation}")
    deleted = data.get("deleted_rows")
    if _valid_count(deleted):
        parts.append(f"deleted_rows={deleted}")
    rows = data.get("rows")
    if _valid_count(rows):
        parts.append(f"rows={rows}")
    return " ".join(parts) or "accepted"


def _action_result(doc_id: str, *, ok: bool, status: str,
                   detail: str) -> dict:
    return {
        "ok": bool(ok),
        "doc_id": _bounded(doc_id, MAX_DOC_ID_CHARS),
        "status": _bounded(status, 20),
        "detail": _bounded(detail, 200),
    }


def _mark_source_failed(doc_id: str, reason: str) -> bool:
    """Record a service failure on the registry row (failed -> KPI).

    The row is never left silently ``active`` after a failed mutation: the
    dashboard's failed-jobs KPI must reflect it. Bounded and non-fatal so one
    broken row cannot hide the service error that is being reported.
    """
    try:
        mark_failed(doc_id, _bounded(reason, MAX_SHORT_TEXT) or "service_error")
        return True
    except Exception:
        logger.warning("knowledge_mark_failed_error")
        return False


def _record_audit(action: str, doc_id: str, outcome: str,
                  site: str | None) -> None:
    """One metadata-only audit entry; never blocks the action.

    The details carry only the doc_id, the specific action and the outcome.
    """
    try:
        from . import audit as audit_module

        audit_module.record_audit(
            correlation=AUDIT_CORRELATION,
            request_id=_bounded(doc_id, 40) or "knowledge",
            action=AUDIT_ACTION,
            site=site or None,
            target=KNOWLEDGE_DOCTYPE,
            outcome=outcome,
            details={"doc_id": doc_id, "action": action, "outcome": outcome},
        )
    except Exception:
        logger.warning("knowledge_audit_failed")


def _refresh_after_reindex(doc) -> dict:
    """Refresh one row after a confirmed re-index: chunk total and version.

    The chunk total comes from the generation itself (``/knowledge/chunks``
    with ``limit=1``); when that read fails the service result is still
    surfaced and the stored count is kept. The version always advances so the
    dashboard shows the row was re-indexed.
    """
    doc_id = doc.get("doc_id")
    chunks = _as_count(doc.get("chunks"))
    try:
        listing = _service_get(CHUNKS_PATH, {"doc_id": doc_id, "limit": 1})
    except KnowledgeServiceError:
        listing = None
    if isinstance(listing, dict) and _valid_count(listing.get("total")):
        chunks = listing["total"]
    version = _as_count(doc.get("version")) + 1
    doc.update({"status": "active", "version": version, "chunks": chunks,
                "failure_reason": "", "updated_at": _now()})
    doc.save()
    return {"version": version, "chunks": chunks}


def request_reindex(doc_id: str) -> dict:
    """Ask the inference service to re-index one source.

    On success the registry row is refreshed from the service (version bumped,
    chunk total re-read) and the service result is surfaced. On failure the
    row is marked failed so the dashboard KPI shows it.
    """
    doc = _required_document(doc_id)
    _require_actionable(doc)
    try:
        data = _service_request(REINDEX_PATH, {"doc_id": doc_id})
    except KnowledgeServiceError as exc:
        _mark_source_failed(doc_id, str(exc))
        _record_audit("knowledge_reindex", doc_id, "failed", doc.get("site"))
        return _action_result(doc_id, ok=False, status="failed",
                              detail=str(exc))
    refreshed = _refresh_after_reindex(doc)
    _record_audit("knowledge_reindex", doc_id, "success", doc.get("site"))
    return _action_result(
        doc_id, ok=True, status="active",
        detail=f"{_service_message(data)} version={refreshed['version']} "
               f"chunks={refreshed['chunks']}")


def delete_source(doc_id: str) -> dict:
    """Delete every chunk of one source, then mark the registry row deleted.

    The registry is marked deleted only after the service confirms the
    storage deletion. On service failure the row is marked failed with a
    bounded reason, so the failure is visible on the dashboard.
    """
    doc = _required_document(doc_id)
    _require_actionable(doc)
    require_destructive_access(doc)
    try:
        data = _service_request(DELETE_PATH, {"doc_id": doc_id})
    except KnowledgeServiceError as exc:
        _mark_source_failed(doc_id, str(exc))
        _record_audit("knowledge_delete", doc_id, "failed", doc.get("site"))
        return _action_result(doc_id, ok=False, status="failed",
                              detail=str(exc))
    mark_deleted(doc_id, storage_confirmed=True)
    _record_audit("knowledge_delete", doc_id, "success", doc.get("site"))
    return _action_result(doc_id, ok=True, status="deleted",
                          detail=_service_message(data))


def deactivate_source(doc_id: str) -> dict:
    """Remove one source's chunks, then supersede it; audited.

    The service deletion runs first: the row is only superseded once storage
    confirms the chunks are gone. A service failure leaves the row in place
    but marked failed (with the bounded reason), never silently active.
    """
    doc = _required_document(doc_id)
    if (doc.get("status") or "active") != "active":
        frappe.throw("Only active Knowledge Sources can be deactivated.")
    require_destructive_access(doc)
    try:
        data = _service_request(DELETE_PATH, {"doc_id": doc_id})
    except KnowledgeServiceError as exc:
        _mark_source_failed(doc_id, str(exc))
        _record_audit("knowledge_deactivate", doc_id, "failed", doc.get("site"))
        return _action_result(doc_id, ok=False, status="failed",
                              detail=str(exc))
    version = doc.get("version")
    mark_superseded(doc_id, version if _valid_count(version) else 0)
    _record_audit("knowledge_deactivate", doc_id, "success", doc.get("site"))
    return _action_result(doc_id, ok=True, status="superseded",
                          detail=_service_message(data))


# --- chunk viewer -----------------------------------------------------------

def fetch_chunks(doc_id: str, limit: int | None = None) -> dict:
    """Bounded chunk listing for one source (the dashboard's View chunks).

    ``GET /knowledge/chunks``; a 404 is an empty listing, not an error. The
    returned rows are trimmed to the requested (bounded) count and every
    string is capped, so a large source can never flood the Desk page. This is
    a read: a service failure is reported but never changes the row's status.
    """
    _required_document(doc_id)
    requested = limit if _valid_count(limit) and limit > 0 else DEFAULT_CHUNK_ROWS
    bounded = min(requested, MAX_CHUNK_ROWS)
    try:
        data = _service_get(CHUNKS_PATH, {"doc_id": doc_id, "limit": bounded})
    except KnowledgeServiceError as exc:
        return {"ok": False, "doc_id": doc_id, "total": 0, "chunks": [],
                "detail": _bounded(str(exc), 200)}
    if data is None:
        return {"ok": True, "doc_id": doc_id, "total": 0, "chunks": []}
    chunks = []
    raw = data.get("chunks")
    if isinstance(raw, list):
        for item in raw[:bounded]:
            if not isinstance(item, dict):
                continue
            chunks.append({
                "section": _bounded(item.get("section"), MAX_SHORT_TEXT),
                "url_or_path": _bounded(item.get("url_or_path"), MAX_SOURCE_CHARS),
                "preview": _bounded(item.get("preview"), MAX_PREVIEW_CHARS),
            })
    return {"ok": True, "doc_id": doc_id,
            "total": _as_count(data.get("total")), "chunks": chunks}


# --- realtime progress ------------------------------------------------------

def publish_indexing_progress(doc_id: str, done: int,
                              total: int, user: str | None = None) -> dict | None:
    """Publish one chunking-progress tick; returns the payload or None.

    Channel (documented in the module docstring and in the Desk page): the
    realtime event ``nexmate_knowledge_indexing`` broadcast to the requesting
    user's room, so the page's ``frappe.realtime.on`` listener receives it.
    ``user`` defaults to the session user; a background job passes the user
    that started it. Invalid values are dropped, and a publish failure is
    display-only.
    """
    if (not valid_doc_id(doc_id) or not _valid_count(done)
            or not _valid_count(total) or total <= 0 or done > total):
        return None
    target = user if isinstance(user, str) and user else getattr(
        frappe.session, "user", None)
    if not isinstance(target, str) or not target or target == "Guest":
        return None
    payload = {
        "doc_id": doc_id, "done": done, "total": total,
        "percent": int(done * 100 / total),
    }
    try:
        frappe.publish_realtime(
            KNOWLEDGE_PROGRESS_EVENT, payload, user=target)
    except Exception:
        logger.warning("knowledge_progress_publish_failed")
        return None
    return payload


# --- registry sync from the inference generation ---------------------------

GENERATION_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


def _fetch_all_sources() -> tuple[str, list[dict]]:
    """Complete paginated ``/knowledge/sources`` scan.

    Returns ``(generation, sources)``. Any malformed page, changed
    generation/total or exhausted page bound aborts with
    :class:`KnowledgeServiceError`, so a caller can never mistake a partial
    scan for the full generation (and never deletes on one).
    """
    sources: dict[str, dict] = {}
    generation = ""
    total = None
    received = 0
    offset = 0
    for _page in range(MAX_SYNC_PAGES):
        data = _service_get(
            SOURCES_PATH, {"limit": SYNC_PAGE_SIZE, "offset": offset})
        if data is None:
            raise KnowledgeServiceError("http_404")
        current = data.get("generation")
        if (not isinstance(current, str)
                or GENERATION_PATTERN.fullmatch(current) is None):
            raise KnowledgeServiceError("invalid_response")
        if generation and current != generation:
            raise KnowledgeServiceError("generation_changed")
        generation = current
        page_total = data.get("total")
        if not _valid_count(page_total):
            raise KnowledgeServiceError("invalid_response")
        if total is None:
            total = page_total
        elif page_total != total:
            raise KnowledgeServiceError("generation_changed")
        page = data.get("sources")
        if not isinstance(page, list):
            raise KnowledgeServiceError("invalid_response")
        for item in page:
            if not isinstance(item, dict) or not valid_doc_id(item.get("doc_id")):
                raise KnowledgeServiceError("invalid_response")
        for item in page:
            sources.setdefault(item["doc_id"], item)
        received += len(page)
        offset += len(page)
        if received >= total:
            return generation, list(sources.values())
        if not page:
            break
    raise KnowledgeServiceError("incomplete_scan")


def _registry_rows(site: str) -> dict[str, dict]:
    """Every in-scope registry row, paginated and bounded, keyed by doc_id."""
    fields = ["name", "doc_id", "hash", "status", "version", "chunks",
              "site", "title", "source"]
    rows: dict[str, dict] = {}
    offset = 0
    while offset < MAX_SYNC_REGISTRY_ROWS:
        page = frappe.get_all(
            KNOWLEDGE_DOCTYPE, filters=_site_filter(site), fields=fields,
            limit=SYNC_PAGE_SIZE, limit_start=offset, ignore_permissions=True)
        if not isinstance(page, list) or not page:
            break
        for row in page:
            if isinstance(row, dict) and valid_doc_id(row.get("doc_id")):
                rows.setdefault(row["doc_id"], row)
        offset += len(page)
        if len(page) < SYNC_PAGE_SIZE:
            break
    return rows


def _sync_one_source(item: dict, row: dict | None, generation: str) -> bool:
    """Upsert one service source; returns True when the registry changed."""
    doc_id = item["doc_id"]
    new_hash = item.get("hash")
    new_hash = new_hash if hash_is_valid(new_hash) else ""
    previous_hash = (row.get("hash") or "") if row else ""
    previous_version = _as_count(row.get("version")) if row else 0
    if row is None:
        version = 1
    elif new_hash and new_hash != previous_hash:
        # A changed document is a new version; identical content is not.
        version = previous_version + 1
    else:
        version = previous_version
    source_type = _as_select(item.get("source_type"), SOURCE_TYPES) or "company_doc"
    audience = _as_select(item.get("audience"), AUDIENCES) or "both"
    item_site = item.get("site")
    item_site = item_site.strip() if isinstance(item_site, str) else ""
    title = _bounded((row or {}).get("title") or doc_id, MAX_TITLE_CHARS) or doc_id
    source = _bounded(
        (row or {}).get("source") or f"nexmate-service:{generation}",
        MAX_SOURCE_CHARS)
    chunks = _as_count(item.get("chunks"))
    upsert_document(
        doc_id, title=title, source=source, source_type=source_type,
        audience=audience, version=version, chunks=chunks, hash=new_hash,
        site=item_site, refresh_counts=True)
    if row is None:
        return True
    return ((row.get("hash") or "") != new_hash
            or _as_count(row.get("chunks")) != chunks
            or (row.get("status") or "active") != "active"
            or _as_count(row.get("version")) != version)


def sync_registry_from_service() -> dict:
    """Mirror the active inference generation into the Knowledge registry.

    Every source in the generation is upserted (chunks/hash/site/type/audience
    from the service; the version advances only when the hash changed). A
    registry row is marked deleted ONLY when it is absent after a complete
    pagination scan, so a partial or failed scan never deletes anything. Only
    rows in the caller's site scope are touched; another site's source is
    never mirrored or deleted from here.
    """
    _user, site = _caller()
    result = {"ok": False, "generation": "", "created": 0, "updated": 0,
              "unchanged": 0, "skipped": 0, "deleted": 0, "failed": 0,
              "detail": ""}
    try:
        generation, sources = _fetch_all_sources()
    except KnowledgeServiceError as exc:
        result["detail"] = _bounded(str(exc), 200)
        _record_audit("knowledge_sync", "sync", "failed", site)
        return result
    rows = _registry_rows(site)
    seen = set()
    for item in sources:
        doc_id = item["doc_id"]
        seen.add(doc_id)
        item_site = item.get("site")
        item_site = item_site.strip() if isinstance(item_site, str) else ""
        if item_site and item_site != site:
            result["skipped"] += 1
            continue
        row = rows.get(doc_id)
        if row is not None and (row.get("status") or "active") in (
                "superseded", "deleted"):
            result["skipped"] += 1
            continue
        try:
            changed = _sync_one_source(item, row, generation)
        except Exception:
            result["failed"] += 1
            logger.warning("knowledge_sync_row_failed")
            if row is not None:
                _mark_source_failed(doc_id, "registry_sync_failed")
            continue
        if row is None:
            result["created"] += 1
        elif changed:
            result["updated"] += 1
        else:
            result["unchanged"] += 1
    for doc_id, row in rows.items():
        if doc_id in seen:
            continue
        if (row.get("status") or "active") not in ("active", "failed"):
            continue
        try:
            mark_deleted(doc_id, storage_confirmed=True)
            result["deleted"] += 1
        except Exception:
            result["failed"] += 1
            logger.warning("knowledge_sync_delete_failed")
    result["ok"] = True
    result["generation"] = generation
    _record_audit("knowledge_sync", generation, "success", site)
    return result


# --- codebase onboarding ----------------------------------------------------

def _valid_site(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 255
            and value == value.strip()
            and not any(ord(ch) < 32 or ord(ch) == 127 for ch in value))


def _configured_list(name: str, default: tuple[str, ...]) -> list[str]:
    """A non-empty list of strings from site config, or the default."""
    value = frappe.conf.get(name, list(default))
    if (not isinstance(value, (list, tuple)) or not value
            or not all(isinstance(item, str) and item.strip()
                       for item in value)):
        frappe.throw(f"{name} is misconfigured.")
    return [item.strip() for item in value]


def code_source_roots() -> list[str]:
    """Realpaths of the directories local onboarding may read."""
    return [os.path.realpath(root) for root in _configured_list(
        "nexmate_code_source_roots", DEFAULT_CODE_SOURCE_ROOTS)]


def github_clone_hosts() -> list[str]:
    """Normalized hosts GitHub onboarding may clone from."""
    return [host.lower().rstrip(".")
            for host in _configured_list(
                "nexmate_code_github_hosts", DEFAULT_GITHUB_HOSTS)]


def _require_public_host(host: str) -> None:
    """Resolve ``host`` and refuse private/link-local/loopback targets.

    DNS is resolved before anything is cloned so a hostname that points at
    the server itself (or its private network / metadata address) is refused.
    A resolution failure is a refusal too: the target cannot be verified.
    """
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        frappe.throw("The GitHub host could not be resolved.")
    addresses = {info[4][0] for info in infos if len(info) > 4 and info[4]}
    if not addresses:
        frappe.throw("The GitHub host could not be resolved.")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(str(address).split("%", 1)[0])
        except ValueError:
            frappe.throw("The GitHub host resolved to an invalid address.")
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            frappe.throw(
                "The GitHub host must not resolve to a private or local "
                "address.")


def validate_codebase_location(kind: str, location: str) -> str:
    """Validate and normalize an onboarding location; returns it canonical.

    ``local`` must be an absolute, existing directory inside a configured
    source root: its realpath is returned, and a path that resolves outside
    itself through a symlink is refused (the walk separately refuses per-file
    escapes). ``github`` must be an https:// URL without embedded credentials,
    query or fragment, on an allowlisted host that resolves to a public
    address.
    """
    if kind not in ("local", "github"):
        frappe.throw("kind must be 'local' or 'github'.")
    if (not isinstance(location, str) or not location.strip()
            or len(location) > MAX_SOURCE_CHARS
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in location)):
        frappe.throw("location is required and must be a bounded path or URL.")
    location = location.strip()
    if kind == "local":
        if not os.path.isabs(location):
            frappe.throw("A local codebase must be an absolute directory path.")
        given = os.path.abspath(location)
        real = os.path.realpath(given)
        if not os.path.isdir(real):
            frappe.throw("The local codebase directory does not exist.")
        try:
            inside = os.path.commonpath([real, given]) == given
        except ValueError:
            inside = False
        if not inside:
            frappe.throw(
                "The local codebase path must not escape through a symlink.")
        if not any(_within_root(root, real) for root in code_source_roots()):
            frappe.throw(
                "The local codebase must be inside a configured source root.")
        return real
    parsed = urlsplit(location)
    if (parsed.scheme != "https" or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment):
        frappe.throw(
            "The GitHub location must be an https:// URL without "
            "credentials, query or fragment.")
    host = parsed.hostname.lower().rstrip(".")
    if host not in github_clone_hosts():
        frappe.throw("The GitHub host is not allowed.")
    _require_public_host(host)
    return location


def enqueue_codebase_index(kind: str, location: str, site: str,
                           requesting_user: str | None = None) -> dict:
    """Queue :func:`index_codebase_job` on the long queue; returns its id."""
    if not _valid_site(site):
        frappe.throw("site is required.")
    if kind not in ("local", "github"):
        frappe.throw("kind must be 'local' or 'github'.")
    try:
        job = frappe.enqueue(
            "erpnext_ai_copilot.knowledge_registry.index_codebase_job",
            queue="long", timeout=CODEBASE_JOB_TIMEOUT,
            kind=kind, location=location, site=site,
            requesting_user=requesting_user)
    except Exception:
        logger.warning("codebase_enqueue_failed")
        frappe.throw("Could not queue the codebase indexing job.")
    job_id = getattr(job, "id", None)
    return {"ok": True, "queued": True, "kind": kind,
            "job_id": _bounded(str(job_id or ""), 140)}


def _within_root(root: str, path: str) -> bool:
    try:
        return os.path.commonpath(
            [os.path.realpath(root), os.path.realpath(path)]) == os.path.realpath(root)
    except ValueError:
        return False


def _iter_codebase_files(root: str, repo_key: str = ""):
    """Allowed files under ``root``, capped, skipping hidden/ignored/escaped."""
    root = os.path.realpath(root)
    count = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [
            name for name in sorted(dirnames)
            if not name.startswith(".") and name not in CODEBASE_IGNORED_DIRS
            and _within_root(root, os.path.join(dirpath, name))
        ]
        for filename in sorted(filenames):
            if count >= CODEBASE_MAX_FILES:
                return
            if filename.startswith("."):
                continue
            if (os.path.splitext(filename)[1].lower()
                    not in CODEBASE_ALLOWED_SUFFIXES):
                continue
            full = os.path.join(dirpath, filename)
            real = os.path.realpath(full)
            if not _within_root(root, real):
                continue
            try:
                stat = os.stat(real)
            except OSError:
                continue
            if not os.path.isfile(real) or stat.st_size > CODEBASE_MAX_FILE_BYTES:
                continue
            rel = os.path.relpath(real, root)
            if code_doc_id(repo_key, rel) is None:
                # The registry's doc_id bound is the tightest one; a longer
                # path would silently collide instead of being distinct.
                continue
            count += 1
            yield rel, real, stat


def repository_key(kind: str, location: str) -> str:
    """Stable repository key prefixed to every code doc_id.

    Two repositories with the same relative file must never collide in the
    registry (indexing repo B would otherwise delete repo A's chunks): a
    GitHub repository is keyed by its canonical host/owner/name, a local
    directory by its basename plus eight hex digits of its realpath. A key
    too long for a doc_id is replaced by its own hash.
    """
    if kind == "github":
        parsed = urlsplit(location)
        path = parsed.path.strip("/")
        if path.endswith(".git"):
            path = path[:-4]
        host = (parsed.hostname or "").lower().rstrip(".")
        key = f"repo:{host}/{path}".rstrip("/") if path else f"repo:{host}"
    else:
        real = os.path.realpath(location)
        base = os.path.basename(real.rstrip(os.sep)) or "root"
        digest = hashlib.sha256(real.encode("utf-8")).hexdigest()[:8]
        key = f"repo:local:{base}-{digest}"
    if len(key) > MAX_REPO_KEY_CHARS:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
        return f"{HASHED_REPO_PREFIX}{digest}"
    return key


def code_doc_id(key: str, rel: str) -> str | None:
    """``<repository key>/<relative path>`` bounded to the doc_id limit."""
    candidate = f"{key}/{rel}"
    if len(candidate) <= MAX_DOC_ID_CHARS:
        return candidate
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    candidate = f"{HASHED_REPO_PREFIX}{digest}/{rel}"
    return candidate if len(candidate) <= MAX_DOC_ID_CHARS else None


def _read_code_document(rel: str, path: str, stat, site: str,
                        url_base: str | None, repo_key: str) -> dict | None:
    """One ingest document from a file, or None when it must be skipped."""
    doc_id = code_doc_id(repo_key, rel)
    if doc_id is None:
        return None
    try:
        with open(path, "rb") as handle:
            raw = handle.read(CODEBASE_MAX_FILE_BYTES + 1)
    except OSError:
        return None
    if not raw or len(raw) > CODEBASE_MAX_FILE_BYTES:
        return None
    text = raw.decode("utf-8", errors="replace")
    if not text.strip() or "\x00" in text:
        return None
    updated = datetime.fromtimestamp(
        stat.st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
    url_or_path = f"{url_base.rstrip('/')}/{rel}" if url_base else path
    return {
        "text": text,
        "metadata": {
            "source_type": "code", "visibility": "company", "site": site,
            "audience": "developer", "erpnext_version": "16",
            "doc_id": doc_id, "document_id": doc_id, "ref_doc_id": doc_id,
            "title": _bounded(doc_id, MAX_TITLE_CHARS) or doc_id,
            "updated": updated,
            "url_or_path": _bounded(url_or_path, MAX_SOURCE_CHARS),
            "hash": hashlib.sha256(raw).hexdigest(),
            "section": "",
        },
    }


def _progress_label(location: str) -> str:
    """A stable, bounded doc_id used as the progress key on the page."""
    base = str(location).rstrip("/").rsplit("/", 1)[-1] or "codebase"
    if base.endswith(".git"):
        base = base[:-4]
    label = "".join(
        ch for ch in f"codebase:{base}" if ord(ch) >= 32 and ord(ch) != 127)
    return label[:MAX_DOC_ID_CHARS].strip() or "codebase"


def _register_code_document(metadata: dict) -> str:
    """Upsert the registry row for one ingested code document."""
    doc_id = metadata["doc_id"]
    row = _exact_row(doc_id)
    previous_hash = (row.get("hash") or "") if row else ""
    previous_version = _as_count(row.get("version")) if row else 0
    if row is None:
        version = 1
    elif metadata["hash"] != previous_hash:
        version = previous_version + 1
    else:
        version = previous_version
    # The service's chunk count for this file is unknown here; the registry
    # sync reads it from the generation. Keep a known count only while the
    # content hash is unchanged.
    chunks = _as_count(row.get("chunks")) if (
        row and metadata["hash"] == previous_hash) else 0
    return upsert_document(
        doc_id, title=metadata["title"], source=metadata["url_or_path"],
        source_type="code", audience="developer", version=version,
        chunks=chunks, hash=metadata["hash"], site=metadata["site"],
        refresh_counts=True)


def _fail_code_document(metadata: dict, reason: str) -> None:
    """Mark one failed code document, creating its row first if needed."""
    doc_id = metadata["doc_id"]
    if document_name_for(doc_id) is None:
        try:
            upsert_document(
                doc_id, title=metadata["title"],
                source=metadata["url_or_path"], source_type="code",
                audience="developer", version=1, chunks=0,
                hash=metadata["hash"], site=metadata["site"])
        except Exception:
            logger.warning("codebase_failure_register_failed")
            return
    _mark_source_failed(doc_id, reason)


def _clone_codebase(url: str, target: str) -> bool:
    """Shallow single-branch clone with a hard timeout; never logs output.

    ``GIT_TERMINAL_PROMPT=0`` makes a private/invalid repository fail fast
    instead of waiting for credentials until the timeout.
    """
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        completed = subprocess.run(
            ["git", "clone", "--depth", "1", "--single-branch", url, target],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=CODEBASE_CLONE_TIMEOUT, check=False, env=env)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return completed.returncode == 0 and os.path.isdir(target)


def _index_codebase_directory(root: str, site: str,
                              requesting_user: str | None,
                              url_base: str | None) -> dict:
    """Batch one directory tree into ``/knowledge/ingest`` with progress.

    Every doc_id carries the repository key (``repo:.../<relative path>``) so
    two repositories with the same relative file never overwrite each other.
    """
    repo_key = repository_key(
        "github" if url_base else "local", url_base or root)
    files = list(_iter_codebase_files(root, repo_key))
    total = len(files)
    label = _progress_label(url_base or root)
    batch: list[dict] = []
    batch_bytes = 0
    indexed = failed = consecutive = 0

    def flush(done: int) -> bool:
        nonlocal batch, batch_bytes, indexed, failed, consecutive
        if not batch:
            return True
        documents, batch, batch_bytes = batch, [], 0
        try:
            _service_request(INGEST_PATH, {"documents": documents},
                             read_timeout=INGEST_READ_TIMEOUT)
        except KnowledgeServiceError as exc:
            for entry in documents:
                _fail_code_document(entry["metadata"], str(exc))
            failed += len(documents)
            consecutive += 1
        else:
            for entry in documents:
                try:
                    _register_code_document(entry["metadata"])
                    indexed += 1
                except Exception:
                    failed += 1
                    logger.warning("codebase_registry_failed")
            consecutive = 0
        publish_indexing_progress(label, done, total, user=requesting_user)
        return consecutive < CODEBASE_MAX_CONSECUTIVE_FAILURES

    processed = 0
    for rel, path, stat in files:
        processed += 1
        entry = _read_code_document(rel, path, stat, site, url_base, repo_key)
        if entry is None:
            continue
        size = len(entry["text"].encode("utf-8"))
        if batch and (len(batch) >= CODEBASE_BATCH_SIZE
                      or batch_bytes + size > CODEBASE_MAX_BATCH_BYTES):
            if not flush(processed - 1):
                logger.warning("codebase_index_stopped_after_failures")
                return {"ok": True, "indexed": indexed, "failed": failed,
                        "total": total}
        batch.append(entry)
        batch_bytes += size
    flush(total)
    return {"ok": True, "indexed": indexed, "failed": failed, "total": total}


def index_codebase_job(kind: str, location: str, site: str,
                       requesting_user: str | None = None) -> dict:
    """Background indexing of one codebase into company knowledge.

    Enqueued by the dashboard on the ``long`` queue. GitHub URLs are cloned
    shallowly into a temporary directory (300 s timeout, always cleaned up);
    local directories are walked in place. Files are batched to
    ``/knowledge/ingest``, progress is published per batch to the requesting
    user, and each batch's registry rows are upserted; batch failures are
    marked failed and the run continues, bounded. Runs only for a site.
    """
    if not _valid_site(site):
        logger.warning("codebase_index_refused_no_site")
        return {"ok": False, "error": "site_required", "indexed": 0,
                "failed": 0, "total": 0}
    try:
        location = validate_codebase_location(kind, location)
    except Exception:
        logger.warning("codebase_index_invalid_location")
        return {"ok": False, "error": "invalid_location", "indexed": 0,
                "failed": 0, "total": 0}
    if kind == "github":
        try:
            with tempfile.TemporaryDirectory(
                    prefix="nexmate-codebase-") as tmp:
                root = os.path.join(tmp, "repo")
                if not _clone_codebase(location, root):
                    logger.warning("codebase_clone_failed")
                    return {"ok": False, "error": "clone_failed", "indexed": 0,
                            "failed": 0, "total": 0}
                return _index_codebase_directory(
                    root, site, requesting_user, location)
        except OSError:
            logger.warning("codebase_clone_failed")
            return {"ok": False, "error": "clone_failed", "indexed": 0,
                    "failed": 0, "total": 0}
    return _index_codebase_directory(location, site, requesting_user, None)


# --- role bootstrap ---------------------------------------------------------

def ensure_knowledge_role() -> bool:
    """Create the app's knowledge role once; idempotent and never fatal.

    Wired through ``after_install``/``after_migrate`` so the permission row in
    the DocType JSON has a role to grant. A failure is logged, not raised.
    """
    try:
        if frappe.db.exists("Role", KNOWLEDGE_ROLE):
            return False
        frappe.get_doc({
            "doctype": "Role", "role_name": KNOWLEDGE_ROLE, "desk_access": 1,
        }).insert(ignore_permissions=True)
        return True
    except Exception:
        logger.warning("knowledge_role_ensure_failed")
        return False
