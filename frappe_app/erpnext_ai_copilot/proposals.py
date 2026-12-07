"""Durable tool proposal lifecycle (M5 durable-tool-execution).

Frappe is authoritative when available (DocType NexMate Tool Proposal with
row-locking). When Frappe is unavailable (unit tests without bench, or
`NEXMATE_DURABLE_FALLBACK=1`), proposals persist as JSON files under
`data/durable_proposals/<id>.json` with the same semantics: immutable
payload hash, actor/site binding, expiry, status transitions, advisory lock
per target, and idempotency key.

Statuses: pending → approved/rejected/superseded → executing →
succeeded/failed/denied/uncertain → reconciled / audit_pending / conflicting /
expired. Any change to payload/target/reason after approval requires a new
proposal.

The Phase 1 normalized draft-write lifecycle lives in the `write` section of
this module: canonical full-payload and approval-snapshot hashes, idempotency
scope, target locking and an explicit three-way decision. Legacy M5 records are
never executable through it.

All state transitions are durably persisted and audited via audit.py;
already-delivered answers are never retracted.
"""

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

try:
    import frappe
    HAS_FRAPPE = True
except Exception:
    frappe = None  # type: ignore
    HAS_FRAPPE = False

logger = logging.getLogger("nexmate.proposals")

# App-local durable contract (M5 frozen, mirrored from tools/contracts.py).
# Intentionally duplicated (not imported) so the Frappe app is
# runtime-self-contained and never requires repo-root `config.py`,
# `tools/`, or `service/` on PYTHONPATH. See Phase 4A: Frappe control-plane
# concern (A), inference/service config is (B) and must not be imported here.
# If tools/contracts.py changes code_edit/business_write semantics, update
# this mirror and tests/test_hardening.py::ContractMirrorTest (which asserts
# parity) — do NOT reintroduce a cross-boundary import.
PROPOSAL_FIELDS = (
    "operation",
    "target",
    "payload",
    "diff_preview",
    "reason",
    "actor",
    "site",
    "correlation",
    "expiry",
    "preconditions",
    "payload_hash",
    "status",
    "approver",
    "executed_at",
)

PROPOSAL_STATUSES = (
    "pending",
    "approved",
    "rejected",
    "executing",
    "succeeded",
    "failed",
    "denied",
    "uncertain",
    "reconciled",
    "audit_pending",
    "conflicting",
    "expired",
    "superseded",
)

#: Phase 1 normalized draft-write contract (desk-business-write-proposals).
WRITE_SCHEMA_VERSION = 1
WRITE_OPERATION = "business_write"
WRITE_DECISIONS = ("approve", "edit", "reject")
WRITE_APPROVE = "approve"
WRITE_EDIT = "edit"
TARGET_LOCK_DOCTYPE = "NexMate Write Target Lock"
MAX_DECISION_REASON_CHARS = 500
MAX_IDEMPOTENCY_KEY_CHARS = 128

# ``CONTROL_DOCTYPES`` is defined beside ``TOOL_PROPOSAL_DOCTYPE`` below.

#: Fields Frappe owns after creation. Every other business field is immutable
#: through the ORM (also enforced by the DocType controller).
TRANSITION_FIELDS = (
    "status", "approver", "executed_at", "decision", "decision_reason",
    "decided_at", "result_docname", "result_docstatus", "result_modified",
    "repair_status", "repair_reason", "repaired_by", "repaired_at",
)

_DATETIME_RECORD_FIELDS = frozenset({
    "expiry", "decided_at", "executed_at", "result_modified", "repaired_at",
})

_INT_RECORD_FIELDS = frozenset({
    "proposal_schema_version", "expected_docstatus", "result_docstatus",
})

def advisory_lock_key(site: str, target: str) -> str:
    """Site-isolated advisory lock key (mirrors tools/contracts.py)."""
    return f"{site}:{target}"


def _fallback_base_dir() -> Path:
    """Isolated dev/test fallback base without repo-root config import.

    Explicit `NEXMATE_DURABLE_DIR` wins (isolated tests). Otherwise, when
    running inside Frappe, use the site's private files area
    (`frappe.get_site_path("private","files","nexmate_durable")`); when
    Frappe is unavailable (offline unit tests), fall back to
    `<app>/private/durable_fallback` derived from this file's location.
    Never imports repo-root `config.py` and never assumes `~/ERPNext-AI`,
    WSL paths, or Docker layout. Production without Frappe fails closed
    before reaching here (see _require_durable_store).
    """
    explicit = os.environ.get("NEXMATE_DURABLE_DIR")
    if explicit:
        return Path(explicit)
    if HAS_FRAPPE:
        try:
            site_private = frappe.get_site_path("private", "files", "nexmate_durable")  # type: ignore
            return Path(site_private)
        except Exception:
            pass
    # Offline/unit-test fallback: <app>/private/durable_fallback
    # (this file is at <app>/erpnext_ai_copilot/proposals.py in Frappe,
    # or <repo>/frappe_app/erpnext_ai_copilot/proposals.py in repo).
    return Path(__file__).resolve().parent / "private" / "durable_fallback"


def _fallback_dir() -> Path:
    d = _fallback_base_dir() / "durable_proposals"
    d.mkdir(parents=True, exist_ok=True)
    return d


TOOL_PROPOSAL_DOCTYPE = "NexMate Tool Proposal"

#: The only DocTypes for which a guarded control-plane helper may bypass
#: DocType permissions. The business target is never in this set.
CONTROL_DOCTYPES = frozenset({
    TOOL_PROPOSAL_DOCTYPE,
    "NexMate Audit Entry",
    TARGET_LOCK_DOCTYPE,
    "NexMate Write DocType Rule",
    "NexMate Write Field Rule",
})

PROPOSAL_ID_PATTERN = "NMTP-"
DEFAULT_EXPIRY_MINUTES = 15
# Correlation length: UUID hex
CORRELATION_BYTES = 8

# In-memory advisory locks for fallback (plus file locks when needed).
# Explicitly isolated dev/test only; Frappe branch uses SELECT FOR UPDATE.
_FALLBACK_LOCKS: dict[str, str] = {}
_FALLBACK_LOCK_OWNER: dict[str, str] = {}
# Serializes fallback lock reclamation within one process. Cross-process
# reclaim is dev/test-only; the Frappe branch below uses a row lock.
_FALLBACK_LOCK_MUTEX = threading.Lock()

class ProposalError(Exception):
    def __init__(self, category: str, detail: str):
        super().__init__(detail)
        self.category = category
        self.detail = detail

class UnknownProposal(ProposalError): pass
class NotOwnedProposal(ProposalError): pass
class ExpiredProposal(ProposalError): pass
class ConflictingProposal(ProposalError): pass

def _canonical_preconditions(preconditions: dict[str, Any] | None) -> str:
    """Deterministic canonicalization for integrity hashing.

    Empty/None → empty string. Otherwise JSON with sorted keys and compact
    separators, so field order never affects the hash. Non-serializable
    values fail loud (no silent canonicalization).
    """
    if not preconditions:
        return ""
    return json.dumps(dict(preconditions), sort_keys=True, separators=(",", ":"))


def _payload_hash(
    operation: str,
    target: str,
    payload: str,
    diff: str,
    reason: str,
    preconditions: dict[str, Any] | None = None,
    site: str | None = None,
) -> str:
    """Integrity hash over the exact execution-relevant contract.

    Covers operation, target, payload, diff, reason, canonical preconditions,
    and site (when supplied). Any change to an execution-relevant field
    invalidates the approved proposal and requires a new proposal. The
    canonicalization is deterministic; see _canonical_preconditions.
    """
    h = hashlib.sha256()
    for part in (
        operation,
        target,
        payload or "",
        diff or "",
        reason or "",
        _canonical_preconditions(preconditions),
        site or "",
    ):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()

def _now_ts() -> float:
    return time.time()

def _expiry_ts(minutes: int | None = None) -> float:
    mins = minutes if minutes is not None else DEFAULT_EXPIRY_MINUTES
    return _now_ts() + mins * 60

def _correlation_id() -> str:
    return uuid.uuid4().hex[:16]

def _current_user() -> str:
    if HAS_FRAPPE and frappe and getattr(frappe, "session", None):
        try:
            user = frappe.session.user
            if user and user != "Guest":
                return user
        except Exception:
            pass
    return os.environ.get("NEXMATE_TEST_USER", "Administrator")

def _current_site() -> str:
    if HAS_FRAPPE and frappe and getattr(frappe.local, "site", None):
        site = getattr(frappe.local, "site", None)
        if site:
            return site
    return os.environ.get("NEXMATE_TEST_SITE", "test_site")

def _valid_identity(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 255 and value == value.strip()

def _should_use_frappe() -> bool:
    if os.environ.get("NEXMATE_DURABLE_FALLBACK") == "1":
        return False
    if not HAS_FRAPPE:
        return False
    try:
        # If frappe.db exists and we have a site, use DocType; otherwise fallback.
        return bool(getattr(frappe, "db", None) and _current_site())
    except Exception:
        return False


def _is_production() -> bool:
    """Production by default (matches config.NEXMATE_ENV default).

    Explicit `NEXMATE_ENV=development` is required for isolated dev/test
    fallback; any other value (including unset) is production and fails closed.
    """
    return os.environ.get("NEXMATE_ENV", "production") != "development"


def _fallback_explicitly_allowed() -> bool:
    """Explicit isolated dev/test mode only.

    `NEXMATE_DURABLE_FALLBACK=1` is the sole explicit opt-in for local JSON
    fallback. Absent by default → fail closed. Documented in DEVELOPMENT.md
    as offline-test only; must never be set in production. Even when set,
    it is explicit, never silent.
    """
    return os.environ.get("NEXMATE_DURABLE_FALLBACK") == "1"


def _require_durable_store() -> None:
    """Fail closed when authoritative Frappe is unavailable and no explicit fallback.

    Production (default) + Frappe unavailable + flag absent → ProposalError.
    Explicit `NEXMATE_DURABLE_FALLBACK=1` allows isolated dev/test file fallback.
    Frappe-backed path remains functional when available.
    """
    if _should_use_frappe():
        return
    if _fallback_explicitly_allowed():
        return
    raise ProposalError(
        "frappe_unavailable",
        "Durable Frappe control plane unavailable; failing closed, no local "
        "fallback (production requires Frappe DocType; set "
        "NEXMATE_DURABLE_FALLBACK=1 only for explicit isolated dev/test)",
    )


# ---------------------------------------------------------------------------
# Guarded control-plane writes
# ---------------------------------------------------------------------------


def _require_control_doctype(doctype: str) -> None:
    """Refuse a permission bypass for anything but an enumerated NexMate record."""
    if doctype not in CONTROL_DOCTYPES:
        raise ProposalError(
            "forbidden_doctype_bypass",
            "ignore_permissions is limited to NexMate control DocTypes",
        )


def _control_insert(doctype: str, doc) -> None:
    _require_control_doctype(doctype)
    doc.insert(ignore_permissions=True)


def _control_save(doctype: str, doc) -> None:
    _require_control_doctype(doctype)
    doc.save(ignore_permissions=True)


def _control_delete(doctype: str, name: str) -> None:
    _require_control_doctype(doctype)
    frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)


def _record_audit_required(**kwargs) -> dict[str, Any]:
    """Write an audit leg that must be durable; any failure raises.

    ``audit.record_audit`` can return normally with ``audit_pending=True`` when
    the Frappe insert failed (explicit dev/test file fallback), so the returned
    value is inspected as well as exceptions.
    """
    from .audit import record_audit

    entry = record_audit(**kwargs)
    if not isinstance(entry, dict) or entry.get("audit_pending"):
        raise ProposalError("audit_unavailable", "Audit write was not confirmed durable")
    return entry


