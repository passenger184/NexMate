"""Phase 1 normalized proposal lifecycle: snapshot, decisions, locks, repair.

The durable store is the explicit offline fallback (`NEXMATE_DURABLE_DIR`), so
the test exercises the real hashing, transition, lock and audit code without a
Frappe database.
"""

import datetime
import json
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"
os.environ["NEXMATE_TEST_USER"] = "test-user"
os.environ["NEXMATE_TEST_SITE"] = "test-site"

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"
sys_path_tests = str(Path(__file__).resolve().parent)
if sys_path_tests not in os.sys.path:
    os.sys.path.insert(0, sys_path_tests)

from write_fakes import (  # noqa: E402
    FakeDocTypeRule, FakeField, FakeFieldRule, FakeFrappe, FakeSettings,
    FakeSettingsPackage, load_module,
)


class ProposalTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nexmate-write-proposals-")
        os.environ["NEXMATE_DURABLE_DIR"] = self.tmp
        os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"
        os.environ["NEXMATE_TEST_USER"] = "test-user"
        os.environ["NEXMATE_TEST_SITE"] = "test-site"
        os.environ["NEXMATE_TEST_IS_MANAGER"] = "1"

        self.frappe = FakeFrappe()
        self.frappe.add_meta("Customer", [
            FakeField("customer_name"),
            FakeField("customer_type"),
            FakeField("status"),
            FakeField("grand_total", fieldtype="Currency"),
            FakeField("items", fieldtype="Table"),
        ])
        self.frappe.settings = FakeSettingsPackage.staging()
        self.frappe.conf = {"nexmate_write_environment": "staging"}

        package = types.ModuleType("erpnext_ai_copilot")
        self.limits = load_module(
            "erpnext_ai_copilot.policy_limits", APP / "policy_limits.py",
            self.frappe, package=package)
        self.audit = load_module(
            "erpnext_ai_copilot.audit", APP / "audit.py",
            self.frappe, package=package)
        self.write_policy = load_module(
            "erpnext_ai_copilot.write_policy", APP / "write_policy.py",
            self.frappe, package=package,
            siblings={"policy_limits": self.limits})
        self.erpnext_write = load_module(
            "erpnext_ai_copilot.erpnext_write", APP / "erpnext_write.py",
            self.frappe, package=package)
        self.proposals = load_module(
            "erpnext_ai_copilot.proposals", APP / "proposals.py",
            self.frappe, package=package,
            siblings={
                "audit": self.audit,
                "write_policy": self.write_policy,
                "erpnext_write": self.erpnext_write,
            })
        self.proposals.frappe = self.frappe
        self.proposals.HAS_FRAPPE = True
        # Keep the fake package registered: production code imports siblings
        # lazily (`from . import erpnext_write, write_policy`).
        modules = {
            "frappe": self.frappe,
            "frappe.model": self.frappe.model,
            "frappe.model.document": self.frappe.model.document,
            "erpnext_ai_copilot": package,
            "erpnext_ai_copilot.audit": self.audit,
            "erpnext_ai_copilot.policy_limits": self.limits,
            "erpnext_ai_copilot.write_policy": self.write_policy,
            "erpnext_ai_copilot.erpnext_write": self.erpnext_write,
            "erpnext_ai_copilot.proposals": self.proposals,
        }
        self.modules_patch = mock.patch.dict("sys.modules", modules)
        self.modules_patch.start()
        self.addCleanup(self.modules_patch.stop)

    def tearDown(self):
        self.proposals.clear_fallback()
        self.audit.clear_fallback()
        shutil.rmtree(self.tmp, ignore_errors=True)
        os.environ.pop("NEXMATE_DURABLE_DIR", None)
        os.environ.pop("NEXMATE_TEST_IS_MANAGER", None)

    # -- helpers ---------------------------------------------------------

    def create(self, **overrides):
        request = {
            "action": "create", "doctype": "Customer",
            "fields": {"customer_name": "Acme"}, "reason": "Create the customer",
            "actor": "test-user", "site": "test-site",
        }
        request.update(overrides)
        return self.proposals.create_write_proposal(**request)

    def approved(self, **overrides):
        record = self.create(**overrides)
        self.proposals.decide_write_proposal(
            record["name"], "approve", "looks right", actor="test-user", site="test-site")
        return record

    def execute(self, name, **kwargs):
        return self.proposals.execute_write_proposal(
            name, actor="test-user", site="test-site", **kwargs)

    def stored(self, record):
        return self.proposals._read_fallback(record["name"])

    def succeeded(self, docname="CUST-0001", reconciled=False):
        return self.erpnext_write.WriteOutcome(
            "succeeded", docname=docname, docstatus=0,
            modified="2026-11-29T12:01:00+00:00", reconciled=reconciled)

    # -- creation and hashing -------------------------------------------

    def test_create_records_normalized_contract(self):
        record = self.create(conversation_id="NM-00001")
        self.assertEqual(record["operation"], "business_write")
        self.assertEqual(record["proposal_schema_version"], 1)
        self.assertEqual(record["policy_version"], self.write_policy.POLICY_VERSION)
        self.assertEqual(len(record["policy_snapshot_hash"]), 64)
        self.assertEqual(len(record["approval_snapshot_hash"]), 64)
        self.assertEqual(len(record["payload_hash"]), 64)
        self.assertEqual(record["status"], "pending")
        self.assertEqual(record["action"], "create")
        self.assertEqual(record["doctype"], "Customer")
        self.assertEqual(record["docname"], "")
        self.assertEqual(json.loads(record["field_payload"]), {"customer_name": "Acme"})
        self.assertEqual(json.loads(record["field_diff"]), [])
        self.assertEqual(json.loads(record["validation_summary"])["draft_only"], True)
        self.assertIn("permission_checked",
                      json.loads(record["permission_summary"]))
        self.assertEqual(record["conversation_id"], "NM-00001")
        self.assertTrue(record["target_lock_key"])
        self.assertTrue(record["idempotency_scope"])
        self.assertTrue(record["expiry"])

    def test_update_records_expected_version_and_diff(self):
        doc = self.frappe.add_document(
            "Customer", "CUST-0001", {"customer_name": "Old"})
        record = self.create(
            action="update", docname="CUST-0001",
            fields={"customer_name": "New"})
        self.assertEqual(record["expected_modified"], doc.modified.isoformat())
        self.assertEqual(record["expected_docstatus"], 0)
        diff = json.loads(record["field_diff"])
        self.assertEqual(diff, [{"fieldname": "customer_name", "from": "Old", "to": "New"}])

    def test_create_requires_explicit_docname_shape(self):
        with self.assertRaises(self.proposals.ProposalError):
            self.create(action="create", docname="CUST-1")
        with self.assertRaises(self.proposals.ProposalError):
            self.create(action="update", docname="")

    def test_create_is_refused_when_policy_denies(self):
        self.frappe.conf = {}
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.create()
        self.assertEqual(ctx.exception.category, "write_denied")
        self.assertEqual(ctx.exception.detail, "production_write_denied")

    def test_create_is_refused_for_protected_or_unlisted_fields(self):
        for fieldname in ("status", "grand_total", "items", "not_listed"):
            with self.subTest(fieldname=fieldname):
                with self.assertRaises(self.proposals.ProposalError) as ctx:
                    self.create(fields={fieldname: "x"})
                self.assertEqual(ctx.exception.category, "write_denied")

    def test_canonical_hash_is_key_order_independent(self):
        one = self.proposals.canonical_write_payload(
            action="create", doctype="Customer", docname="",
            fields={"customer_name": "Acme", "customer_type": "Company"},
            reason="r", expected_modified="", expected_docstatus=0,
            conversation_id="", policy_version="v")
        two = self.proposals.canonical_write_payload(
            action="create", doctype="Customer", docname="",
            fields={"customer_type": "Company", "customer_name": "Acme"},
            reason="r", expected_modified="", expected_docstatus=0,
            conversation_id="", policy_version="v")
        self.assertEqual(
            self.proposals.write_payload_hash(one),
            self.proposals.write_payload_hash(two))
        changed = dict(one, reason="different")
        self.assertNotEqual(
            self.proposals.write_payload_hash(one),
            self.proposals.write_payload_hash(changed))

    def test_canonical_payload_key_set_is_pinned(self):
        canonical = self.proposals.canonical_write_payload(
            action="update", doctype="Customer", docname="CUST-1",
            fields={"customer_name": "Acme"}, reason="r",
            expected_modified="2026-11-29T12:00:00+00:00", expected_docstatus=0,
            conversation_id="NM-1", policy_version="v")
        self.assertEqual(set(canonical), {
            "schema_version", "policy_version", "operation", "action", "doctype",
            "docname", "fields", "reason", "expected_modified",
            "expected_docstatus", "conversation_id",
        })
        self.assertEqual(canonical["schema_version"], 1)
        self.assertEqual(canonical["operation"], "business_write")
        self.assertEqual(canonical["docname"], "CUST-1")

    def test_approval_snapshot_binds_policy_and_summaries(self):
        base = dict(payload_hash="a" * 64, policy_version="v",
                    policy_snapshot_hash="b" * 64,
                    permission_summary={"permission_checked": True},
                    validation_summary={"field_count": 1})
        one = self.proposals.approval_snapshot_hash(**base)
        self.assertEqual(one, self.proposals.approval_snapshot_hash(**base))
        for key, value in (
            ("payload_hash", "c" * 64),
            ("policy_version", "other"),
            ("policy_snapshot_hash", "d" * 64),
            ("permission_summary", {"permission_checked": False}),
            ("validation_summary", {"field_count": 2}),
        ):
            with self.subTest(key=key):
                changed = dict(base)
                changed[key] = value
                self.assertNotEqual(one, self.proposals.approval_snapshot_hash(**changed))

    # -- idempotency -----------------------------------------------------

    def test_replay_fails_closed_when_policy_is_unavailable(self):
        record = self.create()
        with mock.patch(
                "erpnext_ai_copilot.write_policy.load_policy",
                return_value=None):
            with self.assertRaises(self.proposals.ConflictingProposal):
                self.create()
        self.assertEqual(record["status"], "pending")

    def test_terminal_replay_does_not_resurrect_a_decision(self):
        record = self.create()
        self.proposals.decide_write_proposal(
            record["name"], "reject", "no", actor="test-user",
            site="test-site")
        with self.assertRaises(self.proposals.ConflictingProposal):
            self.create()

    def test_idempotent_replay_returns_the_existing_proposal(self):
        one = self.create(idempotency_key="key-1", conversation_id="NM-1")
        two = self.create(idempotency_key="key-1", conversation_id="NM-1")
        self.assertEqual(one["name"], two["name"])
        self.assertTrue(two.get("idempotent_replay"))

    def test_same_key_different_payload_conflicts(self):
        self.create(idempotency_key="key-2")
        with self.assertRaises(self.proposals.ConflictingProposal):
            self.create(idempotency_key="key-2", fields={"customer_name": "Other"})

    def test_update_retry_after_success_returns_the_existing_proposal(self):
        doc = self.frappe.add_document("Customer", "CUST-RETRY", {"customer_name": "Old"})
        record = self.create(
            action="update", docname="CUST-RETRY",
            fields={"customer_name": "New"}, idempotency_key="retry-update")
        self.proposals.decide_write_proposal(
            record["name"], "approve", None, actor="test-user", site="test-site")
        self.execute(record["name"], executor=lambda _record: self.succeeded(
            docname="CUST-RETRY"))
        # The successful write moves the target version; the caller's retry
        # must still resolve to the same proposal, not a conflict.
        doc.modified = doc.modified + __import__("datetime").timedelta(seconds=5)
        replay = self.create(
            action="update", docname="CUST-RETRY",
            fields={"customer_name": "New"}, idempotency_key="retry-update")
        self.assertEqual(replay["name"], record["name"])
        self.assertTrue(replay.get("idempotent_replay"))
        self.assertEqual(replay["status"], "succeeded")

    def test_same_key_different_target_conflicts(self):
        self.create(idempotency_key="key-3")
        self.frappe.add_document("Customer", "CUST-9", {"customer_name": "Old"})
        with self.assertRaises(self.proposals.ConflictingProposal):
            self.create(idempotency_key="key-3", action="update",
                        docname="CUST-9", fields={"customer_name": "New"})

    # -- decisions -------------------------------------------------------

    def test_approve_is_one_shot_and_projection_is_exact(self):
        record = self.approved()
        stored = self.stored(record)
        self.assertEqual(stored["status"], "approved")
        self.assertEqual(stored["decision"], "approve")
        self.assertTrue(stored["decided_at"])
        projection = self.proposals.write_proposal_projection(stored)
        self.assertEqual(set(projection), {
            "proposal_id", "conversation_id", "schema_version", "policy_version",
            "status", "action", "doctype", "docname", "reason", "expires_at",
            "preview", "decision", "decision_reason", "can_decide", "can_execute",
        })
        self.assertEqual(set(projection["preview"]), {"fields", "diff", "validation"})
        self.assertFalse(projection["can_decide"])
        self.assertTrue(projection["can_execute"])
        # Replay returns the recorded decision, not a second transition.
        again = self.proposals.decide_write_proposal(
            record["name"], "approve", None, actor="test-user", site="test-site")
        self.assertEqual(again["status"], "approved")
        with self.assertRaises(self.proposals.ProposalError):
            self.proposals.decide_write_proposal(
                record["name"], "reject", None, actor="test-user", site="test-site")

    def test_edit_supersedes_and_never_mutates_the_payload(self):
        record = self.create()
        before = self.stored(record)
        self.proposals.decide_write_proposal(
            record["name"], "edit", "change the territory", actor="test-user", site="test-site")
        after = self.stored(record)
        self.assertEqual(after["status"], "superseded")
        self.assertEqual(after["decision"], "edit")
        self.assertEqual(after["field_payload"], before["field_payload"])
        self.assertEqual(after["payload_hash"], before["payload_hash"])
        self.assertEqual(after["approval_snapshot_hash"], before["approval_snapshot_hash"])
        projection = self.proposals.write_proposal_projection(after)
        self.assertFalse(projection["can_execute"])
        self.assertEqual(projection["decision_reason"], "change the territory")

    def test_reject_records_feedback_without_execution(self):
        record = self.create()
        self.proposals.decide_write_proposal(
            record["name"], "reject", "wrong customer", actor="test-user", site="test-site")
        stored = self.stored(record)
        self.assertEqual(stored["status"], "rejected")
        projection = self.proposals.write_proposal_projection(stored)
        self.assertEqual(projection["decision_reason"], "wrong customer")
        self.assertFalse(projection["can_execute"])
        with self.assertRaises(self.proposals.ProposalError):
            self.execute(record["name"])

    def test_invalid_decision_and_reason_bounds(self):
        record = self.create()
        with self.assertRaises(self.proposals.ProposalError):
            self.proposals.decide_write_proposal(
                record["name"], "always", None, actor="test-user", site="test-site")
        with self.assertRaises(self.proposals.ProposalError):
            self.proposals.decide_write_proposal(
                record["name"], "reject", "x" * 501, actor="test-user", site="test-site")
        with self.assertRaises(self.proposals.ProposalError):
            self.proposals.decide_write_proposal(
                record["name"], "reject", "bad\x00reason", actor="test-user", site="test-site")

    def test_owner_and_site_binding(self):
        record = self.create()
        with self.assertRaises(self.proposals.NotOwnedProposal):
            self.proposals.get_write_proposal(record["name"], actor="attacker", site="test-site")
        with self.assertRaises(self.proposals.NotOwnedProposal):
            self.proposals.get_write_proposal(record["name"], actor="test-user", site="other-site")
        with self.assertRaises(self.proposals.NotOwnedProposal):
            self.proposals.decide_write_proposal(
                record["name"], "approve", None, actor="attacker", site="test-site")

    # -- expiry and integrity -------------------------------------------

    def test_get_is_read_only_and_expiry_is_enforced_on_decision(self):
        record = self.create()
        data = self.proposals._read_fallback(record["name"])
        data["expiry_ts"] = 1.0
        self.proposals._write_fallback(record["name"], data)

        loaded = self.proposals.get_write_proposal(
            record["name"], actor="test-user", site="test-site")
        self.assertEqual(loaded["status"], "pending")
        self.assertEqual(self.stored(record)["status"], "pending")
        actions = {entry["action"] for entry in self.audit.query_by_correlation(
            record["correlation"], actor="test-user", site="test-site")}
        self.assertNotIn("expired", actions)

        with self.assertRaises(self.proposals.ExpiredProposal):
            self.proposals.decide_write_proposal(
                record["name"], "approve", None,
                actor="test-user", site="test-site")
        self.assertEqual(self.stored(record)["status"], "expired")

    def test_tampered_field_payload_is_refused(self):
        record = self.create()
        data = self.proposals._read_fallback(record["name"])
        data["field_payload"] = json.dumps({"customer_name": "Attacker"})
        self.proposals._write_fallback(record["name"], data)
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.proposals.get_write_proposal(
                record["name"], actor="test-user", site="test-site")
        self.assertEqual(ctx.exception.category, "payload_changed")

    def test_tampered_snapshot_hash_is_refused(self):
        record = self.create()
        data = self.proposals._read_fallback(record["name"])
        data["approval_snapshot_hash"] = "f" * 64
        self.proposals._write_fallback(record["name"], data)
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.proposals.get_write_proposal(
                record["name"], actor="test-user", site="test-site")
        self.assertEqual(ctx.exception.category, "payload_changed")

    def test_frappe_persistence_branch_round_trips(self):
        """The DocType branch persists and reloads the same normalized record."""
        with mock.patch.dict(os.environ, {"NEXMATE_DURABLE_FALLBACK": "0"}):
            record = self.create(conversation_id="NM-00042")
            loaded = self.proposals.get_write_proposal(
                record["name"], actor="test-user", site="test-site")
            self.assertEqual(loaded["proposal_schema_version"], 1)
            self.assertEqual(loaded["field_payload"], record["field_payload"])
            self.assertEqual(loaded["approval_snapshot_hash"],
                             record["approval_snapshot_hash"])
            decided = self.proposals.decide_write_proposal(
                record["name"], "approve", None,
                actor="test-user", site="test-site")
            self.assertEqual(decided["status"], "approved")
            reloaded = self.proposals.get_write_proposal(
                record["name"], actor="test-user", site="test-site")
            self.assertEqual(reloaded["status"], "approved")
            self.assertEqual(reloaded["decision"], "approve")

    def test_legacy_m5_business_write_is_not_executable_here(self):
        # R4: the legacy entry point no longer creates business-write rows, so
        # seed a pre-existing M5 row directly and prove it is unsupported here.
        legacy_id = "NMTP-LEGACY-M5"
        self.proposals._write_fallback(legacy_id, {
            "name": legacy_id,
            "proposal_id": legacy_id,
            "actor": "test-user",
            "site": "test-site",
            "operation": "business_write",
            "status": "pending",
            "correlation": "NM-LEGACY",
            "target": "Customer:Legacy",
            "payload": '{"action":"create","doctype":"Customer"}',
            "payload_hash": "0" * 64,
            "expiry_ts": 2 ** 40,
            "preconditions": {},
        })
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.proposals.get_write_proposal(
                legacy_id, actor="test-user", site="test-site")
        self.assertEqual(ctx.exception.category, "unsupported_proposal")
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.execute(legacy_id)
        self.assertEqual(ctx.exception.category, "unsupported_proposal")

    # -- list projection -------------------------------------------------

    def test_list_fallback_filters_statuses_and_keeps_newest(self):
        for name, status, expiry, actor in (
                ("NMTP-OLD", "pending", 100.0, "test-user"),
                ("NMTP-NEW", "pending", 300.0, "test-user"),
                ("NMTP-REJECTED", "rejected", 400.0, "test-user"),
                ("NMTP-OTHER", "pending", 500.0, "other-user")):
            self.proposals._write_fallback(name, {
                "name": name, "actor": actor, "site": "test-site",
                "operation": "business_write",
                "proposal_schema_version": 1, "status": status,
                "expiry_ts": expiry,
            })
        rows = self.proposals.list_proposals(
            actor="test-user", site="test-site",
            statuses=["pending"], limit=1)
        self.assertEqual([row["name"] for row in rows], ["NMTP-NEW"])

    def test_list_frappe_query_applies_statuses_order_and_limit(self):
        with mock.patch.dict(os.environ, {"NEXMATE_DURABLE_FALLBACK": "0"}):
            self.frappe.get_all = mock.Mock(return_value=[])
            rows = self.proposals.list_proposals(
                actor="test-user", site="test-site",
                statuses=("pending", "approved"), limit=50)
        self.assertEqual(rows, [])
        self.frappe.get_all.assert_called_once_with(
            self.proposals.TOOL_PROPOSAL_DOCTYPE,
            filters={
                "actor": "test-user",
                "site": "test-site",
                "status": ["in", ["pending", "approved"]],
            },
            fields=["name"],
            order_by="expiry desc",
            limit_page_length=50,
        )

    def test_list_frappe_failure_is_logged_and_raised(self):
        with mock.patch.dict(os.environ, {"NEXMATE_DURABLE_FALLBACK": "0"}):
            self.frappe.get_all = mock.Mock(
                side_effect=RuntimeError("database unavailable"))
            with self.assertLogs("nexmate.proposals", level="ERROR") as logs:
                with self.assertRaises(RuntimeError):
                    self.proposals.list_proposals(
                        actor="test-user", site="test-site",
                        statuses=["pending"], limit=50)
        self.assertIn("proposal_list_query_failed", logs.output[0])

    # -- execution -------------------------------------------------------

    def test_execute_records_result_releases_lock_and_audits(self):
        record = self.approved()
        calls = []

        def executor(_record):
            calls.append(_record["name"])
            return self.succeeded()

        outcome = self.execute(record["name"], executor=executor)
        self.assertEqual(outcome["status"], "succeeded")
        self.assertEqual(outcome["result"]["docname"], "CUST-0001")
        stored = self.stored(record)
        self.assertEqual(stored["status"], "succeeded")
        self.assertEqual(stored["result_docname"], "CUST-0001")
        self.assertEqual(calls, [record["name"]])
        self.assertFalse(self.proposals._lock_path(
            stored["target_lock_key"]).exists())
        entries = self.audit.query_by_correlation(
            stored["correlation"], actor="test-user", site="test-site")
        self.assertIn("execution_attempt", {entry["action"] for entry in entries})
        self.assertIn("succeeded", {entry["action"] for entry in entries})

    def test_execute_replay_returns_result_without_second_write(self):
        record = self.approved()
        calls = []

        def executor(_record):
            calls.append(1)
            return self.succeeded()

        self.execute(record["name"], executor=executor)
        replay = self.execute(record["name"], executor=executor)
        self.assertEqual(replay["status"], "succeeded")
        self.assertEqual(len(calls), 1)

    def test_execute_reconciled_update_is_reported_as_succeeded(self):
        self.frappe.add_document("Customer", "CUST-1", {"customer_name": "Old"})
        record = self.create(action="update", docname="CUST-1",
                             fields={"customer_name": "New"})
        self.proposals.decide_write_proposal(
            record["name"], "approve", None, actor="test-user", site="test-site")
        outcome = self.execute(
            record["name"], executor=lambda _record: self.succeeded(
                docname="CUST-1", reconciled=True))
        self.assertEqual(outcome["status"], "succeeded")
        self.assertEqual(self.stored(record)["status"], "reconciled")

    def test_execute_uncertain_create_stays_uncertain_and_blocks_retry(self):
        record = self.approved()
        outcome_module = self.erpnext_write.WriteOutcome
        outcome = self.execute(
            record["name"],
            executor=lambda _record: outcome_module("uncertain", "uncertain_outcome"))
        self.assertEqual(outcome["status"], "uncertain")
        stored = self.stored(record)
        self.assertEqual(stored["status"], "uncertain")
        self.assertFalse(stored["result_docname"])
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.execute(record["name"], executor=lambda _record: self.succeeded())
        self.assertEqual(ctx.exception.category, "uncertain_outcome")

    def test_uncertain_write_blocks_replay_until_reconciled(self):
        """P3-3/U7: an unknown outcome cannot be replayed into a new proposal.

        The persistent idempotency scope resolves the retry to the same row
        while it is uncertain (refused as terminal), and reconciliation with
        read-back makes the replay return that row without executing again.
        """
        record = self.approved()
        self.execute(
            record["name"],
            executor=lambda _record: self.erpnext_write.WriteOutcome(
                "uncertain", "uncertain_outcome"))
        with self.assertRaises(self.proposals.ConflictingProposal):
            self.create()
        reconciled = self.proposals.reconcile_proposal(
            record["name"], outcome="succeeded",
            read_back_fn=lambda _proposal: (True, {"exists": True}))
        self.assertEqual(reconciled["status"], "reconciled")
        replay = self.create()
        self.assertEqual(replay["name"], record["name"])
        self.assertTrue(replay.get("idempotent_replay"))
        calls = []
        again = self.execute(
            record["name"],
            executor=lambda _record: calls.append(1) or self.succeeded())
        self.assertEqual(again["status"], "succeeded")
        self.assertEqual(calls, [])

    def test_stale_lock_is_reclaimed_and_released_by_repair(self):
        record = self.approved(fields={"customer_name": "Stale"})
        stored = self.stored(record)
        lock_path = self.proposals._lock_path(stored["target_lock_key"])
        lock_path.write_text(json.dumps({
            "target_lock_key": stored["target_lock_key"],
            "site": "test-site",
            "target_doctype": "Customer",
            "target_docname": "",
            "proposal_id": "NMTP-OLD",
            "actor": "test-user",
            "expires_at": "2020-01-01T00:00:00+00:00",
        }), encoding="utf-8")
        outcome = self.execute(
            record["name"], executor=lambda _record: self.succeeded())
        self.assertEqual(outcome["status"], "succeeded")
        self.assertFalse(lock_path.exists())

        # A repaired terminal record also releases its lock.
        uncertain = self.approved(fields={"customer_name": "Uncertain"})
        real_record_audit = self.audit.record_audit

        def fail_result_audit(**kwargs):
            if kwargs.get("action") == "uncertain":
                raise RuntimeError("audit store down")
            return real_record_audit(**kwargs)

        with mock.patch.object(self.audit, "record_audit", side_effect=fail_result_audit):
            with self.assertRaises(self.proposals.ProposalError):
                self.execute(
                    uncertain["name"],
                    executor=lambda _record: self.erpnext_write.WriteOutcome(
                        "uncertain", "uncertain_outcome"))
        pending = self.stored(uncertain)
        self.assertEqual(pending["status"], "audit_pending")
        lock_path = self.proposals._lock_path(pending["target_lock_key"])
        self.assertTrue(lock_path.exists())
        self.proposals.repair_audit_pending(
            uncertain["name"], actor="test-user", site="test-site")
        self.assertFalse(lock_path.exists())

    def test_attempt_audit_failure_rolls_back_before_any_write(self):
        record = self.approved()
        calls = []
        real_record_audit = self.audit.record_audit

        def fail_attempt_audit(**kwargs):
            if kwargs.get("action") == "execution_attempt":
                raise RuntimeError("audit store down")
            return real_record_audit(**kwargs)

        with mock.patch.object(self.audit, "record_audit", side_effect=fail_attempt_audit):
            with self.assertRaises(self.proposals.ProposalError) as ctx:
                self.execute(
                    record["name"],
                    executor=lambda _record: calls.append(1) or self.succeeded())
        self.assertEqual(ctx.exception.category, "audit_unavailable")
        self.assertEqual(calls, [])
        self.assertEqual(self.stored(record)["status"], "approved")

    def test_target_lock_prevents_a_second_active_execution(self):
        record_one = self.approved()
        record_two = self.approved(fields={"customer_name": "Beta"})
        one = self.stored(record_one)
        two = self.stored(record_two)
        self.proposals._acquire_target_lock(one)
        try:
            outcome = self.execute(
                record_two["name"], executor=lambda _record: self.succeeded())
            self.assertEqual(outcome["status"], "denied")
            self.assertEqual(self.stored(record_two)["status"], "conflicting")
        finally:
            self.proposals._release_target_lock(one)

    def test_policy_change_after_approval_denies_execution(self):
        record = self.approved()
        # A changed policy snapshot invalidates the approval.
        self.frappe.settings = FakeSettingsPackage.staging(mode="ask", max_write_fields=60)
        outcome = self.execute(
            record["name"], executor=lambda _record: self.succeeded())
        self.assertEqual(outcome["status"], "denied")
        self.assertEqual(self.stored(record)["status"], "denied")
        entries = self.audit.query_by_correlation(
            self.stored(record)["correlation"], actor="test-user", site="test-site")
        attempted = [e for e in entries if e["action"] == "execution_attempt"]
        self.assertEqual(attempted, [])

    def test_production_gate_denies_execution_even_with_approval(self):
        record = self.approved()
        self.frappe.conf = {
            "nexmate_write_environment": "production",
            "nexmate_production_writes_approved": True,
        }
        outcome = self.execute(
            record["name"], executor=lambda _record: self.succeeded())
        self.assertEqual(outcome["status"], "denied")
        self.assertEqual(self.stored(record)["status"], "denied")
        entries = self.audit.query_by_correlation(
            self.stored(record)["correlation"], actor="test-user", site="test-site")
        self.assertIn("denied", {entry["action"] for entry in entries})

    def test_unapproved_and_expired_proposals_do_not_execute(self):
        record = self.create()
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.execute(record["name"], executor=lambda _record: self.succeeded())
        self.assertEqual(ctx.exception.category, "not_approved")

        approved = self.approved()
        data = self.proposals._read_fallback(approved["name"])
        data["expiry_ts"] = 1.0
        self.proposals._write_fallback(approved["name"], data)
        with self.assertRaises(self.proposals.ExpiredProposal):
            self.execute(approved["name"], executor=lambda _record: self.succeeded())

    # -- audit-pending repair -------------------------------------------

    def test_result_audit_failure_marks_audit_pending_and_repairs(self):
        record = self.approved()
        real_record_audit = self.audit.record_audit

        def fail_result_audit(**kwargs):
            if kwargs.get("action") == "succeeded":
                raise RuntimeError("audit store down")
            return real_record_audit(**kwargs)

        with mock.patch.object(self.audit, "record_audit", side_effect=fail_result_audit):
            with self.assertRaises(self.proposals.ProposalError) as ctx:
                self.execute(record["name"], executor=lambda _record: self.succeeded())
            self.assertEqual(ctx.exception.category, "audit_pending")
        pending = self.stored(record)
        self.assertEqual(pending["status"], "audit_pending")
        self.assertEqual(pending["repair_status"], "pending")
        business_before = {
            key: pending[key] for key in (
                "field_payload", "payload_hash", "approval_snapshot_hash",
                "target", "action", "doctype", "docname", "decision")
        }

        repaired = self.proposals.repair_audit_pending(
            record["name"], actor="test-user", site="test-site")
        self.assertEqual(repaired["status"], "reconciled")
        self.assertEqual(repaired["repair_status"], "repaired")
        self.assertEqual(repaired["repaired_by"], "test-user")
        for key, value in business_before.items():
            self.assertEqual(repaired[key], value)
        entries = self.audit.query_by_correlation(
            repaired["correlation"], actor="test-user", site="test-site")
        self.assertIn("audit_repaired", {entry["action"] for entry in entries})
        # Idempotent: a second repair returns the same repaired record.
        again = self.proposals.repair_audit_pending(
            record["name"], actor="test-user", site="test-site")
        self.assertEqual(again["repair_status"], "repaired")

    def test_repair_requires_system_manager(self):
        record = self.create()
        data = self.proposals._read_fallback(record["name"])
        data["status"] = "audit_pending"
        data["repair_status"] = "pending"
        self.proposals._write_fallback(record["name"], data)
        self.frappe.roles = {"test-user": ["Employee"]}
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.proposals.repair_audit_pending(
                record["name"], actor="test-user", site="test-site")
        self.assertEqual(ctx.exception.category, "not_authorized")
        self.assertEqual(self.stored(record)["status"], "audit_pending")

    # -- DocType controller guards --------------------------------------

    def test_controller_immutability_helpers(self):
        controller = load_module(
            "erpnext_ai_copilot.proposals_controller",
            APP / "erpnext_ai_copilot" / "doctype" / "nexmate_tool_proposal"
            / "nexmate_tool_proposal.py",
            self.frappe, package=types.ModuleType("erpnext_ai_copilot"))
        self.assertEqual(
            controller.immutable_field_changes({"payload": "a"}, {"payload": "b"}),
            ["payload"])
        self.assertEqual(
            controller.immutable_field_changes({"payload": "a"}, {"payload": "a"}), [])
        self.assertTrue(controller.transition_allowed("pending", "approved"))
        self.assertTrue(controller.transition_allowed("executing", "audit_pending"))
        self.assertTrue(controller.transition_allowed("approved", "superseded"))
        self.assertTrue(controller.transition_allowed("approved", "conflicting"))
        self.assertEqual(
            controller.disallowed_lifecycle_changes(
                "approved", "superseded", ["decision", "decided_at"]), [])
        self.assertFalse(controller.transition_allowed("succeeded", "pending"))
        self.assertFalse(controller.transition_allowed("rejected", "approved"))
        # After a terminal state, only status + repair metadata may differ.
        changed = controller.terminal_field_changes(
            {"status": "succeeded", "decision": "approve",
             "result_docname": "CUST-1", "repair_status": ""},
            {"status": "reconciled", "decision": "reject",
             "result_docname": "CUST-2", "repair_status": "repaired"})
        self.assertIn("decision", changed)
        self.assertIn("result_docname", changed)
        self.assertNotIn("status", changed)
        self.assertNotIn("repair_status", changed)

    # -- judge-blocker regressions --------------------------------------

    def test_frappe_datetime_expected_modified_round_trips(self):
        with mock.patch.dict(os.environ, {"NEXMATE_DURABLE_FALLBACK": "0"}):
            doc = self.frappe.add_document(
                "Customer", "CUST-1", {"customer_name": "Old"})
            record = self.create(
                action="update", docname="CUST-1",
                fields={"customer_name": "New"})
            stored = self.frappe.documents[
                ("NexMate Tool Proposal", record["name"])]
            parsed = datetime.datetime.fromisoformat(
                record["expected_modified"].replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(
                    datetime.timezone.utc).replace(tzinfo=None)
            stored.set("expected_modified", parsed)
            loaded = self.proposals.get_write_proposal(
                record["name"], actor="test-user", site="test-site")
            self.assertEqual(
                loaded["expected_modified"], record["expected_modified"])

    def test_lock_failure_blocks_decision_and_execution(self):
        with mock.patch.dict(os.environ, {"NEXMATE_DURABLE_FALLBACK": "0"}):
            record = self.create()
            original_sql = self.frappe.db.sql
            self.frappe.db.sql = mock.Mock(
                side_effect=RuntimeError("row lock unavailable"))
            with self.assertRaises(self.proposals.ProposalError) as ctx:
                self.proposals.decide_write_proposal(
                    record["name"], "approve", None,
                    actor="test-user", site="test-site")
            self.assertEqual(ctx.exception.category, "lock_unavailable")
            self.frappe.db.sql = original_sql

            approved = self.proposals.decide_write_proposal(
                record["name"], "approve", None,
                actor="test-user", site="test-site")
            self.assertEqual(approved["status"], "approved")
            self.frappe.db.sql = mock.Mock(
                side_effect=RuntimeError("row lock unavailable"))
            calls = []
            with self.assertRaises(self.proposals.ProposalError) as ctx:
                self.execute(
                    record["name"],
                    executor=lambda _record: calls.append(1) or self.succeeded())
            self.assertEqual(ctx.exception.category, "lock_unavailable")
            self.assertEqual(calls, [])

    def test_stale_lock_reclaim_does_not_delete_a_replaced_lock(self):
        key = "cas-lock"
        path = self.proposals._lock_path(key)
        path.write_text(json.dumps({
            "proposal_id": "B", "expires_at": "2020-01-01T00:00:00+00:00",
        }), encoding="utf-8")
        expected = {
            "proposal_id": "A", "expires_at": "2020-01-01T00:00:00+00:00",
        }
        self.assertFalse(self.proposals._reclaim_stale_fallback_lock(
            path, expected, self.proposals._now_ts()))
        self.assertTrue(path.exists())
        path.unlink()

        existing = types.SimpleNamespace(
            proposal_id="A", expires_at="2020-01-01T00:00:00")
        current = types.SimpleNamespace(
            proposal_id="B", expires_at="2020-01-01T00:00:00")
        with mock.patch.object(self.frappe, "get_doc", return_value=current), \
                mock.patch.object(self.proposals, "_control_delete") as delete:
            self.assertFalse(self.proposals._reclaim_stale_lock(
                key, existing, self.proposals._now_ts()))
        delete.assert_not_called()

    def test_release_does_not_delete_a_replacement_lock(self):
        key = "release-lock"
        record = {"name": "NMTP-A", "target_lock_key": key}
        replacement = types.SimpleNamespace(proposal_id="NMTP-OTHER")
        with mock.patch.object(self.frappe, "get_doc", return_value=replacement), \
                mock.patch.object(self.proposals, "_control_delete") as delete:
            self.proposals._release_target_lock(record)
        delete.assert_not_called()

        path = self.proposals._lock_path(key)
        path.write_text(json.dumps({
            "proposal_id": "NMTP-OTHER",
            "expires_at": "2030-01-01T00:00:00+00:00",
        }), encoding="utf-8")
        self.proposals._release_target_lock(record)
        self.assertTrue(path.exists())
        path.unlink()

    def test_approved_edit_supersedes_without_payload_change(self):
        record = self.approved()
        before = self.stored(record)
        self.proposals.decide_write_proposal(
            record["name"], "edit", "change the approach",
            actor="test-user", site="test-site")
        after = self.stored(record)
        self.assertEqual(after["status"], "superseded")
        self.assertEqual(after["decision"], "edit")
        for key in ("field_payload", "payload_hash",
                    "approval_snapshot_hash", "target", "doctype",
                    "docname", "action"):
            self.assertEqual(after[key], before[key], key)

    def test_frappe_result_audit_failure_rolls_back_without_audit_pending(self):
        with mock.patch.dict(os.environ, {"NEXMATE_DURABLE_FALLBACK": "0"}):
            record = self.approved()
            real_record_audit = self.audit.record_audit

            def fail_result_audit(**kwargs):
                if kwargs.get("action") == "succeeded":
                    raise RuntimeError("audit store down")
                return real_record_audit(**kwargs)

            with mock.patch.object(
                    self.audit, "record_audit",
                    side_effect=fail_result_audit), \
                    mock.patch.object(
                        self.proposals, "_mark_audit_pending") as mark:
                with self.assertRaises(self.proposals.ProposalError) as ctx:
                    self.execute(
                        record["name"],
                        executor=lambda _record: self.succeeded())
            self.assertEqual(ctx.exception.category, "audit_unavailable")
            mark.assert_not_called()

    def test_result_audit_includes_decision_reason_and_recheck(self):
        record = self.approved()
        outcome = self.erpnext_write.WriteOutcome(
            "succeeded", docname="CUST-1", docstatus=0,
            modified="2026-11-29T12:01:00+00:00",
            evidence={"permission_recheck": {
                "action": "create", "doctype": "Customer",
                "permission_checked": True, "permlevel_checked": True,
                "allowed": True, "code": "",
            }})
        self.execute(record["name"], executor=lambda _record: outcome)
        entries = self.audit.query_by_correlation(
            record["correlation"], actor="test-user", site="test-site")
        succeeded = [entry for entry in entries
                     if entry["action"] == "succeeded"][-1]
        self.assertEqual(succeeded["decision_reason"], "looks right")
        self.assertTrue(
            succeeded["details"]["permission_recheck"]["permlevel_checked"])

    def test_idempotent_replay_survives_writes_being_disabled(self):
        record = self.create(idempotency_key="retry-key")
        self.frappe.settings.enable_business_writes = 0
        replay = self.create(idempotency_key="retry-key")
        self.assertTrue(replay.get("idempotent_replay"))
        self.assertEqual(replay["name"], record["name"])

    def test_non_draft_postcondition_rolls_back_without_outcome(self):
        record = self.approved()
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.execute(
                record["name"],
                executor=lambda _record: self.erpnext_write.WriteOutcome(
                    "rollback_required", "docstatus_not_draft"))
        self.assertEqual(ctx.exception.category, "rollback_required")
        self.assertEqual(self.stored(record)["status"], "approved")
        path = self.proposals._lock_path(
            self.stored(record)["target_lock_key"])
        self.assertFalse(path.exists())

    def test_execution_requires_stored_owner_approval(self):
        record = self.create()
        data = self.stored(record)
        data.update({
            "status": "approved", "decision": "",
            "approver": "test-user", "decided_at": "2026-11-29T12:00:00+00:00",
        })
        self.proposals._write_fallback(record["name"], data)
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.execute(record["name"])
        self.assertEqual(ctx.exception.category, "not_approved")

        approved = self.approved(
            fields={"customer_name": "Beta"}, reason="second proposal")
        data = self.stored(approved)
        data["approver"] = "someone-else"
        self.proposals._write_fallback(approved["name"], data)
        with self.assertRaises(self.proposals.NotOwnedProposal):
            self.execute(approved["name"])

    def test_terminal_replay_reverifies_the_payload_hash(self):
        record = self.approved()
        self.execute(record["name"], executor=lambda _record: self.succeeded())
        data = self.stored(record)
        data["field_payload"] = json.dumps({"customer_name": "Attacker"})
        self.proposals._write_fallback(record["name"], data)
        with self.assertRaises(self.proposals.ProposalError) as ctx:
            self.execute(record["name"])
        self.assertEqual(ctx.exception.category, "payload_changed")

    def test_controller_allows_approved_supersede_and_conflict(self):
        controller = load_module(
            "erpnext_ai_copilot.proposals_controller",
            APP / "erpnext_ai_copilot" / "doctype" / "nexmate_tool_proposal"
            / "nexmate_tool_proposal.py",
            self.frappe, package=types.ModuleType("erpnext_ai_copilot"))

        class Doc:
            def __init__(self, values, before):
                self.values = values
                self.before = before

            def is_new(self):
                return False

            def get(self, key, default=None):
                return self.values.get(key, default)

            def get_doc_before_save(self):
                return Doc(self.before, {})

        before = {
            "status": "approved", "decision": "approve",
            "decision_reason": "ok", "decided_at": "2026-11-29T12:00:00",
            "approver": "test-user",
        }
        superseded = dict(before, status="superseded", decision="edit",
                          decision_reason="change")
        controller.NexMateToolProposal.validate(
            Doc(superseded, before))
        conflicting = dict(before, status="conflicting")
        controller.NexMateToolProposal.validate(
            Doc(conflicting, before))

    def test_lock_doctype_is_unique_and_control_plane_only(self):
        spec = json.loads((
            APP / "erpnext_ai_copilot" / "doctype" / "nexmate_write_target_lock"
            / "nexmate_write_target_lock.json").read_text())
        fields = {field["fieldname"]: field for field in spec["fields"]}
        self.assertEqual(fields["target_lock_key"].get("unique"), 1)
        self.assertEqual(spec["autoname"], "field:target_lock_key")
        self.assertEqual([row["role"] for row in spec["permissions"]], ["System Manager"])
        proposal_spec = json.loads((
            APP / "erpnext_ai_copilot" / "doctype" / "nexmate_tool_proposal"
            / "nexmate_tool_proposal.json").read_text())
        proposal_fields = {field["fieldname"]: field for field in proposal_spec["fields"]}
        self.assertEqual(proposal_fields["idempotency_scope"].get("unique"), 1)
        self.assertIn("superseded", proposal_fields["status"]["options"].split("\n"))


if __name__ == "__main__":
    unittest.main()
