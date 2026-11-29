"""Durable tool proposal — ORM immutability guards.

Frappe owns lifecycle transitions; every business field is immutable after
creation, terminal records are immutable, and the only permitted post-terminal
mutation is the ``audit_pending`` repair transition updating status and the
repair metadata. Deletion through the ORM is refused.

Limitation: direct database writes, ``frappe.db.delete``/``set_value`` or a
privileged raw SQL connection bypass Python controllers. A database trigger or
constraint requires a separately approved change and is not claimed here.
"""

import frappe
from frappe import _
from frappe.model.document import Document

#: Fields that only Frappe's lifecycle may change after creation.
LIFECYCLE_FIELDS = (
    "status",
    "approver",
    "executed_at",
    "decision",
    "decision_reason",
    "decided_at",
    "result_docname",
    "result_docstatus",
    "result_modified",
    "repair_status",
    "repair_reason",
    "repaired_by",
    "repaired_at",
)

#: Everything else is a business field and must never change after insert.
BUSINESS_FIELDS = (
    "operation",
    "proposal_schema_version",
    "policy_version",
    "policy_snapshot_hash",
    "conversation_id",
    "target_doctype",
    "docname",
    "action",
    "target",
    "payload",
    "diff_preview",
    "field_payload",
    "field_diff",
    "validation_summary",
    "permission_summary",
    "expected_modified",
    "expected_docstatus",
    "idempotency_key",
    "idempotency_scope",
    "target_lock_key",
    "approval_snapshot_hash",
    "reason",
    "actor",
    "site",
    "correlation",
    "expiry",
    "preconditions",
    "payload_hash",
    "created_at",
)

TERMINAL_STATUSES = frozenset({
    "succeeded", "failed", "denied", "reconciled", "rejected", "superseded",
    "expired", "conflicting", "audit_pending",
})

#: Status transitions accepted from the ORM. ``audit_pending`` may follow any
#: outcome; the audit-repair transition may only reach reconciled/failed.
ALLOWED_TRANSITIONS = {
    "pending": frozenset({"approved", "rejected", "superseded", "expired", "audit_pending"}),
    "approved": frozenset({
        "executing", "expired", "denied", "failed", "audit_pending",
        "superseded", "conflicting",
    }),
    "executing": frozenset({"succeeded", "failed", "denied", "uncertain", "approved", "audit_pending"}),
    "uncertain": frozenset({"reconciled", "failed", "audit_pending"}),
    "audit_pending": frozenset({"reconciled", "failed"}),
}

REPAIR_FIELDS = frozenset({"repair_status", "repair_reason", "repaired_by", "repaired_at"})
DECISION_FIELDS = frozenset({"decision", "decision_reason", "decided_at", "approver"})
RESULT_FIELDS = frozenset({
    "result_docname", "result_docstatus", "result_modified", "executed_at",
})


def immutable_field_changes(before: dict, after: dict) -> list[str]:
    """Return business fields that differ between two document snapshots."""
    return [
        fieldname for fieldname in BUSINESS_FIELDS
        if (fieldname in before or fieldname in after)
        and before.get(fieldname) != after.get(fieldname)
    ]


def disallowed_lifecycle_changes(before_status: str, after_status: str,
                                 changed: list[str]) -> list[str]:
    """Lifecycle fields may only move with the transition that owns them."""
    allowed = set()
    if before_status == "pending" and after_status in ("approved", "rejected", "superseded"):
        allowed |= DECISION_FIELDS
    if before_status == "approved" and after_status == "superseded":
        # Edit after approval supersedes without mutating the approved payload.
        allowed |= DECISION_FIELDS
    if before_status == "executing" and after_status in (
            "succeeded", "failed", "denied", "uncertain", "audit_pending"):
        allowed |= RESULT_FIELDS
    if before_status == "uncertain" and after_status in ("reconciled", "failed"):
        allowed |= RESULT_FIELDS
    if after_status == "audit_pending" or before_status == "audit_pending":
        # Entering or leaving the repair state may update repair metadata only.
        allowed |= REPAIR_FIELDS
    return [fieldname for fieldname in changed if fieldname not in allowed]


def transition_allowed(before_status: str, after_status: str) -> bool:
    if before_status == after_status:
        return True
    if after_status == "audit_pending":
        return True
    return after_status in ALLOWED_TRANSITIONS.get(before_status or "", frozenset())


def terminal_field_changes(before: dict, after: dict) -> list[str]:
    """After a terminal state only ``status`` and repair metadata may change."""
    changed = []
    for key in LIFECYCLE_FIELDS:
        if key == "status" or key in REPAIR_FIELDS:
            continue
        if before.get(key) != after.get(key):
            changed.append(key)
    return changed


class NexMateToolProposal(Document):
    """Durable tool proposal — lifecycle-owned, immutable business fields."""

    def validate(self):
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if before is None:
            return
        before_values = {key: before.get(key) for key in BUSINESS_FIELDS + LIFECYCLE_FIELDS}
        after_values = {key: self.get(key) for key in BUSINESS_FIELDS + LIFECYCLE_FIELDS}
        changes = immutable_field_changes(before_values, after_values)
        if changes:
            frappe.throw(
                _("Proposal business fields are immutable: {0}").format(", ".join(sorted(changes))),
                title=_("Immutable Proposal"),
            )
        before_status = before.get("status") or ""
        after_status = self.get("status") or ""
        if not transition_allowed(before_status, after_status):
            frappe.throw(
                _("Invalid proposal status transition: {0} to {1}").format(
                    before_status, after_status),
                title=_("Invalid Proposal Transition"),
            )
        changed_lifecycle = [
            fieldname for fieldname in LIFECYCLE_FIELDS
            if fieldname != "status"
            and before_values.get(fieldname) != after_values.get(fieldname)
        ]
        disallowed = disallowed_lifecycle_changes(
            before_status, after_status, changed_lifecycle)
        if disallowed:
            frappe.throw(
                _("Lifecycle fields are immutable for this transition: {0}").format(
                    ", ".join(sorted(disallowed))),
                title=_("Immutable Proposal"),
            )
        expected_decision = {
            ("pending", "approved"): "approve",
            ("pending", "rejected"): "reject",
            ("pending", "superseded"): "edit",
            ("approved", "superseded"): "edit",
        }.get((before_status, after_status))
        if expected_decision is not None:
            if (self.get("decision") or "") != expected_decision:
                frappe.throw(
                    _("A {0} transition requires decision={1}").format(
                        after_status, expected_decision),
                    title=_("Invalid Proposal Decision"),
                )
            if not self.get("approver") or not self.get("decided_at"):
                frappe.throw(
                    _("A decision requires the approving actor and timestamp"),
                    title=_("Invalid Proposal Decision"),
                )
        if before_status in TERMINAL_STATUSES:
            changed = terminal_field_changes(before_values, after_values)
            if changed:
                frappe.throw(
                    _("Terminal proposal fields are immutable: {0}").format(
                        ", ".join(sorted(changed))),
                    title=_("Immutable Proposal"),
                )

    def on_trash(self):
        frappe.throw(
            _("Tool proposals are append-only and cannot be deleted."),
            title=_("Immutable Proposal"),
        )
