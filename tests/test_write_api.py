"""Phase 1 session Desk write API: POST-only, owner/site, exact input/output.

Offline only. The proposal module is stubbed so these tests isolate the Frappe
method boundary: input allowlists, identity, POST declarations, collapsed
errors and the exact response shapes.
"""

import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"
sys.path.insert(0, str(Path(__file__).resolve().parent))

from write_fakes import FakeFrappe, load_module  # noqa: E402


class ProposalError(Exception):
    def __init__(self, category, detail=""):
        self.category = category
        self.detail = detail
        super().__init__(detail or category)


PROJECTION = {
    "proposal_id": "NMTP-00001",
    "conversation_id": "NM-00001",
    "schema_version": 1,
    "policy_version": "2026-11-29.1",
    "status": "pending",
    "action": "create",
    "doctype": "Customer",
    "docname": None,
    "reason": "Create the customer",
    "expires_at": "2026-11-29T12:15:00+00:00",
    "preview": {
        "fields": {"customer_name": "Acme"},
        "diff": [],
        "validation": {"draft_only": True, "field_count": 1, "warnings": []},
    },
    "decision": None,
    "decision_reason": None,
    "can_decide": True,
    "can_execute": False,
}


def record(**overrides):
    base = {
        "name": "NMTP-00001",
        "status": "pending",
        "decision": "",
        "decision_reason": "",
        "decided_at": "",
        "result_docname": "",
        "result_docstatus": 0,
        "result_modified": "",
        "correlation": "corr-1",
        "repair_status": "",
        "conversation_id": "NM-00001",
        "_projection": dict(PROJECTION),
    }
    base.update(overrides)
    return base


class WriteApiTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.frappe.session.user = "test-user"
        self.frappe.roles = {"test-user": ["System Manager"]}
        self.proposals = types.ModuleType("erpnext_ai_copilot.proposals")
        self.proposals.ProposalError = ProposalError
        self.proposals.UnknownProposal = ProposalError
        self.proposals.NotOwnedProposal = ProposalError
        self.proposals.ExpiredProposal = ProposalError
        self.proposals.get_write_proposal = mock.Mock(return_value=record())
        self.proposals.decide_write_proposal = mock.Mock(
            return_value=record(
                status="approved", decision="approve",
                decided_at="2026-11-29T12:00:00+00:00",
                decision_reason="looks right",
                _projection=dict(PROJECTION, status="approved",
                                 decision="approve",
                                 decision_reason="looks right",
                                 can_decide=False, can_execute=True)))
        self.proposals.execute_write_proposal = mock.Mock(return_value={
            "proposal_id": "NMTP-00001",
            "status": "succeeded",
            "record_status": "succeeded",
            "result": {"docname": "CUST-00001", "docstatus": 0,
                       "modified": "2026-11-29T12:01:00+00:00"},
            "audit_correlation": "corr-1",
        })
        self.proposals.repair_audit_pending = mock.Mock(
            return_value=record(status="reconciled", repair_status="repaired"))
        self.proposals.write_proposal_projection = mock.Mock(
            side_effect=lambda value: dict(value["_projection"]))

        package = types.ModuleType("erpnext_ai_copilot")
        for name in ("conversations", "doctype_meta", "erpnext_read",
                     "policy_limits", "provider_config"):
            setattr(package, name, types.ModuleType(f"erpnext_ai_copilot.{name}"))
        package.proposals = self.proposals

        modules = {
            "frappe": self.frappe,
            "frappe.model": self.frappe.model,
            "frappe.model.document": self.frappe.model.document,
            "erpnext_ai_copilot": package,
            "erpnext_ai_copilot.conversations": package.conversations,
            "erpnext_ai_copilot.doctype_meta": package.doctype_meta,
            "erpnext_ai_copilot.erpnext_read": package.erpnext_read,
            "erpnext_ai_copilot.policy_limits": package.policy_limits,
            "erpnext_ai_copilot.provider_config": package.provider_config,
            "erpnext_ai_copilot.proposals": self.proposals,
        }
        patcher = mock.patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.api = load_module(
            "erpnext_ai_copilot.api", APP / "api.py", self.frappe, package=package)
        self.frappe.form_dict = {}

    # -- decorators ------------------------------------------------------

    def test_state_changing_methods_are_post_only(self):
        for function in (self.api.ask, self.api.decide_write_proposal,
                         self.api.execute_write_proposal,
                         self.api.repair_audit_pending):
            with self.subTest(function=function.__name__):
                self.assertEqual(function._whitelist_kwargs, {"methods": ["POST"]})
                self.assertEqual(function._whitelist_args, ())
        self.assertEqual(self.api.get_write_proposal._whitelist_kwargs, {})

    def test_no_browser_creation_or_raw_write_method_exists(self):
        # The browser can query/decide/execute an owned proposal, never create
        # one from fields, and never invoke a raw write.
        for name in ("create_write_proposal", "propose_business_write",
                     "apply_business_write", "write_document"):
            self.assertFalse(hasattr(self.api, name), name)
        self.assertTrue(hasattr(self.api, "get_write_proposal"))

    def test_legacy_create_tool_proposal_refuses_business_write(self):
        with self.assertRaises(Exception) as caught:
            self.api.create_tool_proposal(
                operation="business_write", target="Customer", reason="legacy")
        self.assertIn("write-proposal flow", str(caught.exception))

    def test_get_is_read_only(self):
        result = self.api.get_write_proposal("NMTP-00001")
        self.assertEqual(result["proposal_id"], "NMTP-00001")
        self.assertEqual(set(result), set(PROJECTION) | {
            "decided_at", "result", "audit_correlation", "repair_status"})
        self.assertEqual(result["result"], {"docname": "", "docstatus": 0, "modified": ""})
        self.proposals.decide_write_proposal.assert_not_called()
        self.proposals.execute_write_proposal.assert_not_called()

    # -- identity and input ---------------------------------------------

    def test_guest_is_refused(self):
        self.frappe.session.user = "Guest"
        for call in (
            lambda: self.api.get_write_proposal("NMTP-00001"),
            lambda: self.api.decide_write_proposal("NMTP-00001", "approve"),
            lambda: self.api.execute_write_proposal("NMTP-00001"),
        ):
            with self.subTest(call=call):
                with self.assertRaises(Exception):
                    call()

    def test_malformed_identifier_is_collapsed(self):
        for value in ("", None, "proposal", "NMTP-", "NMTP-00001-extra",
                      "NMTP-00001; DROP", 12):
            with self.subTest(value=value):
                with self.assertRaises(Exception) as caught:
                    self.api.get_write_proposal(value)
                self.assertEqual(str(caught.exception), "Proposal not found.")

    def test_browser_cannot_supply_authority_or_payload(self):
        base = {"cmd": "x", "proposal_id": "NMTP-00001"}
        for extra in ({"actor": "Administrator"}, {"site": "other"},
                      {"fields": {"customer_name": "X"}}, {"snapshot": "x"},
                      {"decision": "approve"}):
            with self.subTest(extra=extra):
                self.frappe.form_dict = dict(base, **extra)
                with self.assertRaises(Exception) as caught:
                    self.api.get_write_proposal("NMTP-00001")
                self.assertEqual(str(caught.exception), "unsupported_gateway_fields")
        self.frappe.form_dict = {"cmd": "x", "proposal_id": "NMTP-00001",
                                 "decision": "approve", "reason": "ok",
                                 "fields": {"customer_name": "X"}}
        with self.assertRaises(Exception) as caught:
            self.api.decide_write_proposal("NMTP-00001", "approve")
        self.assertEqual(str(caught.exception), "unsupported_gateway_fields")

    def test_methods_do_not_use_the_gateway_context_or_service_key(self):
        self.frappe.conf = {}
        with mock.patch.object(self.api, "_gateway_context",
                               side_effect=AssertionError("must not be called")):
            self.api.get_write_proposal("NMTP-00001")
            self.api.decide_write_proposal("NMTP-00001", "approve")
            self.api.execute_write_proposal("NMTP-00001")
        self.proposals.get_write_proposal.assert_called_with(
            "NMTP-00001", actor="test-user", site="test-site")

    # -- decisions -------------------------------------------------------

    def test_decide_returns_the_exact_decision_shape(self):
        result = self.api.decide_write_proposal(
            "NMTP-00001", "approve", "looks right")
        self.assertEqual(set(result), {
            "proposal_id", "status", "decision", "decided_at", "can_execute",
            "feedback",
        })
        self.assertEqual(result["status"], "approved")
        self.assertEqual(result["decision"], "approve")
        self.assertEqual(result["feedback"], "")
        self.proposals.decide_write_proposal.assert_called_once_with(
            "NMTP-00001", "approve", "looks right",
            actor="test-user", site="test-site")

    def test_reject_and_edit_return_bounded_feedback(self):
        self.proposals.decide_write_proposal.return_value = record(
            status="rejected", decision="reject", decision_reason="wrong customer",
            _projection=dict(PROJECTION, status="rejected", decision="reject",
                             decision_reason="wrong customer", can_decide=False))
        rejected = self.api.decide_write_proposal("NMTP-00001", "reject", "wrong customer")
        self.assertEqual(rejected["feedback"], "wrong customer")

        self.proposals.decide_write_proposal.return_value = record(
            status="superseded", decision="edit", decision_reason="use another territory",
            _projection=dict(PROJECTION, status="superseded", decision="edit",
                             decision_reason="use another territory", can_decide=False))
        edited = self.api.decide_write_proposal("NMTP-00001", "edit", "use another territory")
        self.assertEqual(edited["feedback"], "use another territory")

    def test_invalid_decision_is_refused_before_the_lifecycle(self):
        for value in ("always", "", None, 1):
            with self.subTest(value=value):
                with self.assertRaises(Exception):
                    self.api.decide_write_proposal("NMTP-00001", value)
        self.proposals.decide_write_proposal.assert_not_called()

    # -- execution -------------------------------------------------------

    def test_execute_returns_the_exact_result_shape(self):
        result = self.api.execute_write_proposal("NMTP-00001")
        self.assertEqual(set(result), {
            "proposal_id", "status", "result", "audit_correlation"})
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["result"], {
            "docname": "CUST-00001", "docstatus": 0,
            "modified": "2026-11-29T12:01:00+00:00"})
        self.assertEqual(result["audit_correlation"], "corr-1")
        self.proposals.execute_write_proposal.assert_called_once_with(
            "NMTP-00001", actor="test-user", site="test-site")

    def test_uncertain_and_denied_results_keep_their_status(self):
        for status in ("uncertain", "denied", "failed"):
            with self.subTest(status=status):
                self.proposals.execute_write_proposal.return_value = {
                    "proposal_id": "NMTP-00001", "status": status,
                    "result": {"docname": "", "docstatus": 0, "modified": ""},
                    "audit_correlation": "corr-1",
                }
                result = self.api.execute_write_proposal("NMTP-00001")
                self.assertEqual(result["status"], status)
                self.assertEqual(result["result"]["docname"], "")

    # -- collapsed errors ------------------------------------------------

    def test_lifecycle_errors_are_bounded(self):
        cases = {
            "unknown_proposal": "Proposal not found.",
            "not_owned": "Proposal not found.",
            "payload_changed": "Proposal not found.",
            "expired_proposal": "Proposal expired.",
            "uncertain_outcome": "Outcome is uncertain; reconciliation is required.",
            "audit_pending": "Audit persistence failed; repair is required.",
            "audit_unavailable": "Audit persistence failed; the request was rolled back.",
            "rollback_required": "The write was rolled back: the target is no longer a draft.",
            "write_denied": "Proposal is not allowed.",
            "bad_request": "Invalid proposal input.",
        }
        for category, message in cases.items():
            with self.subTest(category=category):
                self.proposals.get_write_proposal.side_effect = ProposalError(category)
                with self.assertRaises(Exception) as caught:
                    self.api.get_write_proposal("NMTP-00001")
                self.assertEqual(str(caught.exception), message)

    # -- repair ----------------------------------------------------------

    def test_repair_is_system_manager_only(self):
        self.frappe.roles = {"test-user": ["Employee"]}
        with self.assertRaises(self.frappe.PermissionError):
            self.api.repair_audit_pending("NMTP-00001")
        self.proposals.repair_audit_pending.assert_not_called()

        self.frappe.roles = {"test-user": ["System Manager"]}
        result = self.api.repair_audit_pending("NMTP-00001")
        self.assertEqual(result, {
            "proposal_id": "NMTP-00001", "status": "reconciled",
            "repair_status": "repaired"})
        self.proposals.repair_audit_pending.assert_called_once_with(
            "NMTP-00001", actor="test-user", site="test-site")


if __name__ == "__main__":
    unittest.main()