def _mark_audit_pending(record: dict[str, Any], doc, proposal_id: str,
                        reason: str) -> None:
    """Persist the repair-visible audit failure state before raising."""
    record["status"] = "audit_pending"
    record["repair_status"] = "pending"
    record["repair_reason"] = (reason or "")[:200]
    if doc is not None:
        _apply_record_to_doc(doc, record)
        _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
    else:
        _write_fallback(proposal_id, record)


def _audit_or_pending(record: dict[str, Any], doc, proposal_id: str, **kwargs) -> None:
    """Required audit for a leg whose business outcome is already fixed.

    In Frappe mode the write and this transition share one request
    transaction. If the audit insert fails, the only truthful outcome is a
    clean rollback: no business write, no ``audit_pending`` row that rollback
    would erase. The explicit offline fallback persists files durably, so it
    can keep the repair-visible ``audit_pending`` state.
    """
    try:
        _record_audit_required(**kwargs)
    except Exception as exc:
        if _should_use_frappe():
            raise ProposalError(
                "audit_unavailable",
                "Audit failed; the request was rolled back and no outcome is claimed",
            ) from exc
        _mark_audit_pending(record, doc, proposal_id, f"audit_failed:{type(exc).__name__}")
        raise ProposalError(
            "audit_pending",
            "Outcome recorded but its audit entry could not be persisted; repair required",
        ) from exc


# ---------------------------------------------------------------------------
# Fallback file helpers
# ---------------------------------------------------------------------------
def _fallback_path(proposal_id: str) -> Path:
    return _fallback_dir() / f"{proposal_id}.json"

def _read_fallback(proposal_id: str) -> dict[str, Any]:
    p = _fallback_path(proposal_id)
    if not p.exists():
        raise UnknownProposal("unknown_proposal", f"Unknown proposal {proposal_id!r}")
    return json.loads(p.read_text(encoding="utf-8"))

def _write_fallback(proposal_id: str, data: dict[str, Any]) -> None:
    p = _fallback_path(proposal_id)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(p)

