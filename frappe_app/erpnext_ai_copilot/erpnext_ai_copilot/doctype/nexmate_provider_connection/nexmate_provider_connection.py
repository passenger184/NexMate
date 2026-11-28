import frappe
from frappe.model.document import Document


class NexMateProviderConnection(Document):
    """One owner's provider credential and its model catalog.

    Access rules live in ``provider_config.py``; the DocType permission is
    System Manager only so ordinary users cannot browse arbitrary records.
    """
