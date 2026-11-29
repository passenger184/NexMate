"""Single active execution lock per ``(site, DocType, docname)``.

The unique ``target_lock_key`` enforces the tuple; the row is created and
released only by the guarded control-plane helpers in ``proposals.py``. A stale
lock expires with the proposal's bounded TTL and is reclaimed by
compare-and-set on ``proposal_id``.
"""

import frappe
from frappe.model.document import Document


class NexMateWriteTargetLock(Document):
    """Control-plane lock row; never a business document."""