def _list_fallback() -> list[dict[str, Any]]:
    out = []
    for p in _fallback_dir().glob("*.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out

# ---------------------------------------------------------------------------
# Frappe DocType helpers (when available)
# ---------------------------------------------------------------------------
def _frappe_get(proposal_id: str):
    try:
        doc = frappe.get_doc(TOOL_PROPOSAL_DOCTYPE, proposal_id, ignore_permissions=True)
    except frappe.DoesNotExistError:
        raise UnknownProposal("unknown_proposal", f"Unknown proposal {proposal_id!r}") from None
    return doc

def _doc_attr(doc, name, default=None):
    try:
        value = getattr(doc, name, default)
    except Exception:
        return default
    return default if value is None else value


def _frappe_to_dict(doc) -> dict[str, Any]:
    record = {
        "name": doc.name,
        "operation": doc.operation,
        "target": doc.target,
        "payload": doc.payload or "",
        "diff_preview": doc.diff_preview or "",
        "reason": doc.reason,
        "actor": doc.actor,
        "site": doc.site,
        "correlation": doc.correlation,
        "expiry": doc.expiry,
        "preconditions": json.loads(doc.preconditions) if doc.preconditions else {},
        "payload_hash": doc.payload_hash,
        "status": doc.status,
        "approver": doc.approver or "",
        "executed_at": doc.executed_at or "",
    }
    # Phase 1 normalized fields. Legacy M5 rows keep 0/empty defaults and are
    # never executable through the normalized path.
    for fieldname, default in (
        ("proposal_schema_version", 0),
        ("policy_version", ""),
        ("policy_snapshot_hash", ""),
        ("conversation_id", ""),
        ("docname", ""),
        ("action", ""),
        ("field_payload", ""),
        ("field_diff", ""),
        ("validation_summary", ""),
        ("expected_modified", ""),
        ("expected_docstatus", 0),
        ("permission_summary", ""),
        ("decision", ""),
        ("decision_reason", ""),
        ("decided_at", ""),
        ("idempotency_key", ""),
        ("idempotency_scope", ""),
        ("target_lock_key", ""),
        ("approval_snapshot_hash", ""),
        ("result_docname", ""),
        ("result_docstatus", 0),
        ("result_modified", ""),
        ("repair_status", ""),
        ("repair_reason", ""),
        ("repaired_by", ""),
        ("repaired_at", ""),
    ):
        value = _doc_attr(doc, fieldname, default)
        if fieldname in ("decided_at", "result_modified", "repaired_at"):
            value = _iso_from_value(value)
        record[fieldname] = value
    # `doctype` is reserved on a Frappe Document, so the column is
    # `target_doctype`; the internal/API contract still says `doctype`.
    record["doctype"] = _doc_attr(doc, "target_doctype", "")
    # Datetime columns come back as ``datetime`` objects; the canonical
    # payload hash needs the same ISO representation used at creation.
    record["expected_modified"] = _iso_from_value(
        _doc_attr(doc, "expected_modified", ""))
    record["expiry_ts"] = _doc_expiry_ts(doc)
    return record

def _doc_expiry_ts(doc) -> float:
    # Frappe datetime may be string or naive/aware datetime; interpret naive as UTC.
    # Frappe/MariaDB Datetime fields persist naive UTC (no suffix); .timestamp()
    # on naive assumes system local tz, so attach UTC explicitly to keep expiry
    # comparisons correct regardless of server TZ. Fail closed (0 → expired).
    expiry = doc.expiry
    if isinstance(expiry, str):
        try:
            import datetime
            dt = datetime.datetime.fromisoformat(expiry.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.timestamp()
        except Exception:
            return 0
    try:
        if hasattr(expiry, "timestamp"):
            import datetime as _dt
            if isinstance(expiry, _dt.datetime) and expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=_dt.timezone.utc)
            return float(expiry.timestamp())
        return float(expiry)
    except Exception:
        return 0


def _frappe_datetime_utc(expiry_ts: float):
    """Naive UTC datetime for Frappe/MariaDB Datetime fields.

    Frappe/MariaDB `Datetime` columns require naive representation
    (`YYYY-MM-DD HH:MM:SS.ffffff`, no `+00:00` suffix); tz-aware values raise
    `OperationalError 1292`. The underlying instant is still UTC (derived
    from the same Unix timestamp used for fallback `expiry_ts` and expiry
    comparisons); only the persistence representation is naive. Use for every
    DocType Datetime assignment in this module (expiry, executed_at).
    """
    import datetime
    return datetime.datetime.fromtimestamp(expiry_ts, tz=datetime.timezone.utc).replace(tzinfo=None)

# ---------------------------------------------------------------------------
# Public API — durable lifecycle
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Legacy M5 code-edit lifecycle (internal only)
#
# The Desk-facing HTTP methods were removed on 2026-12-04. This module's
# legacy create/approve/execute functions are retained only for offline
# regression tests of the durable/audit helpers; inference no longer imports
# them (the standalone preview uses tools/edit.py). They are not a product
# surface and must not be re-exposed without a new approved change.
# ---------------------------------------------------------------------------
def create_proposal(
    operation: str,
    target: str,
    payload: str = "",
    diff_preview: str = "",
    reason: str = "",
    preconditions: dict[str, Any] | None = None,
    expiry_minutes: int | None = None,
    correlation: str | None = None,
    actor: str | None = None,
    site: str | None = None,
) -> dict[str, Any]:
    """Create a durable proposal (Frappe-owned; explicit isolated fallback only).

    Records immutable hash over (operation, target, payload, diff, reason,
    canonical preconditions, site). The proposal is actor/site-bound and
    starts as `pending`. Production without Frappe fails closed (no local
    JSON); `NEXMATE_DURABLE_FALLBACK=1` is the sole explicit isolated
    dev/test opt-in and must never be set in production.
    """
    _require_durable_store()
    if not operation or not target or not reason:
        raise ProposalError("bad_request", "operation, target, and reason are required")
    if not _valid_identity(target) or not _valid_identity(reason):
        raise ProposalError("bad_request", "target and reason must be valid identities")
    if operation != "code_edit":
        # Business writes exist only through the validated
        # ``create_write_proposal`` lifecycle. This legacy M5 entry point
        # cannot create one; the remaining retirement is Task 7.1.
        raise ProposalError("bad_request", f"Unsupported operation {operation!r}")

    actor = actor or _current_user()
    site = site or _current_site()
    if not _valid_identity(actor) or not _valid_identity(site):
        raise ProposalError("bad_request", "actor and site must be valid")

    corr = correlation or _correlation_id()
    pre = dict(preconditions or {})
    # Idempotency key defaults to content hash + actor/site if not supplied.
    # Two-step to avoid circularity: tmp hash without key → key → final hash
    # covering full preconditions + site. Any pre/site change invalidates.
    _tmp = _payload_hash(operation, target, payload, diff_preview, reason, pre, site)
    if "idempotency_key" not in pre:
        pre["idempotency_key"] = f"{actor}:{site}:{_tmp[:12]}"
    phash = _payload_hash(operation, target, payload, diff_preview, reason, pre, site)

    expiry_ts = _expiry_ts(expiry_minutes)
    # Idempotency: same key + same target + same hash → return existing
    # succeeded/reconciled result (no duplicate execution). Same key with
    # different hash/target → conflicting (reject, no silent overwrite).
    # Fallback check is explicit isolated dev/test only; Frappe branch relies
    # on row-lock + status check (no blind last-writer-wins) — see execute.
    if not _should_use_frappe():
        for _existing in _list_fallback():
            if _existing.get("preconditions", {}).get("idempotency_key") != pre["idempotency_key"]:
                continue
            if _existing.get("target") != target or _existing.get("payload_hash") != phash:
                raise ConflictingProposal(
                    "conflicting",
                    "Same idempotency key with different target/payload; rejected, no silent overwrite",
                )
            if _existing.get("status") in ("succeeded", "reconciled"):
                import datetime as _dt
                _exp_iso = _dt.datetime.fromtimestamp(
                    _existing.get("expiry_ts", expiry_ts), tz=_dt.timezone.utc).isoformat()
                return {
                    "proposal_id": _existing["name"],
                    "operation": _existing["operation"],
                    "target": _existing["target"],
                    "payload_hash": _existing["payload_hash"],
                    "correlation": _existing["correlation"],
                    "expiry": _exp_iso,
                    "status": _existing["status"],
                    "preconditions": _existing.get("preconditions", {}),
                    "idempotent_replay": True,
                }
    # For DocType, expiry is naive UTC datetime (Frappe/MariaDB require no suffix).
    # API responses keep tz-aware ISO (explicit instant); DB gets naive (same instant).
    import datetime
    expiry_dt = datetime.datetime.fromtimestamp(expiry_ts, tz=datetime.timezone.utc)
    expiry_doc = expiry_dt.replace(tzinfo=None)

    proposal_id = f"NMTP-{uuid.uuid4().hex[:10].upper()}"

    if _should_use_frappe():
        try:
            doc = frappe.new_doc(TOOL_PROPOSAL_DOCTYPE)
            doc.update({
                "operation": operation,
                "target": target,
                "payload": payload,
                "diff_preview": diff_preview,
                "reason": reason,
                "actor": actor,
                "site": site,
                "correlation": corr,
                "expiry": expiry_doc,
                "preconditions": json.dumps(pre),
                "payload_hash": phash,
                "status": "pending",
            })
            _control_insert(TOOL_PROPOSAL_DOCTYPE, doc)
            # Frappe autoname will override our proposal_id; use doc.name as real id
            # but also store requested id in correlation? For test determinism, use doc.name.
            proposal_id = doc.name
            # Audit is required: in a Frappe request the insert and this audit
            # share the transaction, so a failure rolls the proposal back.
            try:
                _record_audit_required(
                    correlation=corr, request_id=proposal_id, action="proposal_created",
                    actor=actor, site=site, target=target, outcome="success",
                    details={"operation": operation, "payload_hash": phash})
            except Exception as exc:
                _mark_audit_pending(_frappe_to_dict(doc), doc, proposal_id, "proposal_audit_failed")
                raise ProposalError(
                    "audit_pending", "Proposal audit could not be persisted") from exc
            return {
                "proposal_id": proposal_id,
                "operation": operation,
                "target": target,
                "payload_hash": phash,
                "correlation": corr,
                "expiry": expiry_dt.isoformat(),
                "status": "pending",
                "preconditions": pre,
            }
        except Exception as exc:
            # Frappe insert failure must fail closed, not silently fallback
            # to a second authority. Only explicit isolated fallback may
            # use local JSON (already checked by _require_durable_store).
            if "ProposalError" in type(exc).__name__:
                raise
            if _fallback_explicitly_allowed() and not _should_use_frappe():
                pass
            else:
                raise ProposalError(
                    "frappe_unavailable",
                    f"Frappe proposal persistence failed: {exc}",
                ) from exc

    # Fallback durable file (explicit isolated dev/test only, never production
    # authority — enforced by _require_durable_store at entry).
    data = {
        "name": proposal_id,
        "operation": operation,
        "target": target,
        "payload": payload,
        "diff_preview": diff_preview,
        "reason": reason,
        "actor": actor,
        "site": site,
        "correlation": corr,
        "expiry_ts": expiry_ts,
        "preconditions": pre,
        "payload_hash": phash,
        "status": "pending",
        "approver": "",
        "executed_at": "",
        "created_at": _now_ts(),
    }
    _write_fallback(proposal_id, data)
    try:
        _record_audit_required(
            correlation=corr, request_id=proposal_id, action="proposal_created",
            actor=actor, site=site, target=target, outcome="success",
            details={"operation": operation, "payload_hash": phash})
    except Exception as exc:
        _mark_audit_pending(data, None, proposal_id, "proposal_audit_failed")
        raise ProposalError("audit_pending", "Proposal audit could not be persisted") from exc
    return {
        "proposal_id": proposal_id,
        "operation": operation,
        "target": target,
        "payload_hash": phash,
        "correlation": corr,
        "expiry": expiry_dt.isoformat(),
        "status": "pending",
        "preconditions": pre,
    }

def get_proposal(proposal_id: str, actor: str | None = None, site: str | None = None) -> dict[str, Any]:
    """Fetch a proposal, enforcing actor/site binding.

    M5 policy is owner-only: only the proposal owner on the same site may
    fetch. Frappe session identity is authoritative; browser-supplied actor
    never elevates (enforced in api.py by deriving actor/site from
    _gateway_context, never from form fields).
    """
    _require_durable_store()
    actor = actor or _current_user()
    site = site or _current_site()
    if _should_use_frappe():
        doc = _frappe_get(proposal_id)
        d = _frappe_to_dict(doc)
        # Check expiry
        if _doc_expiry_ts(doc) < _now_ts() and d["status"] == "pending":
            try:
                doc.status = "expired"
                _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
                d["status"] = "expired"
            except Exception:
                d["status"] = "expired"
        # Enforce binding
        if d["actor"] != actor or d["site"] != site:
            raise NotOwnedProposal("not_owned", "Proposal not owned by this actor/site")
        if d["status"] == "expired":
            raise ExpiredProposal("expired_proposal", f"Proposal {proposal_id!r} expired")
        # Integrity: hash covers operation/target/payload/diff/reason/pre/site
        _exp = _payload_hash(
            d["operation"], d["target"], d["payload"], d["diff_preview"],
            d["reason"], d.get("preconditions"), d["site"],
        )
        if _exp != d["payload_hash"]:
            raise ProposalError("payload_changed", "Proposal payload has been tampered")
        return d
    # Fallback (explicit isolated dev/test only)
    d = _read_fallback(proposal_id)
    # Expiry check
    if d.get("expiry_ts", 0) < _now_ts() and d.get("status") == "pending":
        d["status"] = "expired"
        _write_fallback(proposal_id, d)
        raise ExpiredProposal("expired_proposal", f"Proposal {proposal_id!r} expired")
    if d.get("actor") != actor or d.get("site") != site:
        raise NotOwnedProposal("not_owned", "Proposal not owned by this actor/site")
    if d.get("status") == "expired":
        raise ExpiredProposal("expired_proposal", f"Proposal {proposal_id!r} expired")
    # Check hash immutability (covers preconditions + site)
    exp_hash = _payload_hash(
        d["operation"], d["target"], d["payload"], d["diff_preview"],
        d["reason"], d.get("preconditions"), d.get("site"),
    )
    if exp_hash != d["payload_hash"]:
        raise ProposalError("payload_changed", "Proposal payload has been tampered")
    return d

def approve_proposal(proposal_id: str, approver: str | None = None) -> dict[str, Any]:
    """Approve a pending proposal — M5 policy is owner-only, explicitly.

    Only the proposal owner on the same site may approve their own proposal.
    Approver identity comes from authenticated Frappe context
    (api.py derives from _gateway_context, never from browser fields).
    Different-actor approval is denied, even for System Manager, to avoid
    broadening permissions beyond the intended owner-only policy. Approval
    after expiry/revocation is refused. Every approval is audited.
    """
    _require_durable_store()
    approver = approver or _current_user()
    site = _current_site()
    if _should_use_frappe():
        # Use locked fetch to serialize
        try:
            frappe.db.sql("SELECT `name` FROM `tabNexMate Tool Proposal` WHERE `name`=%s FOR UPDATE", (proposal_id,))
        except Exception:
            pass
        doc = _frappe_get(proposal_id)
        if doc.site != site:
            raise NotOwnedProposal("site_mismatch", "Site mismatch on approval")
        # Owner-only: approver must equal proposal owner
        if approver != doc.actor:
            raise NotOwnedProposal("not_authorized", "Only the proposal owner may approve")
        if doc.operation == "business_write":
            raise ProposalError(
                "business_write_retired",
                "Business writes must use the normalized write-proposal flow")
        if doc.status != "pending":
            raise ProposalError("bad_status", f"Proposal not pending (status={doc.status})")
        if _doc_expiry_ts(doc) < _now_ts():
            doc.status = "expired"
            _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
            raise ExpiredProposal("expired_proposal", f"Proposal {proposal_id!r} expired")
        doc.status = "approved"
        doc.approver = approver
        _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
        try:
            _record_audit_required(
                correlation=doc.correlation, request_id=proposal_id, action="approved",
                actor=approver, site=site, target=doc.target, outcome="success",
                details={"payload_hash": doc.payload_hash})
        except Exception as exc:
            _mark_audit_pending(_frappe_to_dict(doc), doc, proposal_id, "decision_audit_failed")
            raise ProposalError(
                "audit_pending", "Approval persisted but audit failed; repair required") from exc
        return _frappe_to_dict(doc)
    # Fallback (explicit isolated dev/test only)
    d = _read_fallback(proposal_id)
    if d["site"] != site:
        raise NotOwnedProposal("site_mismatch", "Site mismatch")
    if approver != d.get("actor"):
        raise NotOwnedProposal("not_authorized", "Only the proposal owner may approve")
    if d.get("operation") == "business_write":
        raise ProposalError(
            "business_write_retired",
            "Business writes must use the normalized write-proposal flow")
    if d["status"] != "pending":
        raise ProposalError("bad_status", f"Not pending: {d['status']}")
    if d.get("expiry_ts", 0) < _now_ts():
        d["status"] = "expired"
        _write_fallback(proposal_id, d)
        raise ExpiredProposal("expired_proposal", f"Proposal {proposal_id!r} expired")
    d["status"] = "approved"
    d["approver"] = approver
    _write_fallback(proposal_id, d)
    try:
        _record_audit_required(
            correlation=d["correlation"], request_id=proposal_id, action="approved",
            actor=approver, site=site, target=d["target"], outcome="success",
            details={"payload_hash": d["payload_hash"]})
    except Exception as exc:
        _mark_audit_pending(d, None, proposal_id, "decision_audit_failed")
        raise ProposalError(
            "audit_pending", "Approval persisted but audit failed; repair required") from exc
    return d

def reject_proposal(proposal_id: str, approver: str | None = None, reason: str = "") -> dict[str, Any]:
    """Reject a pending proposal — owner-only, explicitly (same policy as approve)."""
    _require_durable_store()
    approver = approver or _current_user()
    site = _current_site()
    if _should_use_frappe():
        try:
            frappe.db.sql("SELECT `name` FROM `tabNexMate Tool Proposal` WHERE `name`=%s FOR UPDATE", (proposal_id,))
        except Exception:
            pass
        doc = _frappe_get(proposal_id)
        if doc.site != site:
            raise NotOwnedProposal("site_mismatch", "Site mismatch on reject")
        if approver != doc.actor:
            raise NotOwnedProposal("not_authorized", "Only the proposal owner may reject")
        if doc.operation == "business_write":
            raise ProposalError(
                "business_write_retired",
                "Business writes must use the normalized write-proposal flow")
        if doc.status != "pending":
            raise ProposalError("bad_status", f"Not pending: {doc.status}")
        doc.status = "rejected"
        doc.approver = approver
        _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
        try:
            _record_audit_required(
                correlation=doc.correlation, request_id=proposal_id, action="rejected",
                actor=approver, site=site, target=doc.target, outcome="denied",
                details={"reason": reason})
        except Exception as exc:
            _mark_audit_pending(_frappe_to_dict(doc), doc, proposal_id, "decision_audit_failed")
            raise ProposalError(
                "audit_pending", "Rejection persisted but audit failed; repair required") from exc
        return _frappe_to_dict(doc)
    d = _read_fallback(proposal_id)
    if d["site"] != site:
        raise NotOwnedProposal("site_mismatch", "Site mismatch")
    if approver != d.get("actor"):
        raise NotOwnedProposal("not_authorized", "Only the proposal owner may reject")
    if d.get("operation") == "business_write":
        raise ProposalError(
            "business_write_retired",
            "Business writes must use the normalized write-proposal flow")
    if d["status"] != "pending":
        raise ProposalError("bad_status", f"Not pending: {d['status']}")
    d["status"] = "rejected"
    d["approver"] = approver
    _write_fallback(proposal_id, d)
    try:
        _record_audit_required(
            correlation=d["correlation"], request_id=proposal_id, action="rejected",
            actor=approver, site=site, target=d["target"], outcome="denied",
            details={"reason": reason})
    except Exception as exc:
        _mark_audit_pending(d, None, proposal_id, "decision_audit_failed")
        raise ProposalError(
            "audit_pending", "Rejection persisted but audit failed; repair required") from exc
    return d

def _acquire_lock(site: str, target: str, correlation: str) -> None:
    key = advisory_lock_key(site, target)
    if key in _FALLBACK_LOCKS and _FALLBACK_LOCKS[key] != correlation:
        raise ConflictingProposal("conflicting", f"Target {target!r} is locked by another proposal")
    _FALLBACK_LOCKS[key] = correlation
    _FALLBACK_LOCK_OWNER[key] = correlation

def _release_lock(site: str, target: str, correlation: str) -> None:
    key = advisory_lock_key(site, target)
    if _FALLBACK_LOCKS.get(key) == correlation:
        _FALLBACK_LOCKS.pop(key, None)
        _FALLBACK_LOCK_OWNER.pop(key, None)

def execute_proposal(proposal_id: str, actor: str | None = None, site: str | None = None, executor_fn=None) -> dict[str, Any]:
    """Execute an approved proposal after rechecks, locking, and audit.

    `executor_fn` is a callable that takes the proposal dict and returns
    (outcome, details) where outcome is succeeded|failed|uncertain|denied.
    If not supplied, a no-op succeed is used (for tests). Production without
    Frappe fails closed; explicit isolated fallback only.
    """
    _require_durable_store()
    actor = actor or _current_user()
    site = site or _current_site()
    # Fetch and validate
    if _should_use_frappe():
        try:
            frappe.db.sql("SELECT `name` FROM `tabNexMate Tool Proposal` WHERE `name`=%s FOR UPDATE", (proposal_id,))
        except Exception:
            pass
        doc = _frappe_get(proposal_id)
        d = _frappe_to_dict(doc)
        # Ownership
        if d["actor"] != actor or d["site"] != site:
            raise NotOwnedProposal("not_owned", "Proposal not owned by this actor/site")
        if d["operation"] == "business_write":
            raise ProposalError(
                "business_write_retired",
                "Business writes must use the normalized write-proposal flow")
        # Status must be approved
        if d["status"] != "approved":
            raise ProposalError("bad_status", f"Proposal not approved (status={d['status']})")
        # Expiry
        if _doc_expiry_ts(doc) < _now_ts():
            doc.status = "expired"
            _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
            _audit_or_pending(
                d, doc, proposal_id,
                correlation=d["correlation"], request_id=proposal_id, action="expired",
                actor=actor, site=site, target=d["target"], outcome="denied", details={})
            raise ExpiredProposal("expired_proposal", f"Proposal {proposal_id!r} expired")
        # Permission recheck (simplified: actor must still have System Manager role)
        try:
            if actor and not frappe.has_permission(doc.doctype, doc.name, user=actor):
                doc.status = "denied"
                _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
                _audit_or_pending(
                    d, doc, proposal_id,
                    correlation=d["correlation"], request_id=proposal_id, action="recheck_denied",
                    actor=actor, site=site, target=d["target"], outcome="denied", details={})
                raise ProposalError("permission_denied", "Permission denied on recheck")
        except ProposalError:
            raise
        except Exception as exc:
            # Fail closed if the permission recheck itself is unavailable. The
            # legacy M5 HTTP surface is retired; this guard prevents a future
            # re-exposure from treating an errored check as permission.
            raise ProposalError(
                "permission_denied",
                "Permission recheck unavailable; execution denied",
            ) from exc
        # Advisory lock via DB? Use select for update already held; check preconditions
        pre = d.get("preconditions") or {}
        # Check target precondition (e.g., expected_version)
        # For code edits, we check that payload hash still matches and target not changed
        # For business writes, we check document state if supplied
        # Hash covers operation/target/payload/diff/reason/pre/site (Task 6)
        exp_hash = _payload_hash(
            d["operation"], d["target"], d["payload"], d["diff_preview"],
            d["reason"], d.get("preconditions"), d["site"],
        )
        if exp_hash != d["payload_hash"]:
            doc.status = "failed"
            _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
            raise ProposalError("payload_changed", "Approved payload has been altered")
        doc.status = "executing"
        _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
        try:
            _record_audit_required(
                correlation=d["correlation"], request_id=proposal_id, action="execution_attempt",
                actor=actor, site=site, target=d["target"], outcome="pending", details={})
        except Exception as exc:
            # No write was attempted; fail closed back to approved.
            doc.status = "approved"
            _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
            raise ProposalError(
                "audit_unavailable", "Execution attempt could not be audited") from exc
        # Call executor
        outcome = "succeeded"
        details = {}
        if executor_fn:
            try:
                outcome, details = executor_fn(d)
            except Exception as exc:
                outcome = "failed"
                details = {"error": str(exc)}
                # Detect uncertain (timeout)
                if "timeout" in str(exc).lower() or "uncertain" in str(exc).lower():
                    outcome = "uncertain"
        # Handle uncertain: transition to uncertain, then reconcile
        import datetime
        if outcome == "uncertain":
            doc.status = "uncertain"
            _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
            d["status"] = "uncertain"
            _audit_or_pending(
                d, doc, proposal_id,
                correlation=d["correlation"], request_id=proposal_id, action="uncertain",
                actor=actor, site=site, target=d["target"], outcome="uncertain", details=details)
            # Reconcile by reading target state (for code: file hash, for business: doc exists)
            # For now, mark as reconciled after read-back; caller can call reconcile_proposal
            return _frappe_to_dict(doc)
        elif outcome == "succeeded":
            doc.status = "succeeded"
            # Naive UTC for Frappe Datetime (same 1292 rule as expiry).
            doc.executed_at = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
            _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
            d["status"] = "succeeded"
            _audit_or_pending(
                d, doc, proposal_id,
                correlation=d["correlation"], request_id=proposal_id, action="succeeded",
                actor=actor, site=site, target=d["target"], outcome="success", details=details)
        elif outcome == "denied":
            doc.status = "denied"
            _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
            d["status"] = "denied"
            _audit_or_pending(
                d, doc, proposal_id,
                correlation=d["correlation"], request_id=proposal_id, action="denied",
                actor=actor, site=site, target=d["target"], outcome="denied", details=details)
        else:
            doc.status = "failed"
            _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
            d["status"] = "failed"
            _audit_or_pending(
                d, doc, proposal_id,
                correlation=d["correlation"], request_id=proposal_id, action="failed",
                actor=actor, site=site, target=d["target"], outcome="failed", details=details)
        return _frappe_to_dict(doc)
    # Fallback file path
    d = _read_fallback(proposal_id)
    if d["actor"] != actor or d["site"] != site:
        raise NotOwnedProposal("not_owned", "Proposal not owned by this actor/site")
    if d.get("operation") == "business_write":
        raise ProposalError(
            "business_write_retired",
            "Business writes must use the normalized write-proposal flow")
    if d["status"] != "approved":
        raise ProposalError("bad_status", f"Not approved: {d['status']}")
    if d.get("expiry_ts", 0) < _now_ts():
        d["status"] = "expired"
        _write_fallback(proposal_id, d)
        _audit_or_pending(
            d, None, proposal_id,
            correlation=d["correlation"], request_id=proposal_id, action="expired",
            actor=actor, site=site, target=d["target"], outcome="denied", details={})
        raise ExpiredProposal("expired_proposal", f"Proposal {proposal_id!r} expired")
    # Lock
    try:
        _acquire_lock(site, d["target"], d["correlation"])
    except ConflictingProposal as exc:
        # Audit the conflict
        _audit_or_pending(
            d, None, proposal_id,
            correlation=d["correlation"], request_id=proposal_id, action="conflicting",
            actor=actor, site=site, target=d["target"], outcome="conflicting", details={})
        raise
    # Payload hash recheck (covers preconditions + site, Task 6)
    exp_hash = _payload_hash(
        d["operation"], d["target"], d["payload"], d["diff_preview"],
        d["reason"], d.get("preconditions"), d.get("site"),
    )
    if exp_hash != d["payload_hash"]:
        _release_lock(site, d["target"], d["correlation"])
        d["status"] = "failed"
        _write_fallback(proposal_id, d)
        raise ProposalError("payload_changed", "Approved payload altered")
    d["status"] = "executing"
    _write_fallback(proposal_id, d)
    try:
        _record_audit_required(
            correlation=d["correlation"], request_id=proposal_id, action="execution_attempt",
            actor=actor, site=site, target=d["target"], outcome="pending", details={})
    except Exception as exc:
        d["status"] = "approved"
        _write_fallback(proposal_id, d)
        _release_lock(site, d["target"], d["correlation"])
        raise ProposalError(
            "audit_unavailable", "Execution attempt could not be audited") from exc
    outcome = "succeeded"
    details = {}
    if executor_fn:
        try:
            outcome, details = executor_fn(d)
        except Exception as exc:
            outcome = "failed"
            details = {"error": str(exc)}
            if "timeout" in str(exc).lower() or "uncertain" in str(exc).lower():
                outcome = "uncertain"
    if outcome == "uncertain":
        d["status"] = "uncertain"
        d["pending_outcome"] = "uncertain"
        _write_fallback(proposal_id, d)
        _audit_or_pending(
            d, None, proposal_id,
            correlation=d["correlation"], request_id=proposal_id, action="uncertain",
            actor=actor, site=site, target=d["target"], outcome="uncertain", details=details)
        _release_lock(site, d["target"], d["correlation"])
        return d
    elif outcome == "succeeded":
        d["status"] = "succeeded"
        d["executed_at"] = time.time()
        d["pending_outcome"] = "succeeded"
        _write_fallback(proposal_id, d)
        _audit_or_pending(
            d, None, proposal_id,
            correlation=d["correlation"], request_id=proposal_id, action="succeeded",
            actor=actor, site=site, target=d["target"], outcome="success", details=details)
    elif outcome == "denied":
        d["status"] = "denied"
        d["pending_outcome"] = "denied"
        _write_fallback(proposal_id, d)
        _audit_or_pending(
            d, None, proposal_id,
            correlation=d["correlation"], request_id=proposal_id, action="denied",
            actor=actor, site=site, target=d["target"], outcome="denied", details=details)
    else:
        d["status"] = "failed"
        d["pending_outcome"] = "failed"
        _write_fallback(proposal_id, d)
        _audit_or_pending(
            d, None, proposal_id,
            correlation=d["correlation"], request_id=proposal_id, action="failed",
            actor=actor, site=site, target=d["target"], outcome="failed", details=details)
    _release_lock(site, d["target"], d["correlation"])
    return d

def reconcile_proposal(
    proposal_id: str,
    outcome: str = "succeeded",
    details: dict | None = None,
    read_back_fn=None,
) -> dict[str, Any]:
    """Reconcile an uncertain proposal after actual target read-back.

    Required lifecycle: execution attempt → uncertain → actual target
    read-back → reconciliation. `outcome` is treated as input/evidence, not
    authoritative truth. `read_back_fn` must be a callable taking the
    proposal dict and returning (confirmed: bool, evidence: dict). If
    `outcome==succeeded` but read-back does not confirm, the proposal
    remains `uncertain` (irreconcilable explicitly represented) or goes
    `failed`, never silently `succeeded`. Same idempotency identity is
    preserved (correlation unchanged). Result is audited. No blind replay:
    execute still refuses `uncertain` (must reconcile first).
    """
    _require_durable_store()
    details = details or {}
    # Read-back is mandatory for succeeded; failed may reconcile without
    # read-back (explicit failure), but still audited.
    if outcome == "succeeded":
        if read_back_fn is None:
            raise ProposalError(
                "reconciliation_requires_readback",
                "Reconciliation to succeeded requires actual target read-back "
                "evidence; caller-supplied outcome alone is insufficient",
            )
        try:
            confirmed, evidence = read_back_fn({} if _should_use_frappe() else _read_fallback(proposal_id))
        except Exception as exc:
            raise ProposalError(
                "readback_unavailable",
                f"Target read-back unavailable; remains uncertain: {exc}",
            ) from exc
        if not confirmed:
            raise ProposalError(
                "readback_not_confirmed",
                "Target read-back did not confirm success; remains uncertain "
                f"(evidence: {evidence})",
            )
        details = {**details, "readback_evidence": evidence}
    if _should_use_frappe():
        doc = _frappe_get(proposal_id)
        if doc.status != "uncertain":
            raise ProposalError("bad_status", f"Not uncertain: {doc.status}")
        doc.status = "reconciled" if outcome == "succeeded" else "failed"
        _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
        d = _frappe_to_dict(doc)
        d["pending_outcome"] = outcome
        _audit_or_pending(
            d, doc, proposal_id,
            correlation=doc.correlation, request_id=proposal_id, action="reconciled",
            actor=doc.actor, site=doc.site, target=doc.target, outcome=outcome, details=details)
        return _frappe_to_dict(doc)
    d = _read_fallback(proposal_id)
    if d["status"] != "uncertain":
        raise ProposalError("bad_status", f"Not uncertain: {d['status']}")
    d["status"] = "reconciled" if outcome == "succeeded" else "failed"
    d["pending_outcome"] = outcome
    _write_fallback(proposal_id, d)
    _audit_or_pending(
        d, None, proposal_id,
        correlation=d["correlation"], request_id=proposal_id, action="reconciled",
        actor=d["actor"], site=d["site"], target=d["target"], outcome=outcome, details=details)
    return d


def _is_system_manager(actor: str) -> bool:
    if HAS_FRAPPE and frappe is not None:
        try:
            return "System Manager" in set(frappe.get_roles(actor) or [])
        except Exception:
            return False
    return os.environ.get("NEXMATE_TEST_IS_MANAGER") == "1"


def repair_audit_pending(proposal_id: str, actor: str | None = None, site: str | None = None) -> dict[str, Any]:
    """Repair an ``audit_pending`` proposal: System Manager only, idempotent.

    Only status and the repair metadata may change. The payload, target,
    approval snapshot, decision and result are never rewritten; the controller
    enforces the same rule for ORM paths. A successful repair writes one
    ``audit_repaired`` event. If that write still fails the proposal remains
    ``audit_pending`` and the failure is surfaced.
    """
    _require_durable_store()
    actor = actor or _current_user()
    site = site or _current_site()
    if not _is_system_manager(actor):
        raise ProposalError("not_authorized", "Audit repair requires System Manager")
    record, doc = _load_write_record(proposal_id)
    if record.get("site") != site:
        raise NotOwnedProposal("site_mismatch", "Site mismatch on audit repair")
    if record.get("status") != "audit_pending":
        if record.get("repair_status") == "repaired":
            # Idempotent: the repair already happened; return it unchanged.
            return record
        raise ProposalError("bad_status", "Proposal is not audit_pending")
    pending = record.get("pending_outcome") or ""
    if not pending:
        success_like = bool(record.get("result_docname") or record.get("result_modified")
                            or record.get("executed_at"))
        pending = "succeeded" if success_like else "failed"
    record["repair_status"] = "repaired"
    record["repair_reason"] = f"repaired pending outcome: {pending}"[:200]
    record["repaired_by"] = actor
    record["repaired_at"] = _now_iso()
    record["status"] = "reconciled" if pending in ("succeeded", "approved") else "failed"
    try:
        _record_audit_required(
            correlation=record["correlation"], request_id=proposal_id,
            action="audit_repaired", actor=actor, site=site,
            target=record.get("target", ""), outcome="success",
            details={
                "operation": record.get("operation") or "",
                "repaired_from": "audit_pending",
                "pending_outcome": pending,
                "repair_status": "repaired",
            },
            conversation_id=record.get("conversation_id") or "",
            schema_version=int(record.get("proposal_schema_version") or 0),
            approval_snapshot_hash=record.get("approval_snapshot_hash") or "",
        )
    except Exception as exc:
        # Keep the row in audit_pending: a repair whose own audit failed is not
        # a repaired record.
        record["status"] = "audit_pending"
        record["repair_status"] = "pending"
        record["repair_reason"] = "audit_repaired could not be persisted"
        _persist_transition(record, doc, proposal_id)
        raise ProposalError("audit_pending", "Repair audit could not be persisted") from exc
    _persist_transition(record, doc, proposal_id)
    # A repaired terminal record no longer needs the execution lock.
    _release_target_lock(record)
    return record

# ---------------------------------------------------------------------------
# Phase 1 normalized draft-write lifecycle
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    import datetime
    return datetime.datetime.now(tz=datetime.timezone.utc).isoformat()


def _naive_utc_datetime(value):
    """Naive UTC for Frappe/MariaDB Datetime columns (same rule as expiry)."""
    import datetime
    if isinstance(value, datetime.datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        try:
            dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except Exception:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def _iso_from_value(value) -> str:
    import datetime
    if value in (None, ""):
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=datetime.timezone.utc)
        return value.isoformat()
    return str(value)


def _loads_json(text, default):
    if isinstance(text, (dict, list)):
        return text
    if not isinstance(text, str) or not text.strip():
        return default
    try:
        value = json.loads(text)
    except Exception:
        return default
    return value


def canonical_write_payload(*, action, doctype, docname, fields, reason,
                            expected_modified, expected_docstatus,
                            conversation_id, policy_version) -> dict[str, Any]:
    """The exact canonical payload bound by ``payload_hash``.

    Key order is fixed by construction and the hash uses sorted keys, so no
    serialization detail can silently change the approved call.
    """
    return {
        "schema_version": WRITE_SCHEMA_VERSION,
        "policy_version": policy_version,
        "operation": WRITE_OPERATION,
        "action": action,
        "doctype": doctype,
        "docname": docname or None,
        "fields": dict(fields),
        "reason": reason,
        "expected_modified": expected_modified or None,
        "expected_docstatus": int(expected_docstatus or 0),
        "conversation_id": conversation_id or None,
    }


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def write_payload_hash(canonical: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(canonical).encode("utf-8")).hexdigest()


def approval_snapshot_hash(*, payload_hash, policy_version, policy_snapshot_hash,
                           permission_summary, validation_summary) -> str:
    snapshot = {
        "payload_hash": payload_hash,
        "policy_version": policy_version,
        "policy_snapshot_hash": policy_snapshot_hash,
        "permission_summary": permission_summary,
        "validation_summary": validation_summary,
    }
    return hashlib.sha256(_canonical_json(snapshot).encode("utf-8")).hexdigest()


def make_idempotency_scope(site: str, actor: str, idempotency_key: str) -> str:
    return hashlib.sha256(_canonical_json([site, actor, idempotency_key]).encode("utf-8")).hexdigest()


def make_target_lock_key(site: str, doctype: str, docname: str | None) -> str:
    return hashlib.sha256(
        _canonical_json([site, doctype, docname or "<new>"]).encode("utf-8")).hexdigest()


def _bounded_reason(reason) -> str:
    import unicodedata
    if reason in (None, ""):
        return ""
    if not isinstance(reason, str):
        raise ProposalError("bad_request", "reason must be text")
    text = reason.strip()
    if len(text) > MAX_DECISION_REASON_CHARS:
        raise ProposalError("bad_request", "reason is over-long")
    if any(unicodedata.category(char).startswith("C") for char in text):
        raise ProposalError("bad_request", "reason contains control characters")
    return text


def _valid_write_identity(value) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 255
            and value == value.strip() and value != "Guest")


