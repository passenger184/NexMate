"""Offline tests for the NexMate Knowledge Document controller.

Frappe is stubbed (see ``frappe_stubs``): no bench or database is used. The
controller's own validation is exercised directly; Frappe's save pipeline,
permission engine and link validation are NOT covered here.
"""

import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from frappe_stubs import FakeFrappe, FakeValidationError, load_module

APP_ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = APP_ROOT
DOCTYPE_DIR = (APP_ROOT / "erpnext_ai_copilot" / "doctype"
               / "nexmate_knowledge_document")
DOCTYPE_JSON = DOCTYPE_DIR / "nexmate_knowledge_document.json"
DOCTYPE = "NexMate Knowledge Document"
VALID_HASH = "a" * 64


class KnowledgeDocumentControllerTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.package = types.ModuleType("erpnext_ai_copilot")
        self.package.__path__ = []
        self.registry = load_module(
            "erpnext_ai_copilot.knowledge_registry",
            MODULE_DIR / "knowledge_registry.py",
            {"frappe": self.frappe})
        self.package.knowledge_registry = self.registry
        self.modules = mock.patch.dict(sys.modules, {
            "frappe": self.frappe,
            "frappe.model": self.frappe.model,
            "frappe.model.document": self.frappe.model.document,
            "erpnext_ai_copilot": self.package,
            "erpnext_ai_copilot.knowledge_registry": self.registry,
        })
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.controller = load_module(
            "erpnext_ai_copilot.erpnext_ai_copilot.doctype."
            "nexmate_knowledge_document.nexmate_knowledge_document",
            DOCTYPE_DIR / "nexmate_knowledge_document.py")

    # -- helpers ---------------------------------------------------------

    def _doc(self, *, name=None, before_status=None, is_new=True, **values):
        row = dict(
            doc_id="docs/accounts", title="Accounts",
            source="https://example.invalid/accounts",
            source_type="erpnext_docs", audience="both", version=1,
            chunks=3, hash=VALID_HASH, status="active", site="")
        row.update(values)
        doc = self.controller.NexMateKnowledgeDocument()
        doc.name = name
        doc._is_new = is_new
        if before_status is not None:
            doc._before = types.SimpleNamespace(
                get=lambda key, default=None: {"status": before_status}.get(
                    key, default))
        for key, value in row.items():
            doc.set(key, value)
        return doc

    def _seed(self, doc_id, *, name="NKD-00001", status="active"):
        doc = self.frappe.get_doc({
            "doctype": DOCTYPE, "doc_id": doc_id, "title": doc_id,
            "status": status, "chunks": 1,
        })
        doc.name = name
        return doc.insert()

    # -- validation ------------------------------------------------------

    def test_valid_row_passes(self):
        self._doc().validate()

    def test_doc_id_is_required_and_bounded(self):
        for bad in ("", "   ", "x" * 141, "has\nnewline", None, 123):
            with self.subTest(doc_id=bad):
                with self.assertRaises(FakeValidationError):
                    self._doc(doc_id=bad).validate()

    def test_duplicate_doc_id_is_refused(self):
        self._seed("docs/accounts")
        with self.assertRaises(FakeValidationError) as caught:
            self._doc().validate()
        self.assertIn("already exists", str(caught.exception))

    def test_case_only_variant_is_refused(self):
        self._seed("Docs/Accounts")
        with self.assertRaises(FakeValidationError) as caught:
            self._doc().validate()
        self.assertIn("case", str(caught.exception))

    def test_update_of_the_same_row_is_not_a_duplicate(self):
        self._seed("docs/accounts")
        self._doc(name="NKD-00001", is_new=False,
                  before_status="active").validate()

    def test_hash_must_be_lowercase_sha256_when_set(self):
        for bad in ("A" * 64, "a" * 63, "g" * 64, 42):
            with self.subTest(hash=bad):
                with self.assertRaises(FakeValidationError):
                    self._doc(hash=bad).validate()
        self._doc(hash="").validate()
        self._doc(hash=VALID_HASH).validate()

    def test_chunks_must_be_non_negative(self):
        for bad in (-1, "3", None, True):
            with self.subTest(chunks=bad):
                with self.assertRaises(FakeValidationError):
                    self._doc(chunks=bad).validate()

    def test_site_required_for_company_knowledge(self):
        for source_type in ("company_doc", "code"):
            with self.subTest(source_type=source_type):
                with self.assertRaises(FakeValidationError):
                    self._doc(source_type=source_type).validate()
                self._doc(source_type=source_type,
                          site="site1.example.invalid").validate()

    def test_status_transitions(self):
        allowed = (("active", "superseded"), ("active", "failed"),
                   ("active", "deleted"), ("failed", "active"),
                   ("active", "active"), ("failed", "deleted"),
                   ("superseded", "superseded"))
        refused = (("deleted", "active"), ("superseded", "active"),
                   ("deleted", "failed"), ("deleted", "superseded"))
        for before, after in allowed:
            with self.subTest(before=before, after=after):
                self._doc(name="NKD-00001", is_new=False,
                          before_status=before, status=after).validate()
        for before, after in refused:
            with self.subTest(before=before, after=after):
                with self.assertRaises(FakeValidationError):
                    self._doc(name="NKD-00001", is_new=False,
                              before_status=before, status=after).validate()

    def test_unknown_status_is_refused(self):
        with self.assertRaises(FakeValidationError):
            self._doc(status="bogus").validate()

    def test_registry_sync_rows_validate_for_every_source_type(self):
        for source_type in self.registry.SOURCE_TYPES:
            site = ("site1.example.invalid"
                    if source_type in self.registry.SITE_REQUIRED_SOURCE_TYPES
                    else "")
            with self.subTest(source_type=source_type):
                self._doc(doc_id=f"docs/{source_type}",
                          source_type=source_type, site=site).validate()

    def test_failed_row_can_be_reactivated_by_sync(self):
        self._doc(name="NKD-00001", is_new=False, before_status="failed",
                  status="active").validate()

    # -- DocType JSON contract ------------------------------------------

    def test_doctype_json_contract(self):
        spec = json.loads(DOCTYPE_JSON.read_text(encoding="utf-8"))
        self.assertEqual(spec["name"], DOCTYPE)
        self.assertEqual(spec["module"], "Erpnext AI Copilot")
        self.assertEqual(spec["track_changes"], 1)
        fields = {field["fieldname"]: field for field in spec["fields"]}
        for name in ("title", "doc_id", "source", "source_type", "audience",
                     "version", "chunks", "hash", "status", "uploaded_by",
                     "site", "updated_at", "failure_reason"):
            self.assertIn(name, fields)
        self.assertEqual(fields["doc_id"]["unique"], 1)
        self.assertEqual(fields["doc_id"]["reqd"], 1)
        self.assertEqual(fields["title"]["reqd"], 1)
        self.assertEqual(fields["status"]["default"], "active")
        self.assertEqual(fields["status"]["options"].split("\n"),
                         ["active", "superseded", "failed", "deleted"])
        self.assertEqual(fields["source_type"]["options"].split("\n"), [
            "erpnext_docs", "framework_docs", "company_doc", "code",
            "forum_qa", "resolved_issue", "memory"])
        self.assertEqual(fields["audience"]["options"].split("\n"),
                         ["employee", "developer", "both"])
        roles = {perm["role"] for perm in spec["permissions"]}
        self.assertEqual(roles, {"System Manager", "NexMate User"})
        self.assertNotIn("Guest", roles)
        self.assertNotIn("All", roles)
        for perm in spec["permissions"]:
            self.assertEqual(perm.get("read"), 1)
            self.assertEqual(perm.get("write"), 1)


if __name__ == "__main__":
    unittest.main()
