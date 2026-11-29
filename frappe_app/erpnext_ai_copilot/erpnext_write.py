"""Draft-only, session-authenticated ERPNext business-write executor.

Phase 1A contract (see ``openspec/changes/desk-business-write-proposals``):

* executes only draft ``create``/``update`` as the live Frappe session user;
* uses permission-aware Frappe ORM only — never ``ignore_permissions`` for the
  business target, never raw SQL, never a shared HTTP credential, never
  ``set_user``;
* rejects every system/workflow/naming/accounting/stock/GL field *before* the
  administrator field allowlist is consulted, so an enabled field rule can
  never make a protected field writable;
* requires every non-protected field to be explicitly allowlisted;
* accepts flat scalar fields only (child tables and attachments are deferred);
* rechecks Permission Levels explicitly instead of allowing Frappe to silently
  reset a high-permlevel value;
* refuses a stale ``modified``/``docstatus`` and never overwrites a newer
  document;
* reports an unknown outcome as ``uncertain`` and never invents success. An
  update with a known docname is reconciled by read-back; a create whose result
  name is unknown stays uncertain for manual reconciliation.

The module is a pure executor: policy admission and proposal lifecycle belong to
``write_policy`` and ``proposals``.
"""

import datetime
import decimal
import json
from dataclasses import dataclass, field as _dc_field

try:  # pragma: no cover - exercised only inside a real Frappe process
    import frappe
except Exception:  # pragma: no cover - offline import guard
    frappe = None  # type: ignore[assignment]

SUPPORTED_ACTIONS = ("create", "update")

# ---------------------------------------------------------------------------
# Unconditional protected-field policy
#
# This list is the hard boundary the field allowlist cannot cross. It is
# deliberately generous: over-blocking a field only means an administrator
# cannot write it in Phase 1, while under-blocking a controller-owned value
# would corrupt accounting or workflow state.
# ---------------------------------------------------------------------------

#: A preview never echoes an unbounded existing value. Larger values are
#: omitted from the diff and the whole preview is bounded before persistence.
MAX_PREVIEW_VALUE_BYTES = 4096
MAX_PREVIEW_BYTES = 65536

PROTECTED_SYSTEM_FIELDS = frozenset({
    "name", "owner", "creation", "modified", "modified_by", "docstatus", "idx",
    "parent", "parentfield", "parenttype", "amended_from",
    "_user_tags", "_comments", "_assign", "_liked_by", "_seen", "_comment_count",
})

PROTECTED_WORKFLOW_FIELDS = frozenset({
    "status", "workflow_state", "naming_series",
})

#: Controller-computed totals, taxes, currency conversion and accounting/GL
#: values. ERPNext controllers derive these; a draft write must never set them.
PROTECTED_ACCOUNTING_FIELDS = frozenset({
    "grand_total", "base_grand_total", "rounded_total", "base_rounded_total",
    "net_total", "base_net_total", "total", "base_total",
    "total_taxes_and_charges", "base_total_taxes_and_charges",
    "total_advance", "base_total_advance", "outstanding_amount",
    "base_outstanding_amount", "paid_amount", "base_paid_amount",
    "received_amount", "base_received_amount", "difference_amount",
    "write_off_amount", "base_write_off_amount", "allocated_amount",
    "unallocated_amount", "advance_amount", "base_advance_amount",
    "total_debit", "total_credit", "total_debit_in_account_currency",
    "total_credit_in_account_currency", "debit", "credit",
    "debit_in_account_currency", "credit_in_account_currency",
    "debit_in_company_currency", "credit_in_company_currency",
    "balance", "account_currency", "amount", "base_amount",
    "amount_in_account_currency", "base_amount_in_account_currency",
    "conversion_rate", "base_exchange_rate", "exchange_rate",
    "plc_conversion_rate", "tax_amount", "total_tax", "base_tax_amount",
    "rate", "base_rate", "price_list_rate", "discount_percentage",
    "discount_amount", "base_discount_amount", "is_pos", "is_return",
    "is_debit_note", "update_stock", "against", "against_voucher_type",
    "against_voucher", "voucher_type", "voucher_no",
})

