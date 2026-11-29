"""Correlated audit ledger entry — append-only ORM guard.

Every update and every deletion through the Frappe ORM is refused. Phase 1
retention is archive-only: an expired slice is archived outside the API and the
row remains. Authenticated in-place pruning is deferred to a separately
approved privileged path.

Limitation: direct database writes, ``frappe.db.delete``/``set_value`` or a
privileged raw SQL connection bypass Python controllers. A database trigger or
constraint requires a separately approved change and is not claimed here.
"""

import frappe
from frappe import _
from frappe.model.document import Document


class NexMateAuditEntry(Document):
    """Correlated audit ledger entry — append-only."""

    def validate(self):
        if self.is_new():
            return
        frappe.throw(
            _("Audit entries are append-only and cannot be modified."),
            title=_("Immutable Audit Entry"),
        )

    def on_trash(self):
        frappe.throw(
            _("Audit entries are append-only and cannot be deleted."),
            title=_("Immutable Audit Entry"),
        )