def _record_from_doc(doc) -> dict[str, Any]:
    return _frappe_to_dict(doc)


def _load_write_record(proposal_id: str) -> tuple[dict[str, Any], object | None]:
    if _should_use_frappe():
        doc = _frappe_get(proposal_id)
        return _record_from_doc(doc), doc
    return _read_fallback(proposal_id), None


def _apply_record_to_doc(doc, record: dict[str, Any]) -> None:
    for fieldname in TRANSITION_FIELDS:
        if fieldname not in record:
            continue
        value = record[fieldname]
        if fieldname in _DATETIME_RECORD_FIELDS:
            value = _naive_utc_datetime(value)
        elif fieldname in _INT_RECORD_FIELDS:
            value = int(value or 0)
        setattr(doc, fieldname, value)


def _persist_transition(record: dict[str, Any], doc, proposal_id: str) -> None:
    if doc is not None:
        _apply_record_to_doc(doc, record)
        _control_save(TOOL_PROPOSAL_DOCTYPE, doc)
    else:
        _write_fallback(proposal_id, record)


def _require_owned(record: dict[str, Any], actor: str, site: str) -> None:
    if record.get("actor") != actor or record.get("site") != site:
        raise NotOwnedProposal("not_owned", "Proposal not owned by this actor/site")