#: Stock ledger and valuation values derived by the stock controller.
PROTECTED_STOCK_FIELDS = frozenset({
    "stock_value", "stock_value_difference", "valuation_rate",
    "base_valuation_rate", "incoming_rate", "outgoing_rate", "qty",
    "transfer_qty", "stock_qty", "actual_qty", "ordered_qty", "received_qty",
    "delivered_qty", "billed_qty", "returned_qty", "total_qty",
    "total_net_weight", "total_weight", "per_delivered", "per_billed",
    "per_installed", "per_returned", "billed_amt", "reserved_qty",
    "projected_qty",
})

PROTECTED_FIELDS = frozenset(
    PROTECTED_SYSTEM_FIELDS
    | PROTECTED_WORKFLOW_FIELDS
    | PROTECTED_ACCOUNTING_FIELDS
    | PROTECTED_STOCK_FIELDS
)

#: DocType-specific additions. The global sets above already cover the standard
#: transaction vocabulary; these entries are the explicit per-DocType map the
#: design requires, including fields whose meaning is local to one DocType.
PROTECTED_BY_DOCTYPE: dict[str, frozenset[str]] = {
    "Sales Invoice": frozenset(PROTECTED_ACCOUNTING_FIELDS | PROTECTED_STOCK_FIELDS | {
        "is_consolidated", "per_returned",
    }),
    "Purchase Invoice": frozenset(PROTECTED_ACCOUNTING_FIELDS | PROTECTED_STOCK_FIELDS | {
        "is_consolidated", "per_returned",
    }),
    "Sales Order": frozenset(PROTECTED_ACCOUNTING_FIELDS | PROTECTED_STOCK_FIELDS),
    "Purchase Order": frozenset(PROTECTED_ACCOUNTING_FIELDS | PROTECTED_STOCK_FIELDS),
    "Quotation": frozenset(PROTECTED_ACCOUNTING_FIELDS | PROTECTED_STOCK_FIELDS),
    "Delivery Note": frozenset(PROTECTED_ACCOUNTING_FIELDS | PROTECTED_STOCK_FIELDS),
    "Purchase Receipt": frozenset(PROTECTED_ACCOUNTING_FIELDS | PROTECTED_STOCK_FIELDS),
    "Payment Entry": frozenset(PROTECTED_ACCOUNTING_FIELDS | {
        "party_balance", "total_allocated_amount", "unallocated_amount",
        "base_total_allocated_amount", "source_exchange_rate",
        "target_exchange_rate", "paid_to_account_balance",
        "paid_from_account_balance",
    }),
    "Journal Entry": frozenset(PROTECTED_ACCOUNTING_FIELDS | {
        "total_amount", "total_amount_in_account_currency", "multi_currency",
    }),
    "GL Entry": frozenset(PROTECTED_ACCOUNTING_FIELDS | PROTECTED_SYSTEM_FIELDS),
    "Stock Entry": frozenset(PROTECTED_STOCK_FIELDS | PROTECTED_ACCOUNTING_FIELDS | {
        "total_incoming_value", "total_outgoing_value", "value_difference",
        "total_additional_costs",
    }),
    "Item": frozenset({
        "opening_stock", "valuation_rate", "last_purchase_rate",
        "standard_rate",
    }),
    "Employee": frozenset({"status"}),
    "Timesheet": frozenset({"total_hours", "total_billable_hours"}),
}

#: Field types that are never writable in Phase 1: layout/system surfaces,
#: child tables, attachment mutation and password material.
FORBIDDEN_FIELDTYPES = frozenset({
    "Section Break", "Column Break", "Tab Break", "HTML", "Button",
    "Table", "Table MultiSelect", "Attach", "Attach Image", "Password",
})

CHILD_TABLE_FIELDTYPES = frozenset({"Table", "Table MultiSelect"})

MAX_NAME_CHARS = 140
MAX_FIELDNAME_CHARS = 140
MAX_FIELDS = 100

_UNCERTAIN_MARKERS = (
    "timeout", "timed out", "connection", "transport", "broken pipe",
    "temporary failure", "uncertain", "deadlock",
)


class WriteRefusal(Exception):
    """Typed internal refusal. ``code`` is bounded and safe to audit/store."""

    status = "denied"

    def __init__(self, code: str, reason: str = ""):
        self.code = code
        self.reason = (reason or "")[:200]
        super().__init__(self.code)


class PermissionDenied(WriteRefusal):
    pass


class StaleTarget(WriteRefusal):
    pass


class InvalidRequest(WriteRefusal):
    status = "denied"


class NotFound(WriteRefusal):
    pass


