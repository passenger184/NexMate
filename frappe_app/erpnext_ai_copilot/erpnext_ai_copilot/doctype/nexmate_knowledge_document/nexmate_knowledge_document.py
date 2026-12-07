"""NexMate Knowledge Document controller.

One row per Knowledge Source (``doc_id``). :mod:`erpnext_ai_copilot.knowledge_registry`
is the only writer; this controller is the last line of defence for the
DocType's invariants:

* ``doc_id`` is non-empty, bounded and unique by exact (case-sensitive) match;
* ``hash``, when set, is a 64-character lowercase sha256 hex digest;
* ``chunks`` is a non-negative integer;
* company knowledge (``company_doc``/``code``) names its owning site;
* status moves only forward: ``active -> superseded|failed|deleted`` and
  ``failed -> active|deleted``. A ``deleted`` row is never resurrected.

Every violation raises through ``frappe.throw``; nothing is silently coerced.
"""

import frappe
from frappe.model.document import Document

from erpnext_ai_copilot.knowledge_registry import (
    ALLOWED_TRANSITIONS,
    AUDIENCES,
    MAX_DOC_ID_CHARS,
    SITE_REQUIRED_SOURCE_TYPES,
    SOURCE_TYPES,
    STATUSES,
    hash_is_valid,
    valid_doc_id,
)

KNOWLEDGE_DOCTYPE = "NexMate Knowledge Document"


class NexMateKnowledgeDocument(Document):
    """Registry row for one Knowledge Source."""

    def validate(self):
        self._validate_doc_id()
        self._validate_choices()
        self._validate_hash()
        self._validate_chunks()
        self._validate_site()
        self._validate_status_transition()

    # -- individual invariants -------------------------------------------

    def _validate_doc_id(self) -> None:
        doc_id = self.get("doc_id")
        if not valid_doc_id(doc_id):
            frappe.throw(
                "doc_id must be a non-empty, trimmed string of at most "
                f"{MAX_DOC_ID_CHARS} characters without control characters.")
        rows = frappe.get_all(
            KNOWLEDGE_DOCTYPE, filters={"doc_id": doc_id},
            fields=["name", "doc_id"], limit=5, ignore_permissions=True)
        for row in rows:
            if row.get("name") and row.get("name") == getattr(self, "name", None):
                continue
            if row.get("doc_id") == doc_id:
                frappe.throw(
                    f"A Knowledge Source already exists for doc_id {doc_id!r}.")
            frappe.throw(
                f"doc_id {doc_id!r} differs only by case from existing "
                f"Knowledge Source {row.get('doc_id')!r}; doc_id matching is "
                "case-sensitive.")

    def _validate_choices(self) -> None:
        source_type = self.get("source_type")
        if source_type and source_type not in SOURCE_TYPES:
            frappe.throw(f"Invalid source_type: {source_type!r}.")
        audience = self.get("audience")
        if audience and audience not in AUDIENCES:
            frappe.throw(f"Invalid audience: {audience!r}.")
        status = self.get("status")
        if status not in STATUSES:
            frappe.throw(f"Invalid status: {status!r}.")

    def _validate_hash(self) -> None:
        value = self.get("hash")
        if not hash_is_valid(value):
            frappe.throw(
                "hash must be a 64-character lowercase sha256 hex digest.")

    def _validate_chunks(self) -> None:
        chunks = self.get("chunks")
        if (not isinstance(chunks, int) or isinstance(chunks, bool)
                or chunks < 0):
            frappe.throw("chunks must be a non-negative integer.")
        version = self.get("version")
        if (version not in (None, "")
                and (not isinstance(version, int) or isinstance(version, bool)
                     or version < 0)):
            frappe.throw("version must be a non-negative integer.")

    def _validate_site(self) -> None:
        site = self.get("site")
        if site is not None and not isinstance(site, str):
            frappe.throw("site must be a string.")
        if (self.get("source_type") in SITE_REQUIRED_SOURCE_TYPES
                and not (site or "").strip()):
            frappe.throw(
                f"site is required for source_type {self.get('source_type')!r}.")

    def _validate_status_transition(self) -> None:
        status = self.get("status") or "active"
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if before is None:
            return
        previous = before.get("status") or "active"
        if previous == status:
            return
        if status not in ALLOWED_TRANSITIONS.get(previous, frozenset()):
            frappe.throw(
                f"Invalid Knowledge Source status transition: {previous} to "
                f"{status}.")
