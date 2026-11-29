"""One exact writable field under a ``NexMate Write DocType Rule`` row.

Any field without an enabled row is denied. The unconditional protected-field
policy in ``erpnext_write`` still denies system, workflow, naming and computed
accounting fields even when a row is enabled here.
"""

import frappe
from frappe.model.document import Document


class NexMateWriteFieldRule(Document):
    """A field allowlist entry: exact fieldname plus create/update flags."""
