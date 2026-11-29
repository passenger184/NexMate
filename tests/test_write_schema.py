"""Structural contract for the Phase 1 write schema, controllers and patch.

DocType JSON is the deployed schema contract; these tests pin the fields,
defaults, unique/index flags, vocabularies, immutability guards and the
NULL-safe legacy backfill without touching a live site.
"""

import json
import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"
os.environ["NEXMATE_TEST_USER"] = "schema-user"
os.environ["NEXMATE_TEST_SITE"] = "schema-site"

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"
DOCTYPE_DIR = APP / "erpnext_ai_copilot" / "doctype"
sys.path.insert(0, str(Path(__file__).resolve().parent))

from write_fakes import FakeFrappe, load_module  # noqa: E402


def spec(name):
    return json.loads((DOCTYPE_DIR / name / f"{name}.json").read_text(encoding="utf-8"))


def fields_by_name(name):
    return {field["fieldname"]: field for field in spec(name)["fields"]}


class DocTypeSchemaTest(unittest.TestCase):
    def test_settings_write_fields(self):
        fields = fields_by_name("nexmate_settings")
        self.assertEqual(fields["enable_business_writes"]["fieldtype"], "Check")
        self.assertEqual(fields["enable_business_writes"]["default"], "0")
        self.assertEqual(fields["business_write_mode"]["fieldtype"], "Select")
        self.assertEqual(fields["business_write_mode"]["default"], "read_only")
        self.assertEqual(fields["business_write_mode"]["options"], "read_only\nask")
        self.assertEqual(fields["business_write_doctype_rules"]["fieldtype"], "Table")
        self.assertEqual(fields["business_write_doctype_rules"]["options"],
                         "NexMate Write DocType Rule")
        self.assertEqual(fields["business_write_field_rules"]["fieldtype"], "Table")
        self.assertEqual(fields["business_write_field_rules"]["options"],
                         "NexMate Write Field Rule")
        self.assertEqual(fields["max_write_fields"]["default"], "50")
        self.assertEqual(fields["max_write_bytes"]["default"], "65536")
        self.assertEqual(fields["business_write_ttl_minutes"]["default"], "15")
        self.assertEqual(fields["business_write_auto_approve_cap"]["default"], "0")
        # The environment and production flag are site config, never Settings.
        for forbidden in ("nexmate_write_environment", "write_environment",
                          "production_writes_approved", "nexmate_production_writes_approved"):
            self.assertNotIn(forbidden, fields)
        # No rows ship by default.
        self.assertEqual(spec("nexmate_settings").get("istable"), 0)

    def test_write_rule_child_tables(self):
        doctype_rule = spec("nexmate_write_doctype_rule")
        self.assertEqual(doctype_rule["istable"], 1)
        self.assertEqual(doctype_rule["permissions"], [])
        fields = fields_by_name("nexmate_write_doctype_rule")
        self.assertEqual(fields["target_doctype"]["fieldtype"], "Link")
        self.assertEqual(fields["target_doctype"]["options"], "DocType")
        self.assertEqual(fields["allow_create"]["default"], "0")
        self.assertEqual(fields["allow_update"]["default"], "0")
        self.assertEqual(fields["enabled"]["default"], "1")
        # Frappe cannot nest a child table inside a child table, so the field
        # rules are a direct child of Settings and keyed by target_doctype.
        self.assertNotIn("write_fields", fields)

        field_rule = spec("nexmate_write_field_rule")
        self.assertEqual(field_rule["istable"], 1)
        self.assertEqual(field_rule["permissions"], [])
        fields = fields_by_name("nexmate_write_field_rule")
        self.assertEqual(fields["target_doctype"]["fieldtype"], "Link")
        self.assertEqual(fields["target_doctype"]["options"], "DocType")
        self.assertEqual(fields["fieldname"]["fieldtype"], "Data")
        self.assertEqual(fields["allow_create"]["default"], "0")
        self.assertEqual(fields["allow_update"]["default"], "0")
        self.assertEqual(fields["enabled"]["default"], "1")

    def test_target_lock_schema(self):
        lock = spec("nexmate_write_target_lock")
        self.assertEqual(lock["autoname"], "field:target_lock_key")
        fields = fields_by_name("nexmate_write_target_lock")
        self.assertEqual(fields["target_lock_key"]["unique"], 1)
        for required in ("site", "target_doctype", "proposal_id", "actor", "expires_at"):
            self.assertEqual(fields[required]["reqd"], 1, required)
        self.assertEqual([row["role"] for row in lock["permissions"]], ["System Manager"])

    def test_proposal_schema(self):
        proposal = spec("nexmate_tool_proposal")
        fields = fields_by_name("nexmate_tool_proposal")
        for required in (
            "proposal_schema_version", "policy_version", "policy_snapshot_hash",
            # `doctype` is reserved on a Frappe Document, so the column is
            # `target_doctype`; the internal/API contract keeps `doctype`.
            "conversation_id", "target_doctype", "docname", "action", "field_payload",
            "field_diff", "validation_summary", "expected_modified",
            "expected_docstatus", "permission_summary", "decision",
            "decision_reason", "decided_at", "idempotency_key",
            "idempotency_scope", "target_lock_key", "approval_snapshot_hash",
            "result_docname", "result_docstatus", "result_modified",
            "repair_status", "repair_reason", "repaired_by", "repaired_at",
        ):
            self.assertIn(required, fields, required)
        self.assertNotIn("doctype", fields, "reserved Frappe Document attribute")
        self.assertEqual(fields["idempotency_scope"]["unique"], 1)
        self.assertEqual(fields["target_lock_key"]["search_index"], 1)
        self.assertEqual(fields["proposal_schema_version"]["default"], "1")
        self.assertEqual(fields["decision"]["options"], "\napprove\nedit\nreject")
        self.assertEqual(fields["action"]["options"], "\ncreate\nupdate")
        self.assertEqual(fields["repair_status"]["options"], "\npending\nrepaired\nfailed")
        statuses = fields["status"]["options"].split("\n")
        self.assertEqual(statuses[-1], "superseded")
        # Existing statuses are preserved in order.
        self.assertEqual(statuses[:3], ["pending", "approved", "rejected"])
        for existing in ("succeeded", "failed", "denied", "uncertain",
                         "reconciled", "audit_pending", "conflicting", "expired"):
            self.assertIn(existing, statuses)
        self.assertEqual(proposal["istable"], 0)

    def test_audit_schema(self):
        fields = fields_by_name("nexmate_audit_entry")
        for required in ("conversation_id", "schema_version", "approval_snapshot_hash",
                         "decision_reason", "result_docname", "result_docstatus",
                         "result_modified"):
            self.assertIn(required, fields, required)
        actions = fields["action"]["options"].split("\n")
        for prior in ("proposal_created", "approved", "rejected", "expired",
                      "execution_attempt", "succeeded", "failed", "denied",
                      "uncertain", "reconciled", "conflicting", "erpnext_read",
                      "doctype_schema"):
            self.assertIn(prior, actions)
        self.assertIn("superseded", actions)
        self.assertIn("audit_repaired", actions)
        self.assertEqual(actions[-2:], ["superseded", "audit_repaired"])


class ProposalControllerTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.controller = load_module(
            "erpnext_ai_copilot.proposal_controller",
            DOCTYPE_DIR / "nexmate_tool_proposal" / "nexmate_tool_proposal.py",
            self.frappe, package=types.ModuleType("erpnext_ai_copilot"))

        class Self:
            is_new = lambda _self: False

            def get(_self, key, default=None):
                return getattr(_self, key, default)

            def get_doc_before_save(_self):
                return _self.before

        self.make = Self

    def validate(self, before, **after):
        instance = self.make()
        instance.before = before
        for key, value in before.items():
            setattr(instance, key, value)
        for key, value in after.items():
            setattr(instance, key, value)
        self.controller.NexMateToolProposal.validate(instance)

    def test_business_field_change_is_refused(self):
        with self.assertRaises(Exception):
            self.validate({"status": "pending", "payload": "a", "decision": ""},
                          payload="b")

    def test_valid_transition_is_allowed(self):
        self.validate({"status": "pending", "payload": "a", "decision": "",
                       "repair_status": ""},
                      status="approved", decision="approve",
                      approver="schema-user",
                      decided_at="2026-11-29 12:00:00")

    def test_status_only_approval_is_refused(self):
        with self.assertRaises(Exception):
            self.validate({"status": "pending", "payload": "a", "decision": "",
                           "repair_status": ""},
                          status="approved")

    def test_transition_owned_lifecycle_fields_are_allowed(self):
        self.validate({"status": "pending", "payload": "a", "decision": "",
                       "decision_reason": "", "approver": "",
                       "repair_status": ""},
                      status="approved", decision="approve",
                      decision_reason="ok", approver="schema-user",
                      decided_at="2026-11-29 12:00:00")
        self.validate({"status": "executing", "payload": "a", "decision": "approve",
                       "result_docname": "", "result_docstatus": 0,
                       "executed_at": ""},
                      status="succeeded", result_docname="CUST-1",
                      result_docstatus=0, executed_at="2026-11-29 12:00:00")

    def test_result_cannot_be_written_outside_its_transition(self):
        with self.assertRaises(Exception):
            self.validate({"status": "pending", "payload": "a", "decision": "",
                           "result_docname": "", "repair_status": ""},
                          status="approved", result_docname="CUST-1")
        with self.assertRaises(Exception):
            self.validate({"status": "approved", "payload": "a", "decision": "approve",
                           "repair_status": ""},
                          status="executing", result_docname="CUST-1")

    def test_invalid_transition_is_refused(self):
        with self.assertRaises(Exception):
            self.validate({"status": "succeeded", "payload": "a", "decision": "",
                           "repair_status": ""},
                          status="pending")

    def test_terminal_decision_cannot_be_rewritten(self):
        with self.assertRaises(Exception):
            self.validate({"status": "succeeded", "payload": "a",
                           "decision": "approve", "repair_status": ""},
                          decision="reject")

    def test_audit_pending_repair_may_only_change_repair_metadata(self):
        self.validate({"status": "audit_pending", "payload": "a",
                       "decision": "approve", "repair_status": "pending"},
                      status="reconciled", repair_status="repaired")
        with self.assertRaises(Exception):
            self.validate({"status": "audit_pending", "payload": "a",
                           "decision": "approve", "repair_status": "pending"},
                          status="reconciled", repair_status="repaired",
                          decision="reject")

    def test_deletion_is_refused(self):
        with self.assertRaises(Exception):
            self.controller.NexMateToolProposal.on_trash(self.make())

    def test_direct_database_residual_risk_is_recorded(self):
        text = (DOCTYPE_DIR / "nexmate_tool_proposal" / "nexmate_tool_proposal.py").read_text()
        self.assertIn("direct database writes", text)
        self.assertIn("requires a separately approved change", text)


class LegacyPatchTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.patches_txt = (APP / "patches.txt").read_text()
        spec = importlib.util.spec_from_file_location(
            "retire_legacy_patch",
            APP / "patches" / "retire_legacy_business_write_proposals.py")
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"frappe": self.frappe}):
            spec.loader.exec_module(module)
        self.patch = module

    def test_patch_is_registered(self):
        self.assertIn(
            "erpnext_ai_copilot.patches.retire_legacy_business_write_proposals",
            self.patches_txt)

    def test_patch_aborts_on_duplicate_scopes(self):
        self.frappe.db.sql = mock.Mock(return_value=[
            {"idempotency_scope": "dup", "row_count": 2}])
        with self.assertRaises(RuntimeError) as ctx:
            self.patch.execute()
        self.assertIn("Duplicate non-NULL idempotency scopes", str(ctx.exception))
        self.assertIn("idempotency_scope", self.patch.DUPLICATE_SCOPE_QUERY)

    def test_patch_backfills_nulls_and_expires_legacy_rows(self):
        calls = []

        def sql(query, *args, **kwargs):
            calls.append((query, args))
            return []

        self.frappe.db.sql = sql
        self.patch.execute()
        self.assertTrue(any("SET idempotency_scope=NULL" in query for query, _ in calls))
        self.assertTrue(any("proposal_schema_version=0" in query for query, _ in calls))
        expired = [call for call in calls if "SET status='expired'" in call[0]]
        self.assertEqual(len(expired), 1)
        self.assertEqual(expired[0][1][0], (self.patch.LEGACY_REASON,))
        # The persisted column is target_doctype; `doctype` is reserved by
        # Frappe and does not exist on the table.
        self.assertTrue(any("target_doctype IS NULL" in query
                            for query, _ in calls))
        self.assertFalse(any("WHERE (doctype IS NULL" in query
                             for query, _ in calls))
        for query, _ in calls:
            self.assertNotIn("DELETE", query.upper())
            self.assertNotIn("DROP", query.upper())


if __name__ == "__main__":
    unittest.main()
