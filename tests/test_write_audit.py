"""Phase 1 write audit: conversation/snapshot/result fields and fail-closed.

Offline only; the durable store is the explicit fallback directory or a
synthetic Frappe that fails on demand.
"""

import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"
os.environ["NEXMATE_TEST_USER"] = "audit-user"
os.environ["NEXMATE_TEST_SITE"] = "audit-site"

import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"
sys.path.insert(0, str(Path(__file__).resolve().parent))

from write_fakes import FakeError, FakeFrappe, load_module  # noqa: E402


class WriteAuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nexmate-write-audit-")
        os.environ["NEXMATE_DURABLE_DIR"] = self.tmp
        os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"
        self.frappe = FakeFrappe()
        package = types.ModuleType("erpnext_ai_copilot")
        self.audit = load_module(
            "erpnext_ai_copilot.audit", APP / "audit.py",
            self.frappe, package=package)

    def tearDown(self):
        self.audit.clear_fallback()
        shutil.rmtree(self.tmp, ignore_errors=True)
        os.environ.pop("NEXMATE_DURABLE_DIR", None)

    def record(self, **overrides):
        request = {
            "correlation": "corr-1", "request_id": "NMTP-00001",
            "action": "succeeded", "actor": "audit-user", "site": "audit-site",
            "target": "Customer:CUST-1", "outcome": "success",
            "details": {"operation": "business_write"},
            "conversation_id": "NM-00001", "schema_version": 1,
            "approval_snapshot_hash": "a" * 64,
            "decision_reason": "approved by the owner",
            "result_docname": "CUST-1", "result_docstatus": 0,
            "result_modified": "2026-11-29T12:01:00+00:00",
        }
        request.update(overrides)
        return self.audit.record_audit(**request)

    def test_new_fields_are_persisted_and_queryable(self):
        entry = self.record()
        self.assertEqual(entry["conversation_id"], "NM-00001")
        self.assertEqual(entry["schema_version"], 1)
        self.assertEqual(entry["approval_snapshot_hash"], "a" * 64)
        self.assertEqual(entry["decision_reason"], "approved by the owner")
        self.assertEqual(entry["result_docname"], "CUST-1")
        self.assertEqual(entry["result_docstatus"], 0)
        self.assertEqual(entry["result_modified"], "2026-11-29T12:01:00+00:00")
        rows = self.audit.query_by_correlation(
            "corr-1", actor="audit-user", site="audit-site")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["approval_snapshot_hash"], "a" * 64)
        self.assertEqual(rows[0]["conversation_id"], "NM-00001")

    def test_decision_reason_is_secret_scrubbed_and_bounded(self):
        entry = self.record(decision_reason="token " + "f" * 64)
        self.assertEqual(entry["decision_reason"], "[REDACTED]")
        entry = self.record(decision_reason="x" * 2000)
        self.assertEqual(len(entry["decision_reason"]), 500)

    def test_production_insert_failure_raises_without_file_fallback(self):
        os.environ["NEXMATE_DURABLE_FALLBACK"] = "0"
        self.frappe.new_doc = mock.Mock(side_effect=RuntimeError("db down"))
        with mock.patch.object(self.audit, "_should_use_frappe", return_value=True), \
                mock.patch.object(self.audit, "_fallback_explicitly_allowed", return_value=False):
            with self.assertRaises(self.audit.AuditUnavailable) as ctx:
                self.record()
        self.assertEqual(ctx.exception.category, "frappe_audit_failed")
        self.assertEqual(list(self.audit._fallback_dir().rglob("*.json")), [])

    def test_production_query_and_count_failures_raise(self):
        self.frappe.get_all = mock.Mock(side_effect=RuntimeError("db down"))
        with mock.patch.object(self.audit, "_should_use_frappe", return_value=True), \
                mock.patch.object(self.audit, "_fallback_explicitly_allowed", return_value=False):
            with self.assertRaises(self.audit.AuditUnavailable) as query_ctx:
                self.audit.query_by_correlation(
                    "corr-1", actor="audit-user", site="audit-site")
            with self.assertRaises(self.audit.AuditUnavailable) as count_ctx:
                self.audit.count_entries()
        self.assertEqual(query_ctx.exception.category, "frappe_audit_unavailable")
        self.assertEqual(count_ctx.exception.category, "frappe_audit_unavailable")

    def test_frappe_datetime_modified_is_queryable(self):
        import datetime
        import types

        doc = types.SimpleNamespace(
            correlation="corr-dt", request_id="NMTP-DT",
            action="succeeded", actor="audit-user", site="audit-site",
            target="Customer:CUST-1", outcome="success", details="{}",
            redacted=0, modified=datetime.datetime(2026, 11, 29, 12, 0, 0),
            conversation_id="", schema_version=1,
            approval_snapshot_hash="", decision_reason="",
            result_docname="", result_docstatus=0, result_modified=None,
        )
        self.frappe.get_roles = mock.Mock(return_value=["System Manager"])
        self.frappe.get_all = mock.Mock(
            return_value=[types.SimpleNamespace(name="AUD-DT")])
        self.frappe.get_doc = mock.Mock(return_value=doc)
        with mock.patch.object(self.audit, "_should_use_frappe", return_value=True):
            rows = self.audit.query_by_correlation(
                "corr-dt", actor="audit-user", site="audit-site")
        self.assertEqual(len(rows), 1)
        self.assertGreater(rows[0]["timestamp"], 0)

    def test_count_fails_closed_without_frappe_or_fallback(self):
        with mock.patch.object(self.audit, "_should_use_frappe", return_value=False), \
                mock.patch.object(self.audit, "_fallback_explicitly_allowed", return_value=False):
            with self.assertRaises(self.audit.AuditUnavailable):
                self.audit.count_entries()

    def test_explicit_dev_fallback_is_marked_pending(self):
        self.frappe.new_doc = mock.Mock(side_effect=RuntimeError("db down"))
        with mock.patch.object(self.audit, "_should_use_frappe", return_value=True), \
                mock.patch.object(self.audit, "_fallback_explicitly_allowed", return_value=True):
            entry = self.record()
        self.assertTrue(entry.get("audit_pending"))
        self.assertTrue(list(self.audit._fallback_dir().rglob("*.json")))

    def test_control_insert_is_limited_to_the_audit_doctype(self):
        class Business:
            doctype = "Customer"
            inserted = False

            def insert(self, **kwargs):
                self.inserted = True

        business = Business()
        with self.assertRaises(self.audit.AuditUnavailable) as ctx:
            self.audit._control_insert(business)
        self.assertEqual(ctx.exception.category, "forbidden_doctype_bypass")
        self.assertFalse(business.inserted)

    def test_audit_controller_is_append_only(self):
        controller = load_module(
            "erpnext_ai_copilot.audit_controller",
            APP / "erpnext_ai_copilot" / "doctype" / "nexmate_audit_entry"
            / "nexmate_audit_entry.py",
            self.frappe, package=types.ModuleType("erpnext_ai_copilot"))

        current = types.SimpleNamespace(is_new=lambda: False)
        with self.assertRaises(FakeError):
            controller.NexMateAuditEntry.validate(current)
        with self.assertRaises(FakeError):
            controller.NexMateAuditEntry.on_trash(current)
        # An insert (is_new True) is allowed.
        controller.NexMateAuditEntry.validate(types.SimpleNamespace(is_new=lambda: True))

    def test_retention_has_no_in_place_delete_path(self):
        source = (APP / "audit.py").read_text(encoding="utf-8")
        self.assertNotIn("frappe.db.delete", source)
        self.assertNotIn("delete_doc", source)
        self.assertIn("archive-only", (APP / "erpnext_ai_copilot" / "doctype"
                                       / "nexmate_audit_entry" / "nexmate_audit_entry.py")
                      .read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