def _require_write_schema(record: dict[str, Any]) -> None:
    if (record.get("operation") != WRITE_OPERATION
            or record.get("proposal_schema_version") != WRITE_SCHEMA_VERSION):
        raise ProposalError(
            "unsupported_proposal",
            "Proposal is not a normalized draft-write proposal",
        )


def _write_record_is_expired(record: dict[str, Any]) -> bool:
    expiry_ts = record.get("expiry_ts")
    if isinstance(expiry_ts, (int, float)) and expiry_ts:
        return float(expiry_ts) < _now_ts()
    expiry = record.get("expiry")
    parsed = _naive_utc_datetime(expiry)
    if parsed is None:
        return True
    import datetime
    now = datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)
    return parsed < now


def _expire_write_record(record: dict[str, Any], doc, proposal_id: str,
                         actor: str, site: str) -> None:
    record["status"] = "expired"
    _persist_transition(record, doc, proposal_id)
    try:
        _record_audit_required(
            correlation=record["correlation"], request_id=proposal_id,
            action="expired", actor=actor, site=site,
            target=record.get("target", ""), outcome="denied",
            details={"operation": WRITE_OPERATION},
            conversation_id=record.get("conversation_id") or "",
            schema_version=WRITE_SCHEMA_VERSION,
            approval_snapshot_hash=record.get("approval_snapshot_hash") or "",
        )
    except Exception as exc:
        if _should_use_frappe():
            raise ProposalError(
                "audit_unavailable",
                "Expiry not committed: audit failed; request rolled back",
            ) from exc
        _mark_audit_pending(record, doc, proposal_id, "expiry_audit_failed")
        raise ProposalError("audit_pending", "Expiry could not be audited") from exc
    raise ExpiredProposal("expired_proposal", f"Proposal {proposal_id!r} expired")


def _verify_write_record(record: dict[str, Any]) -> dict[str, Any]:
    """Recompute the full-payload and approval-snapshot hashes.

    Any change to target, action, fields, reason, expected version,
    conversation, policy version or precheck summary invalidates the approval.
    """
    fields = _loads_json(record.get("field_payload"), None)
    if not isinstance(fields, dict) or not fields:
        raise ProposalError("payload_changed", "Stored field payload is invalid")
    canonical = canonical_write_payload(
        action=record.get("action"),
        doctype=record.get("doctype"),
        docname=record.get("docname"),
        fields=fields,
        reason=record.get("reason") or "",
        expected_modified=record.get("expected_modified") or "",
        expected_docstatus=record.get("expected_docstatus") or 0,
        conversation_id=record.get("conversation_id") or "",
        policy_version=record.get("policy_version") or "",
    )
    payload_hash = write_payload_hash(canonical)
    if payload_hash != record.get("payload_hash"):
        raise ProposalError("payload_changed", "Proposal payload has been tampered")
    snapshot = approval_snapshot_hash(
        payload_hash=payload_hash,
        policy_version=record.get("policy_version") or "",
        policy_snapshot_hash=record.get("policy_snapshot_hash") or "",
        permission_summary=_loads_json(record.get("permission_summary"), {}),
        validation_summary=_loads_json(record.get("validation_summary"), {}),
    )
    if snapshot != record.get("approval_snapshot_hash"):
        raise ProposalError("payload_changed", "Approval snapshot has been tampered")
    return fields


