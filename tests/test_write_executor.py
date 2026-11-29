"""Phase 1 draft executor: permissions, protected fields, stale and uncertain.

Offline only: a synthetic Frappe models the exact ORM surface the executor uses.
No real document, database, model or network is touched.
"""

import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"
sys.path.insert(0, str(Path(__file__).resolve().parent))

from write_fakes import FakeField, FakeFrappe, load_module  # noqa: E402

FIELDS = [
    FakeField("customer_name"),
    FakeField("customer_type"),
    FakeField("disabled", fieldtype="Check"),
    FakeField("status"),
    FakeField("workflow_state"),
    FakeField("naming_series"),
    FakeField("docstatus", fieldtype="Int"),
    FakeField("owner"),
    FakeField("amended_from"),
    FakeField("grand_total", fieldtype="Currency"),
    FakeField("total_taxes_and_charges", fieldtype="Currency"),
    FakeField("qty", fieldtype="Float"),
    FakeField("debit", fieldtype="Currency"),
    FakeField("items", fieldtype="Table"),
    FakeField("attachments", fieldtype="Attach"),
    FakeField("secret", fieldtype="Password"),
    FakeField("notes", fieldtype="Text", read_only=1),
    FakeField("legal_name", set_only_once=1),
    FakeField("level_one", permlevel=1),
]

ALLOWED = frozenset({
    "customer_name", "customer_type", "disabled", "status", "workflow_state",
    "naming_series", "docstatus", "owner", "amended_from", "grand_total",
    "total_taxes_and_charges", "qty", "debit", "items", "attachments",
    "secret", "notes", "legal_name", "level_one",
})


class ExecutorTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.frappe.add_meta("Customer", FIELDS)
        self.executor = load_module(
            "erpnext_ai_copilot.erpnext_write", APP / "erpnext_write.py",
            self.frappe)

    def precheck(self, **overrides):
        request = {
            "action": "create", "doctype": "Customer", "docname": "",
            "fields": {"customer_name": "Acme"}, "allowed_fields": ALLOWED,
        }
        request.update(overrides)
        return self.executor.precheck(**request)

    def execute(self, **overrides):
        request = {
            "action": "create", "doctype": "Customer", "docname": "",
            "fields": {"customer_name": "Acme"}, "allowed_fields": ALLOWED,
            "expected_modified": "", "expected_docstatus": 0,
        }
        request.update(overrides)
        return self.executor.execute(**request)

    # -- happy paths -----------------------------------------------------

    def test_create_succeeds_without_permission_bypass(self):
        outcome = self.execute()
        self.assertEqual(outcome.status, "succeeded")
        self.assertEqual(outcome.docstatus, 0)
        self.assertTrue(outcome.docname)
        created = self.frappe.created[-1]
        self.assertTrue(created.inserted)
        # No ignore_permissions on the business target.
        self.assertNotIn("ignore_permissions", created.insert_kwargs)

    def test_update_succeeds_and_captures_version(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        expected = doc.modified.isoformat()
        outcome = self.execute(
            action="update", docname="CUST-0001",
            fields={"customer_name": "New"}, expected_modified=expected)
        self.assertEqual(outcome.status, "succeeded")
        self.assertEqual(outcome.docname, "CUST-0001")
        self.assertNotEqual(outcome.modified, "")
        self.assertNotIn("ignore_permissions", doc.save_kwargs)
        self.assertEqual(doc.get("customer_name"), "New")

    def test_precheck_records_diff_and_expected_version(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        result = self.precheck(
            action="update", docname="CUST-0001",
            fields={"customer_name": "New"})
        self.assertEqual(result.expected_docstatus, 0)
        self.assertEqual(result.expected_modified, doc.modified.isoformat())
        self.assertEqual(result.diff[0]["fieldname"], "customer_name")
        self.assertEqual(result.diff[0]["from"], "Old")
        self.assertEqual(result.diff[0]["to"], "New")
        self.assertEqual(result.validation_summary["field_count"], 1)
        self.assertTrue(result.validation_summary["draft_only"])

    # -- permissions -----------------------------------------------------

    def test_create_requires_create_permission(self):
        self.frappe.set_permission("Customer", "create", allowed=False)
        outcome = self.execute()
        self.assertEqual((outcome.status, outcome.code), ("denied", "permission_denied"))
        self.assertTrue(self.frappe.created == [])

    def test_permission_error_after_insert_is_uncertain(self):
        original_new_doc = self.frappe.new_doc

        def permission_denied_new_doc(doctype, *args, **kwargs):
            doc = original_new_doc(doctype, *args, **kwargs)
            doc.insert = lambda *a, **k: (_ for _ in ()).throw(
                self.frappe.PermissionError("post-write denied"))
            return doc

        self.frappe.new_doc = permission_denied_new_doc
        outcome = self.execute()
        self.assertEqual((outcome.status, outcome.code),
                         ("uncertain", "uncertain_outcome"))

    def test_update_requires_read_and_write_permission(self):
        self.frappe.add_document("Customer", "CUST-0001", {"customer_name": "Old"})
        self.frappe.set_permission("Customer", "write", docname="CUST-0001", allowed=False)
        outcome = self.execute(action="update", docname="CUST-0001",
                               expected_modified="2026-01-01T00:00:00+00:00")
        self.assertEqual(outcome.code, "permission_denied")

        self.frappe.set_permission("Customer", "write", docname="CUST-0001", allowed=True)
        self.frappe.set_permission("Customer", "read", docname="CUST-0001", allowed=False)
        outcome = self.execute(action="update", docname="CUST-0001",
                               expected_modified="2026-01-01T00:00:00+00:00")
        self.assertEqual(outcome.code, "permission_denied")

    def test_read_denied_write_allowed_never_leaks_existing_values(self):
        self.frappe.add_document(
            "Customer", "CUST-0002", {"customer_name": "SECRET-EXISTING"})
        self.frappe.set_permission(
            "Customer", "write", docname="CUST-0002", allowed=True)
        self.frappe.set_permission(
            "Customer", "read", docname="CUST-0002", allowed=False)
        with self.assertRaises(self.executor.PermissionDenied) as caught:
            self.precheck(action="update", docname="CUST-0002",
                          fields={"customer_name": "New"})
        self.assertEqual(caught.exception.code, "permission_denied")
        self.assertNotIn("SECRET-EXISTING", str(caught.exception))
        outcome = self.execute(
            action="update", docname="CUST-0002",
            fields={"customer_name": "New"},
            expected_modified="2026-01-01T00:00:00+00:00")
        self.assertEqual(outcome.code, "permission_denied")
        self.assertNotIn("SECRET-EXISTING", str(outcome.evidence))

    def test_reconciliation_with_revoked_read_is_not_confirmed(self):
        self.frappe.add_document(
            "Customer", "CUST-0003", {"customer_name": "SECRET-EXISTING"})
        self.frappe.set_permission(
            "Customer", "read", docname="CUST-0003", allowed=False)
        confirmed, evidence = self.executor.reconcile_update(
            "Customer", "CUST-0003", {"customer_name": "New"}, None)
        self.assertFalse(confirmed)
        self.assertEqual(evidence["read_back"], "permission_denied")
        self.assertNotIn("SECRET-EXISTING", str(evidence))

    def test_native_record_permission_matrix_is_honored_per_target(self):
        """User Permission / if_owner / DocShare are native outcomes per doc.

        The executor must consult the live per-document decision and never
        substitute a role shortcut, so an allowed sibling document must not
        widen access to a denied one.
        """
        for mechanism in ("user_permission", "if_owner", "docshare"):
            with self.subTest(mechanism=mechanism):
                self.frappe.documents.clear()
                allowed = self.frappe.add_document(
                    "Customer", "CUST-ALLOWED", {"customer_name": "Allowed"})
                denied = self.frappe.add_document(
                    "Customer", "CUST-DENIED", {"customer_name": "Denied"})
                self.frappe.set_permission("Customer", "write",
                                           docname="CUST-ALLOWED", allowed=True)
                self.frappe.set_permission("Customer", "write",
                                           docname="CUST-DENIED", allowed=False)
                ok = self.execute(
                    action="update", docname="CUST-ALLOWED",
                    fields={"customer_name": "Changed"},
                    expected_modified=allowed.modified.isoformat())
                self.assertEqual(ok.status, "succeeded")
                refused = self.execute(
                    action="update", docname="CUST-DENIED",
                    fields={"customer_name": "Changed"},
                    expected_modified=denied.modified.isoformat())
                self.assertEqual(refused.code, "permission_denied")
                self.assertEqual(denied.get("customer_name"), "Denied")

    def test_permlevel_field_denied_explicitly(self):
        doc = self.frappe.add_document("Customer", "CUST-0001", {})
        outcome = self.execute(
            action="update", docname="CUST-0001",
            fields={"level_one": "secret"}, expected_modified=doc.modified.isoformat())
        self.assertEqual(outcome.code, "permission_level_denied")

    def test_near_limit_create_is_not_rejected_by_preview_cap(self):
        frappe = FakeFrappe()
        names = [f"f{i}" for i in range(50)]
        frappe.add_meta("Customer", [FakeField(n) for n in names])
        executor = load_module(
            "erpnext_ai_copilot.erpnext_write", APP / "erpnext_write.py", frappe)
        fields = {name: "x" * 1200 for name in names}
        # A 60 KB create payload is inside the declared intent bound and must
        # not be rejected by the update-only preview cap.
        result = executor.precheck(
            action="create", doctype="Customer", docname="",
            fields=fields, allowed_fields=frozenset(names))
        self.assertEqual(result.diff, ())

    def test_read_restricted_existing_value_is_not_echoed(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"level_one": "SENSITIVE-OLD"},
            permlevel_access={"write": {1}, "read": set()})
        result = self.precheck(
            action="update", docname="CUST-0001",
            fields={"level_one": "new"})
        self.assertIsNone(result.diff[0]["from"])

    def test_oversized_existing_value_is_not_echoed(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "x" * 5000})
        result = self.precheck(
            action="update", docname="CUST-0001",
            fields={"customer_name": "y"})
        self.assertIsNone(result.diff[0]["from"])

    def test_permlevel_field_allowed_with_explicit_access(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {}, permlevel_access={"write": {1}})
        outcome = self.execute(
            action="update", docname="CUST-0001",
            fields={"level_one": "value"}, expected_modified=doc.modified.isoformat())
        self.assertEqual(outcome.status, "succeeded")

    # -- protected fields -------------------------------------------------

    def test_every_protected_category_is_rejected_even_when_allowlisted(self):
        for fieldname, value in (
            ("status", "Active"),
            ("workflow_state", "Approved"),
            ("naming_series", "CUST-"),
            ("docstatus", 1),
            ("owner", "Administrator"),
            ("amended_from", "CUST-0000"),
            ("grand_total", 100),
            ("total_taxes_and_charges", 12),
            ("qty", 5),
            ("debit", 20),
        ):
            with self.subTest(fieldname=fieldname):
                # Fresh doc per case so a failed write cannot leak into the next.
                if self.frappe.documents.get(("Customer", "CUST-0001")):
                    self.frappe.documents.pop(("Customer", "CUST-0001"))
                doc = self.frappe.add_document("Customer", "CUST-0001", {})
                outcome = self.execute(
                    action="update", docname="CUST-0001",
                    fields={fieldname: value},
                    expected_modified=doc.modified.isoformat())
                self.assertEqual(
                    (outcome.status, outcome.code), ("denied", "protected_field"))

    def test_protected_by_doctype_map_covers_computed_fields(self):
        self.assertIn("grand_total", self.executor.PROTECTED_BY_DOCTYPE["Sales Invoice"])
        self.assertIn("total_taxes_and_charges",
                      self.executor.PROTECTED_BY_DOCTYPE["Sales Invoice"])
        self.assertIn("stock_value", self.executor.PROTECTED_BY_DOCTYPE["Stock Entry"])
        self.assertIn("debit", self.executor.PROTECTED_BY_DOCTYPE["GL Entry"])

    # -- allowlist and meta ----------------------------------------------

    def test_unlisted_field_is_denied(self):
        outcome = self.execute(fields={"customer_name": "A", "not_listed": "x"})
        self.assertEqual(outcome.code, "field_not_allowed")

    def test_unknown_field_is_denied(self):
        outcome = self.execute(
            fields={"does_not_exist": "x"},
            allowed_fields=ALLOWED | {"does_not_exist"})
        self.assertEqual(outcome.code, "unknown_field")

    def test_read_only_field_is_denied(self):
        outcome = self.execute(fields={"notes": "x"})
        self.assertEqual(outcome.code, "field_read_only")

    def test_set_only_once_field_is_denied_on_update(self):
        doc = self.frappe.add_document("Customer", "CUST-0001", {})
        outcome = self.execute(
            action="update", docname="CUST-0001", fields={"legal_name": "x"},
            expected_modified=doc.modified.isoformat())
        self.assertEqual(outcome.code, "field_set_only_once")

    def test_child_table_and_attachment_and_password_are_denied(self):
        for fieldname, code in (
            ("items", "child_table_not_supported"),
            ("attachments", "field_type_not_allowed"),
            ("secret", "field_type_not_allowed"),
        ):
            with self.subTest(fieldname=fieldname):
                outcome = self.execute(fields={fieldname: "x"})
                self.assertEqual(outcome.code, code)

    def test_nested_field_values_are_denied(self):
        outcome = self.execute(fields={"customer_name": {"nested": "x"}})
        self.assertEqual(outcome.code, "non_flat_field_value")

    # -- stale target -----------------------------------------------------

    def test_submitted_target_is_denied(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {}, docstatus=1)
        outcome = self.execute(
            action="update", docname="CUST-0001", fields={"customer_name": "New"},
            expected_modified=doc.modified.isoformat())
        self.assertEqual(outcome.code, "submitted_target")

    def test_stale_modified_is_denied_without_overwrite(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        outcome = self.execute(
            action="update", docname="CUST-0001", fields={"customer_name": "New"},
            expected_modified="2020-01-01T00:00:00+00:00")
        self.assertEqual((outcome.status, outcome.code), ("denied", "stale_target"))
        self.assertEqual(doc.get("customer_name"), "Old")
        self.assertEqual(doc.saves, 0)

    # -- uncertain outcomes ----------------------------------------------

    def test_uncertain_update_reconciles_from_read_back(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        expected = doc.modified.isoformat()
        doc.fail_save_after_apply = True
        outcome = self.execute(
            action="update", docname="CUST-0001", fields={"customer_name": "New"},
            expected_modified=expected)
        self.assertEqual(outcome.status, "succeeded")
        self.assertTrue(outcome.reconciled)
        self.assertEqual(doc.get("customer_name"), "New")

    def test_uncertain_update_without_confirmation_stays_uncertain(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        expected = doc.modified.isoformat()
        # Save fails after apply but read-back shows a different value.
        doc.fail_save_after_apply = True
        original_update = doc.update

        def bad_update(values):
            original_update(values)
            doc.set("customer_name", "SomethingElse")

        doc.update = bad_update
        outcome = self.execute(
            action="update", docname="CUST-0001", fields={"customer_name": "New"},
            expected_modified=expected)
        self.assertEqual((outcome.status, outcome.code), ("uncertain", "uncertain_outcome"))

    def test_create_uncertain_is_never_promoted(self):
        original_new_doc = self.frappe.new_doc

        def uncertain_new_doc(doctype, *args, **kwargs):
            doc = original_new_doc(doctype, *args, **kwargs)
            doc.fail_insert_after_apply = True
            return doc

        self.frappe.new_doc = uncertain_new_doc
        outcome = self.execute()
        self.assertEqual((outcome.status, outcome.code), ("uncertain", "uncertain_outcome"))

    def test_unknown_post_mutation_failure_is_uncertain_not_failed(self):
        original_new_doc = self.frappe.new_doc

        def broken_new_doc(doctype, *args, **kwargs):
            doc = original_new_doc(doctype, *args, **kwargs)
            doc.insert = mock.Mock(
                side_effect=RuntimeError("unexpected internal error"))
            return doc

        self.frappe.new_doc = broken_new_doc
        outcome = self.execute()
        self.assertEqual(
            (outcome.status, outcome.code), ("uncertain", "uncertain_outcome"))
        self.assertTrue(
            outcome.evidence["permission_recheck"]["permission_checked"])

    def test_unknown_post_save_failure_is_uncertain(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        expected = doc.modified.isoformat()
        doc.save = mock.Mock(side_effect=RuntimeError("unexpected internal error"))
        outcome = self.execute(
            action="update", docname="CUST-0001",
            fields={"customer_name": "New"}, expected_modified=expected)
        self.assertEqual(
            (outcome.status, outcome.code), ("uncertain", "uncertain_outcome"))

    def test_applied_then_validation_is_uncertain(self):
        original_new_doc = self.frappe.new_doc

        def invalid_new_doc(doctype, *args, **kwargs):
            doc = original_new_doc(doctype, *args, **kwargs)

            def insert_after_apply(*_args, **_kwargs):
                doc.inserted = True
                doc.name = "Customer-APPLIED"
                raise self.frappe.ValidationError("after_insert hook failed")

            doc.insert = insert_after_apply
            return doc

        self.frappe.new_doc = invalid_new_doc
        outcome = self.execute()
        self.assertEqual(
            (outcome.status, outcome.code), ("uncertain", "uncertain_outcome"))

    def test_applied_then_permission_error_is_uncertain(self):
        original_new_doc = self.frappe.new_doc

        def permission_new_doc(doctype, *args, **kwargs):
            doc = original_new_doc(doctype, *args, **kwargs)

            def insert_after_apply(*_args, **_kwargs):
                doc.inserted = True
                doc.name = "Customer-APPLIED"
                raise self.frappe.PermissionError("post-write permission")

            doc.insert = insert_after_apply
            return doc

        self.frappe.new_doc = permission_new_doc
        outcome = self.execute()
        self.assertEqual(
            (outcome.status, outcome.code), ("uncertain", "uncertain_outcome"))

    def test_controller_submitted_create_requires_rollback(self):
        original_new_doc = self.frappe.new_doc

        def submitted_new_doc(doctype, *args, **kwargs):
            doc = original_new_doc(doctype, *args, **kwargs)
            doc.insert = mock.Mock(side_effect=lambda *a, **k: (
                setattr(doc, "docstatus", 1) or doc))
            return doc

        self.frappe.new_doc = submitted_new_doc
        outcome = self.execute()
        self.assertEqual(
            (outcome.status, outcome.code),
            ("rollback_required", "docstatus_not_draft"))

    def test_controller_submitted_update_requires_rollback(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        expected = doc.modified.isoformat()

        def submit_on_save(*_args, **_kwargs):
            doc.set("customer_name", "New")
            doc.docstatus = 1
            return doc

        doc.save = submit_on_save
        outcome = self.execute(
            action="update", docname="CUST-0001",
            fields={"customer_name": "New"}, expected_modified=expected)
        self.assertEqual(
            (outcome.status, outcome.code),
            ("rollback_required", "docstatus_not_draft"))

    def test_submit_then_raise_create_requires_rollback(self):
        original_new_doc = self.frappe.new_doc

        def submitted_new_doc(doctype, *args, **kwargs):
            doc = original_new_doc(doctype, *args, **kwargs)

            def insert_then_raise(*_args, **_kwargs):
                doc.docstatus = 1
                raise self.frappe.ValidationError("after_insert failed")

            doc.insert = insert_then_raise
            return doc

        self.frappe.new_doc = submitted_new_doc
        outcome = self.execute()
        self.assertEqual(
            (outcome.status, outcome.code),
            ("rollback_required", "docstatus_not_draft"))

    def test_submit_then_raise_update_requires_rollback(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        expected = doc.modified.isoformat()

        def save_then_raise(*_args, **_kwargs):
            doc.set("customer_name", "New")
            doc.docstatus = 1
            raise self.frappe.ValidationError("on_update failed")

        doc.save = save_then_raise
        outcome = self.execute(
            action="update", docname="CUST-0001",
            fields={"customer_name": "New"}, expected_modified=expected)
        self.assertEqual(
            (outcome.status, outcome.code),
            ("rollback_required", "docstatus_not_draft"))

    def test_update_read_back_not_draft_requires_rollback(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        expected = doc.modified.isoformat()
        self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "New"}, docstatus=1)
        outcome = self.executor._post_mutation_outcome(
            "update", "Customer", "CUST-0001",
            {"customer_name": "New"}, expected,
            {"action": "update", "doctype": "Customer"},
            code="uncertain_outcome")
        self.assertEqual(
            (outcome.status, outcome.code),
            ("rollback_required", "docstatus_not_draft"))

    def test_applied_update_then_validation_reconciles(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        expected = doc.modified.isoformat()
        original_save = doc.save

        def save_then_validate(*args, **kwargs):
            doc.set("customer_name", "New")
            original_save(*args, **kwargs)
            raise self.frappe.ValidationError("on_update hook failed")

        doc.save = save_then_validate
        outcome = self.execute(
            action="update", docname="CUST-0001",
            fields={"customer_name": "New"}, expected_modified=expected)
        self.assertEqual(
            (outcome.status, outcome.code), ("succeeded", "reconciled"))
        self.assertTrue(outcome.reconciled)

    # -- control-plane guard ---------------------------------------------

    def test_control_helpers_refuse_a_business_target(self):
        from write_fakes import FakeDoc
        proposals = load_module(
            "erpnext_ai_copilot.proposals_probe", APP / "proposals.py",
            self.frappe, package=__import__("types").ModuleType("erpnext_ai_copilot"))
        business_doc = FakeDoc("Customer")
        with self.assertRaises(proposals.ProposalError) as ctx:
            proposals._control_insert("Customer", business_doc)
        self.assertEqual(ctx.exception.category, "forbidden_doctype_bypass")
        with self.assertRaises(proposals.ProposalError):
            proposals._control_save("Customer", business_doc)
        self.assertFalse(business_doc.inserted)

    def test_business_target_never_receives_ignore_permissions(self):
        # Every executor call site omits the flag; assert the source contract
        # mechanically so a future edit cannot reintroduce the bypass.
        source = (APP / "erpnext_write.py").read_text(encoding="utf-8")
        self.assertNotIn("ignore_permissions=True", source)
        self.assertNotIn("ignore_permissions=1", source)


if __name__ == "__main__":
    unittest.main()