@dataclass(frozen=True)
class Precheck:
    expected_modified: str
    expected_docstatus: int
    permission_summary: dict
    validation_summary: dict
    diff: tuple


@dataclass(frozen=True)
class WriteOutcome:
    status: str
    code: str = ""
    docname: str = ""
    docstatus: int | None = None
    modified: str = ""
    reconciled: bool = False
    evidence: dict = _dc_field(default_factory=dict)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def protected_fields(doctype: str) -> frozenset[str]:
    """The unconditional protected set for one DocType."""
    return PROTECTED_FIELDS | PROTECTED_BY_DOCTYPE.get(doctype, frozenset())


def _meta(doctype: str):
    if not isinstance(doctype, str) or not doctype or len(doctype) > MAX_NAME_CHARS:
        raise InvalidRequest("invalid_doctype")
    try:
        meta = frappe.get_meta(doctype)
    except Exception:
        raise InvalidRequest("doctype_not_found") from None
    if getattr(meta, "istable", False) or getattr(meta, "issingle", False):
        raise InvalidRequest("not_a_business_doctype")
    return meta


def _bounded_name(value) -> str:
    if not isinstance(value, str):
        raise InvalidRequest("invalid_docname")
    value = value.strip()
    if not value or len(value) > MAX_NAME_CHARS:
        raise InvalidRequest("invalid_docname")
    return value


def _json_value(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)
    return str(value)


def _iso_utc(value) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=datetime.timezone.utc)
        return value.isoformat()
    return str(value)


def _compare_modified(expected: str, actual) -> bool:
    """Exact-instant comparison, naive values interpreted as UTC."""
    actual_iso = _iso_utc(actual)
    if not expected or not actual_iso:
        return False
    try:
        left = datetime.datetime.fromisoformat(str(expected).replace("Z", "+00:00"))
        right = datetime.datetime.fromisoformat(str(actual_iso).replace("Z", "+00:00"))
    except Exception:
        return False
    if left.tzinfo is None:
        left = left.replace(tzinfo=datetime.timezone.utc)
    if right.tzinfo is None:
        right = right.replace(tzinfo=datetime.timezone.utc)
    return left == right


def _value_matches(current, intended) -> bool:
    if isinstance(current, decimal.Decimal) or isinstance(intended, decimal.Decimal):
        try:
            return decimal.Decimal(str(current)) == decimal.Decimal(str(intended))
        except Exception:
            return False
    if isinstance(current, datetime.datetime) or isinstance(current, datetime.date):
        return _json_value(current) == _json_value(intended)
    return current == intended