def _find_by_idempotency_scope(scope: str) -> dict[str, Any] | None:
    if _should_use_frappe():
        try:
            rows = frappe.get_all(
                TOOL_PROPOSAL_DOCTYPE, filters={"idempotency_scope": scope},
                fields=["name"], ignore_permissions=True)
        except Exception:
            rows = []
        if not rows:
            return None
        first = rows[0]
        name = first.get("name") if hasattr(first, "get") else getattr(first, "name", "")
        if not name:
            return None
        return _record_from_doc(_frappe_get(name))
    for existing in _list_fallback():
        if existing.get("idempotency_scope") == scope:
            return existing
    return None


def write_intent_fingerprint(*, action, doctype, docname, fields, reason,
                             conversation_id, policy_version) -> str:
    """Stable server-derived identity for retry/idempotency purposes.

    Deliberately excludes ``expected_modified``: a retry after a successful
    write must still recognise the same intent even though the target version
    has moved on. The approval hash remains version-bound.
    """
    return hashlib.sha256(_canonical_json({
        "action": action,
        "doctype": doctype,
        "docname": docname or "",
        "fields": dict(fields),
        "reason": reason,
        "conversation_id": conversation_id or "",
        "policy_version": policy_version,
    }).encode("utf-8")).hexdigest()


def _same_write_intent(record: dict[str, Any], *, action, doctype, docname,
                       fields, reason, conversation_id, policy_version) -> bool:
    if (record.get("operation") != WRITE_OPERATION
            or record.get("action") != action
            or record.get("doctype") != doctype
            or (record.get("docname") or "") != (docname or "")
            or (record.get("reason") or "") != reason
            or (record.get("conversation_id") or "") != (conversation_id or "")
            or (record.get("policy_version") or "") != policy_version):
        return False
    return _loads_json(record.get("field_payload"), {}) == fields


def _new_record_values(record: dict[str, Any]) -> dict[str, Any]:
    values = {}
    for fieldname, value in record.items():
        if fieldname in ("expiry_ts", "created_at", "idempotent_replay",
                         "pending_outcome", "preconditions", "doctype"):
            continue
        if fieldname == "name":
            continue
        if fieldname == "expected_modified":
            # Datetime column: persist naive UTC, never a tz-aware ISO string.
            value = _naive_utc_datetime(value)
        elif fieldname in _DATETIME_RECORD_FIELDS:
            value = _naive_utc_datetime(value)
        elif fieldname in _INT_RECORD_FIELDS:
            value = int(value or 0)
        values[fieldname] = value
    values["target_doctype"] = record.get("doctype") or ""
    values["preconditions"] = _canonical_json(record.get("preconditions") or {})
    return values


def create_write_proposal(*, action, doctype, docname=None, fields, reason,
                          conversation_id=None, idempotency_key=None,
                          expiry_minutes=None, actor=None, site=None) -> dict[str, Any]:
    """Create one normalized draft-write proposal. Never executes anything.

    This is an internal control-plane entry point, not a whitelisted method:
    the browser cannot create a business-write proposal directly. Policy is
    evaluated here and the read-only precheck records what was verified; the
    execution path repeats every check.
    """
    from . import erpnext_write, write_policy

    _require_durable_store()
    actor = actor or _current_user()
    site = site or _current_site()
    if not _valid_write_identity(actor) or not _valid_write_identity(site):
        raise ProposalError("bad_request", "actor and site are required")
    if action not in write_policy.SUPPORTED_ACTIONS:
        raise ProposalError("bad_request", "unsupported action")
    if not isinstance(doctype, str) or not doctype.strip():
        raise ProposalError("bad_request", "doctype is required")
    doctype = doctype.strip()
    docname = (docname or "").strip() if isinstance(docname, str) else docname
    if action == "create" and docname:
        raise ProposalError("bad_request", "create takes no docname")
    if action == "update" and (not isinstance(docname, str) or not docname):
        raise ProposalError("bad_request", "update requires a docname")
    reason = _bounded_reason(reason)
    if not reason:
        raise ProposalError("bad_request", "reason is required")
    fields = erpnext_write.validate_field_values(fields)
    conversation_id = conversation_id or ""
    if conversation_id and (not isinstance(conversation_id, str) or len(conversation_id) > 140):
        raise ProposalError("bad_request", "invalid conversation identifier")

    intent = write_intent_fingerprint(
        action=action, doctype=doctype, docname=docname, fields=fields,
        reason=reason, conversation_id=conversation_id,
        policy_version=write_policy.POLICY_VERSION)
    if not idempotency_key:
        idempotency_key = intent[:32]
    if (not isinstance(idempotency_key, str) or not idempotency_key
            or len(idempotency_key) > MAX_IDEMPOTENCY_KEY_CHARS
            or idempotency_key != idempotency_key.strip()):
        raise ProposalError("bad_request", "invalid idempotency key")
    scope = make_idempotency_scope(site, actor, idempotency_key)

    # Retry is recognised from the intent, before the read-only precheck: a
    # successful update moves `modified`, and that must not turn the caller's
    # own retry into a conflict.
    existing = _find_by_idempotency_scope(scope)
    if existing is not None:
        if _same_write_intent(
                existing, action=action, doctype=doctype, docname=docname,
                fields=fields, reason=reason, conversation_id=conversation_id,
                policy_version=write_policy.POLICY_VERSION):
            # A rejected/superseded/expired (or otherwise terminal) proposal is
            # not a valid replay: a fresh request must be made, so an old
            # decision can never be resurrected into a new turn.
            if existing.get("status") not in ("pending", "approved", "executing",
                                              "succeeded", "reconciled"):
                raise ConflictingProposal(
                    "conflicting",
                    "A previous proposal for this request is already terminal",
                )
            # Recheck schema/permission against the live target before
            # returning a replay. Policy is deliberately not re-applied here:
            # an already-created owner/site-bound proposal must remain
            # replayable after writes are disabled.
            policy_now = write_policy.load_policy()
            if policy_now is None:
                # Cannot establish current schema/allowlist state: fail
                # closed rather than returning a stale preview.
                raise ConflictingProposal(
                    "conflicting",
                    "Replay cannot be revalidated against the current policy",
                )
            try:
                erpnext_write.precheck(
                    action=action, doctype=doctype, docname=docname,
                    fields=fields,
                    allowed_fields=write_policy.allowed_fields(
                        policy_now, doctype, action))
            except Exception as exc:
                raise ConflictingProposal(
                    "conflicting",
                    "Replay no longer passes the current permission or "
                    "schema checks",
                ) from exc
            existing["idempotent_replay"] = True
            return existing
        raise ConflictingProposal(
            "conflicting",
            "Same idempotency key with a different payload or target; rejected",
        )

    # Only a new proposal is policy-evaluated. A replay of an already-created
    # owner/site-bound proposal returns its recorded result even if writes were
    # disabled after that success.
    policy = write_policy.load_policy()
    decision = write_policy.decide_write(
        policy, action=action, doctype=doctype, docname=docname, fields=fields,
        actor=actor, site=site)
    if decision.decision != write_policy.DECISION_ASK:
        raise ProposalError("write_denied", decision.code)

    allowed = write_policy.allowed_fields(policy, doctype, action)
    precheck = erpnext_write.precheck(
        action=action, doctype=doctype, docname=docname, fields=fields,
        allowed_fields=allowed)

    canonical = canonical_write_payload(
        action=action, doctype=doctype, docname=docname, fields=fields,
        reason=reason, expected_modified=precheck.expected_modified,
        expected_docstatus=precheck.expected_docstatus,
        conversation_id=conversation_id, policy_version=write_policy.POLICY_VERSION)
    payload_hash = write_payload_hash(canonical)
    permission_summary = dict(precheck.permission_summary)
    validation_summary = dict(precheck.validation_summary)
    snapshot_hash = approval_snapshot_hash(
        payload_hash=payload_hash,
        policy_version=write_policy.POLICY_VERSION,
        policy_snapshot_hash=policy.snapshot_hash,
        permission_summary=permission_summary,
        validation_summary=validation_summary,
    )

    minutes = expiry_minutes if expiry_minutes is not None else policy.ttl_minutes
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 60:
        raise ProposalError("bad_request", "invalid expiry")
    expiry_ts = _now_ts() + minutes * 60
    import datetime
    expiry_iso = datetime.datetime.fromtimestamp(
        expiry_ts, tz=datetime.timezone.utc).isoformat()
    correlation = _correlation_id()
    target = f"{doctype}:{docname}" if docname else doctype

    record: dict[str, Any] = {
        "name": f"NMTP-{uuid.uuid4().hex[:10].upper()}",
        "operation": WRITE_OPERATION,
        "proposal_schema_version": WRITE_SCHEMA_VERSION,
        "policy_version": write_policy.POLICY_VERSION,
        "policy_snapshot_hash": policy.snapshot_hash,
        "conversation_id": conversation_id,
        "doctype": doctype,
        "docname": docname or "",
        "action": action,
        "field_payload": _canonical_json(fields),
        "field_diff": _canonical_json(list(precheck.diff)),
        "validation_summary": _canonical_json(validation_summary),
        "permission_summary": _canonical_json(permission_summary),
        "expected_modified": precheck.expected_modified,
        "expected_docstatus": int(precheck.expected_docstatus or 0),
        "decision": "",
        "decision_reason": "",
        "decided_at": "",
        "idempotency_key": idempotency_key,
        "idempotency_scope": scope,
        "target_lock_key": make_target_lock_key(site, doctype, docname),
        "approval_snapshot_hash": snapshot_hash,
        "result_docname": "",
        "result_docstatus": 0,
        "result_modified": "",
        "repair_status": "",
        "repair_reason": "",
        "repaired_by": "",
        "repaired_at": "",
        # Legacy-compatible columns: readable, but never the authority for this
        # normalized proposal.
        "target": target,
        "payload": _canonical_json(canonical),
        "diff_preview": _canonical_json(list(precheck.diff)),
        "reason": reason,
        "actor": actor,
        "site": site,
        "correlation": correlation,
        "expiry": expiry_iso,
        "expiry_ts": expiry_ts,
        "preconditions": {
            "proposal_schema_version": WRITE_SCHEMA_VERSION,
            "action": action,
            "doctype": doctype,
            "docname": docname or "",
        },
        "payload_hash": payload_hash,
        "status": "pending",
        "approver": "",
        "executed_at": "",
        "created_at": _now_ts(),
        "pending_outcome": "",
    }

    proposal_id = record["name"]
    if _should_use_frappe():
        try:
            doc = frappe.new_doc(TOOL_PROPOSAL_DOCTYPE)
            doc.update(_new_record_values(record))
            _control_insert(TOOL_PROPOSAL_DOCTYPE, doc)
            proposal_id = doc.name
        except Exception as exc:
            # A unique idempotency-scope race resolves to the winner or fails
            # as conflicting; anything else fails closed.
            winner = _find_by_idempotency_scope(scope)
            if winner is not None:
                if _same_write_intent(
                        winner, action=action, doctype=doctype, docname=docname,
                        fields=fields, reason=reason,
                        conversation_id=conversation_id,
                        policy_version=write_policy.POLICY_VERSION):
                    winner["idempotent_replay"] = True
                    return winner
                raise ConflictingProposal(
                    "conflicting",
                    "Same idempotency key with a different payload or target; rejected",
                ) from exc
            raise ProposalError(
                "frappe_unavailable",
                f"Frappe proposal persistence failed: {type(exc).__name__}",
            ) from exc
        record["name"] = proposal_id
        record["expiry_ts"] = _doc_expiry_ts(doc)
    else:
        _write_fallback(proposal_id, record)

    try:
        _record_audit_required(
            correlation=correlation, request_id=proposal_id,
            action="proposal_created", actor=actor, site=site,
            target=target, outcome="success",
            details={
                "operation": WRITE_OPERATION,
                "action": action,
                "doctype": doctype,
                "docname": docname or "",
                "field_count": len(fields),
                "policy_version": write_policy.POLICY_VERSION,
                "payload_hash": payload_hash,
            },
            conversation_id=conversation_id,
            schema_version=WRITE_SCHEMA_VERSION,
            approval_snapshot_hash=snapshot_hash,
        )
    except Exception as exc:
        if _should_use_frappe():
            raise ProposalError(
                "audit_unavailable",
                "Proposal creation not committed: audit failed; request rolled back",
            ) from exc
        _mark_audit_pending(record, None, proposal_id, "proposal_audit_failed")
        raise ProposalError("audit_pending", "Proposal audit could not be persisted") from exc
    return record


