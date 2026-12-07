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
``nexmate_knowledge_indexing`` published to the document room
``NexMate Knowledge Document/<record name>`` with the payload
``{"doc_id", "done", "total", "percent"}``. The indexing job calls
:func:`publish_indexing_progress`; publishing is display-only and never fatal.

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

import logging
import re
from datetime import datetime, timezone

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
MAX_DASHBOARD_ROWS = 100

HASH_PATTERN = re.compile(r"[0-9a-f]{64}")

#: Inference endpoints owned by ``service/knowledge.py``. The Frappe side only
#: forwards the doc_id; the service owns chunk storage and decides whether the
#: request can be served.
REINDEX_PATH = "/knowledge/reindex"
DELETE_PATH = "/knowledge/delete"
SERVICE_CONNECT_TIMEOUT = 5
SERVICE_READ_TIMEOUT = 60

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


def upsert_document(doc_id: str, *, title: str, source: str,
                    source_type: str, audience: str, version: int,
                    chunks: int, hash: str, site: str,
                    uploaded_by: str | None = None) -> str:
    """Create or update the registry row for ``doc_id``; returns its name.

    Unchanged content (same non-empty sha256) on an active row is a no-op that
    returns the existing name, so re-ingestion never duplicates a source. A
    changed document updates the same row (version/hash/chunk count) and, when
    the row was ``failed``, returns it to ``active``. Deleted and superseded
    rows are not resurrected.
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
                and (existing.get("status") or "active") == "active"):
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


def _visible_rows() -> list[dict]:
    """Rows the caller may read, always bounded to the caller's site.

    ``frappe.get_list`` applies DocType and User permissions; the site filter
    is enforced again here because site isolation is absolute and does not
    depend on role configuration. Public rows (empty site) are identical on
    every site and stay visible.
    """
    _user, site = _caller()
    rows = frappe.get_list(KNOWLEDGE_DOCTYPE, fields=list(DASHBOARD_FIELDS))
    return [row for row in rows
            if not row.get("site") or row.get("site") == site]


def _as_count(value: object) -> int:
    return value if _valid_count(value) else 0


def _as_select(value: object, allowed: tuple[str, ...]) -> str:
    return value if value in allowed else ""


def dashboard_data() -> dict:
    """Dashboard payload for the caller's permitted rows.

    KPIs count ``active`` sources and their chunks plus ``failed`` jobs. The
    per-source list is capped at :data:`MAX_DASHBOARD_ROWS`; every value is
    bounded, so the payload stays small as the corpus grows.
    """
    rows = _visible_rows()
    active = [row for row in rows if row.get("status") == "active"]
    failed = [row for row in rows if row.get("status") == "failed"]
    return {
        "kpis": {
            "sources": len(active),
            "chunks": sum(_as_count(row.get("chunks")) for row in active),
            "failed_jobs": len(failed),
        },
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

def _service_request(path: str, payload: dict) -> dict:
    """POST one bounded action to the inference service.

    Reuses the existing gateway configuration (``copilot_api_base`` and
    ``nexmate_service_key`` from the site config, ``X-NexMate-Key`` header):
    no new credential is introduced. The URL/key validation is the same
    helper the gateway uses.
    """
    from . import api as api_module

    base = api_module._inference_base()
    key = frappe.conf.get("nexmate_service_key")
    if base is None or not api_module._valid_key(key):
        raise KnowledgeServiceError("NexMate gateway configuration error.")
    try:
        response = requests.post(
            base + path, json=payload,
            headers={"X-NexMate-Key": key},
            timeout=(SERVICE_CONNECT_TIMEOUT, SERVICE_READ_TIMEOUT),
            allow_redirects=False)
    except requests.RequestException:
        raise KnowledgeServiceError("Inference service unreachable.") from None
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
    deleted = data.get("deleted_rows")
    if _valid_count(deleted):
        return f"deleted_rows={deleted}"
    generation = data.get("generation")
    if isinstance(generation, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", generation):
        return f"generation={generation}"
    return "accepted"


def _action_result(doc_id: str, *, ok: bool, status: str,
                   detail: str) -> dict:
    return {
        "ok": bool(ok),
        "doc_id": _bounded(doc_id, MAX_DOC_ID_CHARS),
        "status": _bounded(status, 20),
        "detail": _bounded(detail, 200),
    }


def _record_failure(doc, reason: str) -> None:
    """Persist a bounded failure reason without changing the status."""
    doc.update({"failure_reason": _bounded(reason, MAX_SHORT_TEXT),
                "updated_at": _now()})
    doc.save()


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


def request_reindex(doc_id: str) -> dict:
    """Ask the inference service to re-index one source.

    The registry row is never rewritten from a request; a service failure is
    recorded as a bounded ``failure_reason`` and reported.
    """
    doc = _required_document(doc_id)
    _require_actionable(doc)
    try:
        data = _service_request(REINDEX_PATH, {"doc_id": doc_id})
    except KnowledgeServiceError as exc:
        _record_failure(doc, str(exc))
        _record_audit("knowledge_reindex", doc_id, "failed", doc.get("site"))
        return _action_result(doc_id, ok=False,
                              status=doc.get("status") or "active",
                              detail=str(exc))
    _record_audit("knowledge_reindex", doc_id, "success", doc.get("site"))
    return _action_result(doc_id, ok=True,
                          status=doc.get("status") or "active",
                          detail=_service_message(data))


def delete_source(doc_id: str) -> dict:
    """Delete every chunk of one source, then mark the registry row deleted.

    The registry is marked deleted only after the service confirms the
    storage deletion. On service failure the row keeps its status and gets a
    bounded ``failure_reason``.
    """
    doc = _required_document(doc_id)
    _require_actionable(doc)
    try:
        data = _service_request(DELETE_PATH, {"doc_id": doc_id})
    except KnowledgeServiceError as exc:
        _record_failure(doc, str(exc))
        _record_audit("knowledge_delete", doc_id, "failed", doc.get("site"))
        return _action_result(doc_id, ok=False,
                              status=doc.get("status") or "active",
                              detail=str(exc))
    mark_deleted(doc_id, storage_confirmed=True)
    _record_audit("knowledge_delete", doc_id, "success", doc.get("site"))
    return _action_result(doc_id, ok=True, status="deleted",
                          detail=_service_message(data))


def deactivate_source(doc_id: str) -> dict:
    """Supersede one source from the dashboard; audited."""
    doc = _required_document(doc_id)
    version = doc.get("version")
    mark_superseded(doc_id, version if _valid_count(version) else 0)
    _record_audit("knowledge_deactivate", doc_id, "success", doc.get("site"))
    return _action_result(doc_id, ok=True, status="superseded",
                          detail="deactivated")


# --- realtime progress ------------------------------------------------------

def publish_indexing_progress(doc_id: str, done: int,
                              total: int) -> dict | None:
    """Publish one chunking-progress tick; returns the payload or None.

    Channel (documented in the module docstring): realtime event
    ``nexmate_knowledge_indexing`` in the room of the registry document.
    Invalid values are dropped, and a publish failure is display-only.
    """
    if (not valid_doc_id(doc_id) or not _valid_count(done)
            or not _valid_count(total) or total <= 0 or done > total):
        return None
    name = document_name_for(doc_id)
    if name is None:
        return None
    payload = {
        "doc_id": doc_id, "done": done, "total": total,
        "percent": int(done * 100 / total),
    }
    try:
        frappe.publish_realtime(
            KNOWLEDGE_PROGRESS_EVENT, payload,
            doctype=KNOWLEDGE_DOCTYPE, docname=name)
    except Exception:
        logger.warning("knowledge_progress_publish_failed")
        return None
    return payload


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
