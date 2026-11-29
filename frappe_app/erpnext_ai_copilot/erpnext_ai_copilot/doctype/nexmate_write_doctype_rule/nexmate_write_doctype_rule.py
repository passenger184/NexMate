"""One administrator-configured DocType permitted for NexMate draft writes.

The parent ``NexMate Settings`` controller validates the row set (existence,
duplicates, child-table exclusion) when the Settings record is saved; runtime
authorization still fails closed independently.
"""

import frappe
from frappe.model.document import Document


class NexMateWriteDocTypeRule(Document):
    """A DocType allowlist entry: exact DocType plus create/update flags."""