def get_write_proposal(proposal_id: str, actor: str | None = None,
                       site: str | None = None) -> dict[str, Any]:
    """Fetch one owned normalized proposal without disclosing internals."""
    _require_durable_store()
    actor = actor or _current_user()
    site = site or _current_site()
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise UnknownProposal("unknown_proposal", "Unknown proposal")
    record, _doc = _load_write_record(proposal_id.strip())
    _require_owned(record, actor, site)
    _require_write_schema(record)
    _verify_write_record(record)
    # GET is read-only: expiry is enforced (and audited) only by POST
    # decision/execution paths. The projection still reports can_execute
    # false for an expired proposal.
    return record


def decide_write_proposal(proposal_id: str, decision: str, reason: str | None = None,
                          actor: str | None = None, site: str | None = None) -> dict[str, Any]:
    """Apply one explicit owner decision: approve, edit (supersede) or reject."""
    _require_durable_store()
    actor = actor or _current_user()
    site = site or _current_site()
    if decision not in WRITE_DECISIONS:
        raise ProposalError("bad_request", "unsupported decision")
    reason = _bounded_reason(reason)
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise UnknownProposal("unknown_proposal", "Unknown proposal")
    proposal_id = proposal_id.strip()
    if _should_use_frappe():
        try:
            frappe.db.sql(
                "SELECT `name` FROM `tabNexMate Tool Proposal` WHERE `name`=%s FOR UPDATE",
                (proposal_id,))
        except Exception as exc:
            raise ProposalError(
                "lock_unavailable",
                "Proposal row lock unavailable; decision not applied",
            ) from exc
    record, doc = _load_write_record(proposal_id)
    _require_owned(record, actor, site)
    _require_write_schema(record)
    _verify_write_record(record)

    status = record.get("status")
    if status in ("pending", "approved") and _write_record_is_expired(record):
        _expire_write_record(record, doc, proposal_id, actor, site)

    if status == "approved":
        # An approved proposal may only be superseded by an edit; the payload
        # is never mutated. Approve/reject after approval is a stale action.
        if decision != WRITE_EDIT:
            if record.get("decision") == decision:
                return record
            raise ProposalError("bad_status", "Proposal is already approved")
    elif status != "pending":
        # A repeated click returns the already-recorded terminal decision; it
        # never performs a second transition or execution.
        if (record.get("decision") == decision
                and status in ("approved", "rejected", "superseded")):
            return record
        raise ProposalError("bad_status", "Proposal is not pending")

    now = _now_iso()
    record["decision"] = decision
    record["decision_reason"] = reason
    record["decided_at"] = now
    record["approver"] = actor
    if decision == WRITE_APPROVE:
        record["status"] = "approved"
        audit_action = "approved"
    elif decision == WRITE_EDIT:
        record["status"] = "superseded"
        audit_action = "superseded"
    else:
        record["status"] = "rejected"
        audit_action = "rejected"
    _persist_transition(record, doc, proposal_id)
    try:
        _record_audit_required(
            correlation=record["correlation"], request_id=proposal_id,
            action=audit_action, actor=actor, site=site,
            target=record.get("target", ""),
            outcome="success" if decision == WRITE_APPROVE else "denied",
            details={
                "operation": WRITE_OPERATION,
                "decision": decision,
                "decision_reason": reason,
                "approval_snapshot_hash": record.get("approval_snapshot_hash") or "",
            },
            conversation_id=record.get("conversation_id") or "",
            schema_version=WRITE_SCHEMA_VERSION,
            approval_snapshot_hash=record.get("approval_snapshot_hash") or "",
            decision_reason=reason,
        )
    except Exception as exc:
        if _should_use_frappe():
            raise ProposalError(
                "audit_unavailable",
                "Decision not committed: audit failed; request rolled back",
            ) from exc
        _mark_audit_pending(record, doc, proposal_id, "decision_audit_failed")
        raise ProposalError("audit_pending", "Decision audit could not be persisted") from exc
    return record


def _acquire_target_lock(record: dict[str, Any]) -> None:
    """Acquire the single active lock for this target, or fail `conflicting`.

    A create uses the ``<new>`` placeholder so new documents serialize per
    DocType. The lock is held for an uncertain outcome until it is reconciled.
    """
    key = record["target_lock_key"]
    owner = record["name"]
    expires = record.get("expiry") or ""
    now = _now_ts()
    if _should_use_frappe():
        for _attempt in (0, 1):
            try:
                existing = frappe.get_doc(TARGET_LOCK_DOCTYPE, key)
            except Exception:
                existing = None
            if existing is not None:
                if getattr(existing, "proposal_id", "") == owner:
                    return
                if _reclaim_stale_lock(key, existing, now):
                    continue
                raise ConflictingProposal("conflicting", "Target is locked by another proposal")
            try:
                lock = frappe.new_doc(TARGET_LOCK_DOCTYPE)
                lock.update({
                    "target_lock_key": key,
                    "site": record["site"],
                    "target_doctype": record["doctype"],
                    "target_docname": record.get("docname") or "",
                    "proposal_id": owner,
                    "actor": record["actor"],
                    "acquired_at": _naive_utc_datetime(_now_iso()),
                    "expires_at": _naive_utc_datetime(expires),
                })
                _control_insert(TARGET_LOCK_DOCTYPE, lock)
                return
            except ConflictingProposal:
                raise
            except Exception as exc:
                # Unique-key race: re-read once and decide.
                existing = None
                try:
                    existing = frappe.get_doc(TARGET_LOCK_DOCTYPE, key)
                except Exception:
                    existing = None
                if existing is not None and getattr(existing, "proposal_id", "") == owner:
                    return
                if (existing is not None and _attempt == 0
                        and _reclaim_stale_lock(key, existing, now)):
                    continue
                raise ConflictingProposal(
                    "conflicting", "Target lock could not be acquired") from exc
        raise ConflictingProposal("conflicting", "Target lock could not be acquired")

    path = _lock_path(key)
    for _attempt in (0, 1):
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                existing = None
            if isinstance(existing, dict) and existing.get("proposal_id") == owner:
                return
            if isinstance(existing, dict) and _reclaim_stale_fallback_lock(
                    path, existing, now):
                continue
            raise ConflictingProposal("conflicting", "Target is locked by another proposal")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({
                "target_lock_key": key,
                "site": record["site"],
                "target_doctype": record["doctype"],
                "target_docname": record.get("docname") or "",
                "proposal_id": owner,
                "actor": record["actor"],
                "expires_at": expires,
            }, handle)
        return
    raise ConflictingProposal("conflicting", "Target lock could not be acquired")


def _reclaim_stale_lock(key: str, existing, now: float) -> bool:
    """Owner/expiry compare-and-delete under a row lock.

    The row lock prevents a competing execution from replacing the lock while
    this transaction verifies and deletes it. A changed owner/expiry means the
    stale observation is no longer current; the caller must re-read and
    conflict rather than delete a freshly acquired lock.
    """
    owner = getattr(existing, "proposal_id", "")
    expires = getattr(existing, "expires_at", None)
    if not owner or not _lock_is_stale(existing, now):
        return False
    try:
        frappe.db.sql(
            "SELECT `name` FROM `tabNexMate Write Target Lock` "
            "WHERE `target_lock_key`=%s FOR UPDATE", (key,))
        current = frappe.get_doc(TARGET_LOCK_DOCTYPE, key)
    except Exception:
        return False
    if (getattr(current, "proposal_id", "") != owner
            or _naive_utc_datetime(getattr(current, "expires_at", None))
            != _naive_utc_datetime(expires)):
        return False
    try:
        _control_delete(TARGET_LOCK_DOCTYPE, key)
    except Exception:
        return False
    return True


def _reclaim_stale_fallback_lock(path, expected: dict, now: float) -> bool:
    """Compare-and-delete for the explicit dev/test fallback lock."""
    with _FALLBACK_LOCK_MUTEX:
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return False
        if not isinstance(current, dict):
            return False
        if current.get("proposal_id") != expected.get("proposal_id"):
            return False
        if current.get("expires_at") != expected.get("expires_at"):
            return False
        if not _lock_is_stale(current, now):
            return False
        try:
            path.unlink()
        except OSError:
            return False
        return True


def _lock_is_stale(lock, now: float) -> bool:
    value = lock.get("expires_at") if isinstance(lock, dict) else getattr(lock, "expires_at", None)
    parsed = _naive_utc_datetime(value)
    if parsed is None:
        return True
    import datetime
    return parsed < datetime.datetime.now(tz=datetime.timezone.utc).replace(tzinfo=None)


def _release_target_lock(record: dict[str, Any]) -> None:
    """Release only this proposal's lock, under a row lock / mutex.

    An unlocked read followed by an unconditional delete can remove a
    replacement lock acquired by another proposal between the two operations.
    Re-read the owner while holding the lock and delete only on an exact
    match.
    """
    key = record.get("target_lock_key")
    if not key:
        return
    if _should_use_frappe():
        try:
            frappe.db.sql(
                "SELECT `name` FROM `tabNexMate Write Target Lock` "
                "WHERE `target_lock_key`=%s FOR UPDATE", (key,))
            lock = frappe.get_doc(TARGET_LOCK_DOCTYPE, key)
        except Exception:
            return
        if getattr(lock, "proposal_id", "") != record.get("name"):
            return
        try:
            _control_delete(TARGET_LOCK_DOCTYPE, key)
        except Exception:
            return
        return
    path = _lock_path(key)
    with _FALLBACK_LOCK_MUTEX:
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        if (not isinstance(existing, dict)
                or existing.get("proposal_id") != record.get("name")):
            return
        try:
            path.unlink()
        except OSError:
            pass


def _lock_path(key: str) -> Path:
    directory = _fallback_base_dir() / "target_locks"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{key}.json"


def _execution_result(record: dict[str, Any], status: str) -> dict[str, Any]:
    return {
        "proposal_id": record.get("name", ""),
        "status": status,
        "record_status": record.get("status", ""),
        "result": {
            "docname": record.get("result_docname") or "",
            "docstatus": int(record.get("result_docstatus") or 0),
            "modified": _iso_from_value(record.get("result_modified")),
        },
        "audit_correlation": record.get("correlation") or "",
    }


