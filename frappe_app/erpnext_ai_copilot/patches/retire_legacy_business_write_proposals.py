"""Retire legacy M5 proposals under the normalized draft-write contract.

Additive schema changes (new Settings/proposal/audit fields, the two write-rule
child tables and the target-lock DocType) are applied by the normal Frappe
model sync, not here. This patch only performs the bounded legacy-row backfill:

* every pre-normalized row keeps ``proposal_schema_version = 0``;
* legacy ``business_write`` proposals that are still ``pending``/``approved``
  become ``expired`` with the recorded reason — they are never upgraded into an
  executable state and are never deleted;
* ``idempotency_scope`` is set to SQL ``NULL`` (never ``""``), because
  MariaDB's unique index permits multiple NULLs but collides on shared empty
  strings;
* the patch aborts, printing the duplicate query result, if any duplicate
  non-NULL scope already exists.

Exception recording (design section 10): this patch uses Frappe DB
control-plane updates for the legacy backfill because a legacy row cannot be
re-saved through the new immutable controller. It touches only NexMate control
records, never business data.

Idempotent: safe to run more than once. Live execution remains separately gated
on a backup and maintenance window.
"""

import frappe

PROPOSAL_DOCTYPE = "NexMate Tool Proposal"
LEGACY_REASON = "M5 legacy proposal not executable under the draft-only contract"

DUPLICATE_SCOPE_QUERY = """
SELECT idempotency_scope, COUNT(*) AS row_count
FROM `tabNexMate Tool Proposal`
WHERE idempotency_scope IS NOT NULL AND idempotency_scope <> ''
GROUP BY idempotency_scope
HAVING COUNT(*) > 1
"""


def duplicate_scopes():
    return frappe.db.sql(DUPLICATE_SCOPE_QUERY, as_dict=True)


def execute():
    duplicates = duplicate_scopes()
    if duplicates:
        raise RuntimeError(
            "Duplicate non-NULL idempotency scopes block the unique index; "
            f"resolve before migrating: {duplicates}")

    frappe.db.sql(
        "UPDATE `tabNexMate Tool Proposal` SET idempotency_scope=NULL "
        "WHERE idempotency_scope=''"
    )
    frappe.db.sql(
        "UPDATE `tabNexMate Tool Proposal` SET proposal_schema_version=0 "
        "WHERE (target_doctype IS NULL OR target_doctype='') "
        "AND (field_payload IS NULL OR field_payload='')"
    )
    frappe.db.sql(
        "UPDATE `tabNexMate Tool Proposal` "
        "SET status='expired', decision_reason=%s "
        "WHERE operation='business_write' AND status IN ('pending','approved') "
        "AND (target_doctype IS NULL OR target_doctype='')",
        (LEGACY_REASON,),
    )