def _is_uncertain(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return any(marker in text for marker in _UNCERTAIN_MARKERS)


# ---------------------------------------------------------------------------
# Field validation
# ---------------------------------------------------------------------------


def validate_field_values(fields) -> dict:
    if not isinstance(fields, dict) or not fields:
        raise InvalidRequest("no_fields")
    if len(fields) > MAX_FIELDS:
        raise InvalidRequest("too_many_fields")
    clean = {}
    for fieldname, value in fields.items():
        if not isinstance(fieldname, str) or not fieldname or len(fieldname) > MAX_FIELDNAME_CHARS:
            raise InvalidRequest("invalid_fieldname")
        if isinstance(value, (dict, list, tuple, set)):
            # Child-table rows and nested structures are out of Phase 1 scope.
            raise InvalidRequest("non_flat_field_value")
        if not (value is None or isinstance(value, (str, int, float, bool))):
            raise InvalidRequest("non_flat_field_value")
        clean[fieldname] = value
    return clean


def _field_meta(meta, fieldname: str):
    try:
        df = meta.get_field(fieldname)
    except Exception:
        df = None
    if df is None:
        raise InvalidRequest("unknown_field")
    return df


def validate_fields(meta, doctype: str, action: str, fields: dict,
                    allowed_fields, doc) -> list[dict]:
    """Validate every field, protected-first, and return the intended diff.

    ``doc`` is the loaded target for an update or a fresh unsaved document for a
    create; it is used only for the explicit Permission Level check.
    """
    if action not in SUPPORTED_ACTIONS:
        raise InvalidRequest("unsupported_action")
    allowed = frozenset(allowed_fields or ())
    protected = protected_fields(doctype)
    diff = []
    for fieldname, value in fields.items():
        # 1. Unconditional protected-field policy. A field rule cannot override.
        if fieldname in protected:
            raise InvalidRequest("protected_field")
        # 2. Administrator field allowlist.
        if fieldname not in allowed:
            raise InvalidRequest("field_not_allowed")
        # 3. Meta existence and writability.
        df = _field_meta(meta, fieldname)
        fieldtype = getattr(df, "fieldtype", "") or ""
        if fieldtype in CHILD_TABLE_FIELDTYPES:
            raise InvalidRequest("child_table_not_supported")
        if fieldtype in FORBIDDEN_FIELDTYPES:
            raise InvalidRequest("field_type_not_allowed")
        if getattr(df, "read_only", 0):
            raise InvalidRequest("field_read_only")
        if action == "update" and getattr(df, "set_only_once", 0):
            raise InvalidRequest("field_set_only_once")
        # 4. Explicit Permission Level gate. Never let Frappe silently reset.
        permlevel = int(getattr(df, "permlevel", 0) or 0)
        if permlevel > 0:
            try:
                allowed_level = bool(doc.has_permlevel_access_to(fieldname, df, "write"))
            except Exception:
                allowed_level = False
            if not allowed_level:
                raise PermissionDenied("permission_level_denied")
        # 5. The diff may only echo an existing value the caller can READ.
        # A write-permitted but read-restricted field must not leak its value.
        from_value = None
        if action == "update":
            readable = True
            if permlevel > 0:
                try:
                    readable = bool(
                        doc.has_permlevel_access_to(fieldname, df, "read"))
                except Exception:
                    readable = False
            if readable:
                from_value = _json_value(doc.get(fieldname))
                try:
                    if len(json.dumps(from_value).encode("utf-8")) > MAX_PREVIEW_VALUE_BYTES:
                        from_value = None
                except (TypeError, ValueError):
                    from_value = None
        diff.append({
            "fieldname": fieldname,
            "from": from_value,
            "to": _json_value(value),
        })
    if action == "update":
        # Only an update echoes existing values, so only its diff can exceed
        # the create payload bound. Creates are bounded by the policy's
        # canonical field-byte limit before this point.
        try:
            if len(json.dumps(diff).encode("utf-8")) > MAX_PREVIEW_BYTES:
                raise InvalidRequest("preview_too_large")
        except (TypeError, ValueError):
            raise InvalidRequest("preview_invalid")
    return diff


# ---------------------------------------------------------------------------
# Precheck (proposal creation): read-only target inspection
# ---------------------------------------------------------------------------


def _load_for_update(doctype: str, docname: str):
    docname = _bounded_name(docname)
    try:
        if not frappe.has_permission(doctype, ptype="read", docname=docname):
            raise PermissionDenied("permission_denied")
        if not frappe.has_permission(doctype, ptype="write", docname=docname):
            raise PermissionDenied("permission_denied")
        doc = frappe.get_doc(doctype, docname)
    except WriteRefusal:
        raise
    except Exception as exc:
        if _is_not_found(exc):
            raise NotFound("not_found") from None
        raise PermissionDenied("permission_denied") from None
    if int(getattr(doc, "docstatus", 0) or 0) != 0:
        raise StaleTarget("submitted_target")
    return doc


def _is_not_found(exc: Exception) -> bool:
    if frappe is not None:
        not_found = getattr(frappe, "DoesNotExistError", None)
        if isinstance(not_found, type) and isinstance(exc, not_found):
            return True
    return "does not exist" in str(exc).lower() or "not found" in str(exc).lower()


def precheck(*, action: str, doctype: str, docname, fields: dict, allowed_fields) -> Precheck:
    """Run the read-only creation checks and return bounded summaries.

    Raises :class:`WriteRefusal` on any denial. Never mutates the target.
    """
    if action not in SUPPORTED_ACTIONS:
        raise InvalidRequest("unsupported_action")
    fields = validate_field_values(fields)
    meta = _meta(doctype)
    draft_doc = None
    doc = None
    if action == "create":
        if docname not in (None, ""):
            raise InvalidRequest("invalid_target")
        try:
            if not frappe.has_permission(doctype, ptype="create"):
                raise PermissionDenied("permission_denied")
        except WriteRefusal:
            raise
        except Exception:
            raise PermissionDenied("permission_denied") from None
        try:
            draft_doc = frappe.new_doc(doctype)
        except Exception:
            raise InvalidRequest("doctype_not_found") from None
        doc = draft_doc
        expected_modified = ""
        expected_docstatus = 0
    else:
        docname = _bounded_name(docname)
        doc = _load_for_update(doctype, docname)
        expected_modified = _iso_utc(getattr(doc, "modified", ""))
        expected_docstatus = int(getattr(doc, "docstatus", 0) or 0)
    diff = validate_fields(meta, doctype, action, fields, allowed_fields, doc)
    if action == "create":
        # A create has no "from" side; the preview diff is empty.
        diff = []
    permission_summary = {
        "action": action,
        "doctype": doctype,
        "docname": docname or "",
        "permission_checked": True,
        "permlevel_checked": True,
    }
    validation_summary = {
        "draft_only": True,
        "field_count": len(fields),
        "warnings": [],
    }
    return Precheck(
        expected_modified=expected_modified,
        expected_docstatus=expected_docstatus,
        permission_summary=permission_summary,
        validation_summary=validation_summary,
        diff=tuple(diff),
    )


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute(*, action: str, doctype: str, docname, fields: dict, allowed_fields,
            expected_modified, expected_docstatus) -> WriteOutcome:
    """Execute one approved draft write as the live session user.

    Returns a :class:`WriteOutcome`; it never raises for an expected refusal.
    The caller owns policy, approval and audit; this function owns the target.
    """
    recheck = {
        "action": action,
        "doctype": doctype,
        "permission_checked": False,
        "permlevel_checked": False,
        "allowed": True,
        "code": "",
    }
    mutation_started = False
    doc = None
    try:
        fields = validate_field_values(fields)
        if action not in SUPPORTED_ACTIONS:
            raise InvalidRequest("unsupported_action")
        meta = _meta(doctype)
        if action == "create":
            if docname not in (None, ""):
                raise InvalidRequest("invalid_target")
            recheck["permission_checked"] = True
            if not frappe.has_permission(doctype, ptype="create"):
                raise PermissionDenied("permission_denied")
            doc = frappe.new_doc(doctype)
            validate_fields(meta, doctype, action, fields, allowed_fields, doc)
            recheck["permlevel_checked"] = True
            doc.update(fields)
            mutation_started = True
            doc.insert()
            if int(getattr(doc, "docstatus", 0) or 0) != 0:
                return _rollback_required(recheck, "docstatus_not_draft")
            return WriteOutcome(
                "succeeded",
                docname=str(getattr(doc, "name", "") or ""),
                docstatus=int(getattr(doc, "docstatus", 0) or 0),
                modified=_iso_utc(getattr(doc, "modified", "")),
                evidence=_recheck_evidence(recheck),
            )

        # Update: read and re-check the exact target bound at approval time.
        docname = _bounded_name(docname)
        recheck["permission_checked"] = True
        if not frappe.has_permission(doctype, ptype="read", docname=docname):
            raise PermissionDenied("permission_denied")
        if not frappe.has_permission(doctype, ptype="write", docname=docname):
            raise PermissionDenied("permission_denied")
        doc = frappe.get_doc(doctype, docname)
        if int(getattr(doc, "docstatus", 0) or 0) != 0 or int(expected_docstatus or 0) != 0:
            raise StaleTarget("submitted_target")
        if not _compare_modified(expected_modified, getattr(doc, "modified", "")):
            raise StaleTarget("stale_target")
        validate_fields(meta, doctype, action, fields, allowed_fields, doc)
        recheck["permlevel_checked"] = True
        doc.update(fields)
        mutation_started = True
        doc.save()
        if int(getattr(doc, "docstatus", 0) or 0) != 0:
            return _rollback_required(recheck, "docstatus_not_draft")
        return WriteOutcome(
            "succeeded",
            docname=docname,
            docstatus=int(getattr(doc, "docstatus", 0) or 0),
            modified=_iso_utc(getattr(doc, "modified", "")),
            evidence=_recheck_evidence(recheck),
        )
    except StaleTarget as refusal:
        recheck.update(allowed=False, code=refusal.code)
        return WriteOutcome("denied", refusal.code,
                            evidence=_recheck_evidence(recheck))
    except WriteRefusal as refusal:
        recheck.update(allowed=False, code=refusal.code)
        return WriteOutcome(refusal.status, refusal.code,
                            evidence=_recheck_evidence(recheck))
    except Exception as exc:
        # Once insert()/save() was entered, Frappe may have run after_insert/
        # on_update hooks after the DB mutation. Any exception from that call
        # is therefore ambiguous, including ValidationError/PermissionError.
        # Never report a clean failed/denied outcome; reconcile an update by
        # read-back and leave a create uncertain.
        if mutation_started:
            # A controller may submit/cancel the document and then raise.
            # If the in-memory document proves a non-draft state, this is a
            # known prohibited postcondition, not ordinary uncertainty.
            if int(getattr(doc, "docstatus", 0) or 0) != 0:
                return _rollback_required(recheck, "docstatus_not_draft")
            return _post_mutation_outcome(
                action, doctype, docname, fields, expected_modified,
                recheck, code="uncertain_outcome")
        if _is_permission_exception(exc):
            recheck.update(allowed=False, code="permission_denied")
            return WriteOutcome("denied", "permission_denied",
                                evidence=_recheck_evidence(recheck))
        if _is_uncertain(exc):
            if action == "update":
                confirmed, evidence = reconcile_update(
                    doctype, docname, fields, expected_modified)
                if confirmed:
                    recheck["code"] = "reconciled"
                    return WriteOutcome(
                        "succeeded", "reconciled",
                        docname=str(docname), docstatus=0,
                        modified=str(evidence.get("modified", "")),
                        reconciled=True,
                        evidence={**_recheck_evidence(recheck), **evidence},
                    )
            recheck["code"] = "uncertain_outcome"
            return WriteOutcome("uncertain", "uncertain_outcome",
                                evidence=_recheck_evidence(recheck))
        recheck["code"] = "doctype_rejected"
        return WriteOutcome("failed", "doctype_rejected",
                            evidence=_recheck_evidence(recheck))


def _post_mutation_outcome(action, doctype, docname, fields,
                           expected_modified, recheck, *, code: str):
    """Ambiguous post-mutation result: reconcile an update, never claim clean.

    A create whose name is unknown stays uncertain for explicit
    reconciliation. An update is confirmed only by reading the intended
    values and a changed version back from the database.
    """
    if action == "update":
        confirmed, evidence = reconcile_update(
            doctype, docname, fields, expected_modified)
        if confirmed:
            recheck["code"] = "reconciled"
            return WriteOutcome(
                "succeeded", "reconciled",
                docname=str(docname), docstatus=0,
                modified=str(evidence.get("modified", "")),
                reconciled=True,
                evidence={**_recheck_evidence(recheck), **evidence},
            )
        if evidence.get("read_back") == "not_draft":
            return _rollback_required(recheck, "docstatus_not_draft")
    recheck["code"] = code
    return WriteOutcome("uncertain", code,
                        evidence=_recheck_evidence(recheck))


def _rollback_required(recheck: dict, code: str) -> WriteOutcome:
    """Known prohibited postcondition (e.g. controller submitted the draft).

    This is not ambiguous uncertainty: the caller must roll the request back,
    never commit a submitted/cancelled document through the draft-only path.
    """
    recheck["code"] = code
    return WriteOutcome("rollback_required", code,
                        evidence=_recheck_evidence(recheck))


def _recheck_evidence(recheck: dict) -> dict:
    return {"permission_recheck": dict(recheck)}


def _is_permission_exception(exc: Exception) -> bool:
    if frappe is not None:
        permission_error = getattr(frappe, "PermissionError", None)
        if isinstance(permission_error, type) and isinstance(exc, permission_error):
            return True
    return False


def reconcile_update(doctype: str, docname: str, fields: dict,
                     previous_modified) -> tuple[bool, dict]:
    """Confirm an uncertain update by reading the exact target back.

    Confirmed only when every intended field now holds the intended value *and*
    the document version changed from the approved expected version. Anything
    less remains uncertain.
    """
    try:
        if not frappe.has_permission(doctype, ptype="read", docname=docname):
            return False, {"read_back": "permission_denied"}
        doc = frappe.get_doc(doctype, docname)
    except Exception:
        return False, {"read_back": "unavailable"}
    if int(getattr(doc, "docstatus", 0) or 0) != 0:
        return False, {"read_back": "not_draft"}
    for fieldname, intended in fields.items():
        if not _value_matches(doc.get(fieldname), intended):
            return False, {"read_back": "field_mismatch"}
    actual = getattr(doc, "modified", "")
    if not previous_modified or _compare_modified(previous_modified, actual):
        # An unchanged version cannot prove the timed-out write landed.
        return False, {"read_back": "unchanged_version"}
    return True, {"read_back": "confirmed", "modified": _iso_utc(actual), "docstatus": 0}