def _deny_execution(record: dict[str, Any], doc, actor: str, site: str,
                    code: str) -> dict[str, Any]:
    record["status"] = "denied"
    _persist_transition(record, doc, record["name"])
    _audit_or_pending(
        record, doc, record["name"],
        correlation=record["correlation"], request_id=record["name"],
        action="denied", actor=actor, site=site,
        target=record.get("target", ""), outcome="denied",
        details={"operation": WRITE_OPERATION, "code": code},
        conversation_id=record.get("conversation_id") or "",
        schema_version=WRITE_SCHEMA_VERSION,
        approval_snapshot_hash=record.get("approval_snapshot_hash") or "",
    )
    _release_target_lock(record)
    return _execution_result(record, "denied")


def _require_execution_approval(record: dict[str, Any], actor: str) -> None:
    """Require the stored owner approval, not merely an ``approved`` status."""
    if record.get("decision") != WRITE_APPROVE:
        raise ProposalError("not_approved", "Proposal has no owner approval")
    if record.get("approver") != actor:
        raise NotOwnedProposal(
            "not_authorized", "Only the approving owner may execute this proposal")
    if not record.get("decided_at"):
        raise ProposalError("not_approved", "Approval timestamp is missing")


def execute_write_proposal(proposal_id: str, actor: str | None = None,
                           site: str | None = None, executor=None) -> dict[str, Any]:
    """Execute one approved normalized proposal after every fresh recheck."""
    from . import erpnext_write, write_policy

    _require_durable_store()
    actor = actor or _current_user()
    site = site or _current_site()
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise UnknownProposal("unknown_proposal", "Unknown proposal")
    proposal_id = proposal_id.strip()
    if _should_use_frappe():
        try:
            frappe.db.sql(
                "SELECT `name` FROM `tabNexMate Tool Proposal` WHERE `name`=%s FOR UPDATE",
                (proposal_id,))
        except Exception as exc:
            raise ProposalError(
                "lock_unavailable",
                "Proposal row lock unavailable; execution not attempted",
            ) from exc
    record, doc = _load_write_record(proposal_id)
    _require_owned(record, actor, site)
    _require_write_schema(record)
    fields = _verify_write_record(record)
    _require_execution_approval(record, actor)

    if record.get("status") in ("succeeded", "reconciled"):
        # Same proposal retried: return the recorded result, never re-write.
        return _execution_result(record, "succeeded")
    if record.get("status") == "uncertain":
        raise ProposalError(
            "uncertain_outcome",
            "Uncertain outcome must be reconciled before any retry",
        )
    if record.get("status") != "approved":
        raise ProposalError("bad_status", "Proposal is not approved")
    if _write_record_is_expired(record):
        _expire_write_record(record, doc, proposal_id, actor, site)
    if not write_policy.environment_is_staging():
        return _deny_execution(record, doc, actor, site, "production_write_denied")

    policy = write_policy.load_policy()
    if policy is None or policy.snapshot_hash != record.get("policy_snapshot_hash"):
        return _deny_execution(record, doc, actor, site, "policy_changed")
    decision = write_policy.decide_write(
        policy, action=record.get("action"), doctype=record.get("doctype"),
        docname=record.get("docname"), fields=fields, actor=actor, site=site)
    if decision.decision != write_policy.DECISION_ASK:
        return _deny_execution(record, doc, actor, site, decision.code)

    try:
        _acquire_target_lock(record)
    except ConflictingProposal:
        record["status"] = "conflicting"
        _persist_transition(record, doc, proposal_id)
        _audit_or_pending(
            record, doc, proposal_id,
            correlation=record["correlation"], request_id=proposal_id,
            action="conflicting", actor=actor, site=site,
            target=record.get("target", ""), outcome="conflicting",
            details={"operation": WRITE_OPERATION},
            conversation_id=record.get("conversation_id") or "",
            schema_version=WRITE_SCHEMA_VERSION,
            approval_snapshot_hash=record.get("approval_snapshot_hash") or "",
        )
        return _execution_result(record, "denied")

    record["status"] = "executing"
    _persist_transition(record, doc, proposal_id)
    try:
        _record_audit_required(
            correlation=record["correlation"], request_id=proposal_id,
            action="execution_attempt", actor=actor, site=site,
            target=record.get("target", ""), outcome="pending",
            details={"operation": WRITE_OPERATION},
            conversation_id=record.get("conversation_id") or "",
            schema_version=WRITE_SCHEMA_VERSION,
            approval_snapshot_hash=record.get("approval_snapshot_hash") or "",
        )
    except Exception as exc:
        record["status"] = "approved"
        _persist_transition(record, doc, proposal_id)
        _release_target_lock(record)
        raise ProposalError(
            "audit_unavailable",
            "Execution attempt could not be audited; no write was attempted",
        ) from exc

    if executor is not None:
        outcome = executor(record)
    else:
        outcome = erpnext_write.execute(
            action=record.get("action"), doctype=record.get("doctype"),
            docname=record.get("docname"), fields=fields,
            allowed_fields=write_policy.allowed_fields(
                policy, record.get("doctype"), record.get("action")),
            expected_modified=record.get("expected_modified"),
            expected_docstatus=record.get("expected_docstatus"),
        )

    status = getattr(outcome, "status", "failed")
    if status == "succeeded":
        record["status"] = "reconciled" if getattr(outcome, "reconciled", False) else "succeeded"
        record["result_docname"] = getattr(outcome, "docname", "") or ""
        record["result_docstatus"] = int(getattr(outcome, "docstatus", 0) or 0)
        record["result_modified"] = _iso_from_value(getattr(outcome, "modified", ""))
        record["executed_at"] = _now_iso()
        audit_action, audit_outcome = "succeeded", "success"
    elif status == "denied":
        record["status"] = "denied"
        audit_action, audit_outcome = "denied", "denied"
    elif status == "rollback_required":
        # Known prohibited postcondition (e.g. a controller submitted the
        # document). Raising lets Frappe roll back the write and the
        # executing transition. The offline fallback restores the approved
        # state explicitly so no fake rollback is implied.
        if not _should_use_frappe():
            record["status"] = "approved"
            _persist_transition(record, doc, proposal_id)
            _release_target_lock(record)
        raise ProposalError(
            "rollback_required",
            "Target is not a draft; the write was rolled back",
        )
    elif status == "uncertain":
        record["status"] = "uncertain"
        audit_action, audit_outcome = "uncertain", "uncertain"
    else:
        record["status"] = "failed"
        audit_action, audit_outcome = "failed", "failed"
    record["pending_outcome"] = status
    _persist_transition(record, doc, proposal_id)
    _audit_or_pending(
        record, doc, proposal_id,
        correlation=record["correlation"], request_id=proposal_id,
        action=audit_action, actor=actor, site=site,
        target=record.get("target", ""), outcome=audit_outcome,
        details={
            "operation": WRITE_OPERATION,
            "code": getattr(outcome, "code", "") or "",
            "reconciled": bool(getattr(outcome, "reconciled", False)),
            "result_docname": record.get("result_docname") or "",
            "result_docstatus": int(record.get("result_docstatus") or 0),
            "result_modified": _iso_from_value(record.get("result_modified")),
            "permission_recheck": (
                (getattr(outcome, "evidence", {}) or {}).get(
                    "permission_recheck", {})),
            "evidence": getattr(outcome, "evidence", {}) or {},
        },
        decision_reason=record.get("decision_reason") or "",
        conversation_id=record.get("conversation_id") or "",
        schema_version=WRITE_SCHEMA_VERSION,
        approval_snapshot_hash=record.get("approval_snapshot_hash") or "",
        result_docname=record.get("result_docname") or "",
        result_docstatus=int(record.get("result_docstatus") or 0),
        result_modified=_naive_utc_datetime(record.get("result_modified")),
    )
    if record["status"] != "uncertain":
        _release_target_lock(record)
    return _execution_result(record, "succeeded" if status == "succeeded" else status)


def write_proposal_projection(record: dict[str, Any]) -> dict[str, Any]:
    """The exact bounded browser projection for one normalized proposal."""
    fields = _loads_json(record.get("field_payload"), {})
    if not isinstance(fields, dict):
        fields = {}
    diff = _loads_json(record.get("field_diff"), [])
    if not isinstance(diff, list):
        diff = []
    validation = _loads_json(record.get("validation_summary"), {})
    if not isinstance(validation, dict):
        validation = {}
    validation.setdefault("draft_only", True)
    validation.setdefault("field_count", len(fields))
    validation.setdefault("warnings", [])
    status = record.get("status") or ""
    expired = _write_record_is_expired(record) if status in ("pending", "approved") else False
    can_execute = False
    if (status == "approved" and not expired
            and record.get("decision") == WRITE_APPROVE
            and record.get("decided_at")):
        from . import write_policy
        can_execute = write_policy.environment_is_staging()
    return {
        "proposal_id": record.get("name") or "",
        "conversation_id": record.get("conversation_id") or None,
        "schema_version": int(record.get("proposal_schema_version") or 0),
        "policy_version": record.get("policy_version") or "",
        "status": status,
        "action": record.get("action") or "",
        "doctype": record.get("doctype") or "",
        "docname": record.get("docname") or None,
        "reason": record.get("reason") or "",
        "expires_at": _iso_from_value(record.get("expiry")),
        "preview": {
            "fields": fields,
            "diff": diff,
            "validation": validation,
        },
        "decision": record.get("decision") or None,
        "decision_reason": record.get("decision_reason") or None,
        "can_decide": status == "pending" and not expired,
        "can_execute": can_execute,
    }


def list_proposals(actor: str | None = None, site: str | None = None,
                   statuses: list[str] | tuple[str, ...] | None = None,
                   limit: int | None = None) -> list[dict[str, Any]]:
    """List proposals — fails closed without Frappe unless explicit fallback.

    Frappe is authoritative; fallback is explicitly isolated dev/test only.
    ``statuses`` and ``limit`` narrow the read in the database rather than
    after it, so the inbox never loads every historical proposal. A Frappe
    query failure is logged and re-raised so the caller can report a bounded
    error instead of silently showing an empty inbox.
    """
    _require_durable_store()
    if _should_use_frappe():
        filters = {}
        if actor:
            filters["actor"] = actor
        if site:
            filters["site"] = site
        if statuses is not None:
            filters["status"] = ["in", list(statuses)]
        try:
            docs = frappe.get_all(
                TOOL_PROPOSAL_DOCTYPE,
                filters=filters,
                fields=["name"],
                order_by="expiry desc",
                limit_page_length=limit,
            )
        except Exception:
            logger.exception("proposal_list_query_failed")
            raise
        return [_frappe_to_dict(
            frappe.get_doc(TOOL_PROPOSAL_DOCTYPE, r.name, ignore_permissions=True)
        ) for r in docs]
    out = _list_fallback()
    if actor:
        out = [d for d in out if d.get("actor") == actor]
    if site:
        out = [d for d in out if d.get("site") == site]
    if statuses is not None:
        allowed = set(statuses)
        out = [d for d in out if d.get("status") in allowed]
    if limit is not None:
        # The Frappe branch orders by expiry (creation + TTL) before limiting;
        # mirror that so a bounded fallback read keeps the newest records.
        out = sorted(
            out,
            key=lambda record: float(record.get("expiry_ts") or 0),
            reverse=True,
        )[:limit]
    return out

def clear_fallback() -> None:
    """Test helper: clear all fallback proposals and locks."""
    for p in _fallback_dir().glob("*.json"):
        try:
            p.unlink()
        except Exception:
            pass
    _FALLBACK_LOCKS.clear()
    _FALLBACK_LOCK_OWNER.clear()
