"""Remove the superseded flat ``NexMate Model Config`` storage.

The provider-connection upgrade replaced one-record-per-model storage before
that DocType was ever committed. The test Bench has the empty table from the
first migration. This patch is idempotent and never touches provider records.
"""

import frappe


def execute():
    if frappe.db.exists("DocType", "NexMate Model Config"):
        frappe.delete_doc("DocType", "NexMate Model Config",
                          force=True, ignore_permissions=True)
    if frappe.db.table_exists("NexMate Model Config"):
        frappe.db.sql_ddl("DROP TABLE IF EXISTS `tabNexMate Model Config`")
