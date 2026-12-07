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
        "actor": "test-user",
        "site": "test-site",
        "operation": "business_write",
        "proposal_schema_version": 1,
        "_projection": dict(PROJECTION),
    }
    base.update(overrides)
    return base


def listed(name="NMTP-00001", status="pending", actor="test-user",
           site="test-site", expires_at="2026-11-29T12:15:00+00:00",
           **overrides):
    projection = dict(
        PROJECTION, proposal_id=name, status=status, expires_at=expires_at,
        can_decide=status == "pending", can_execute=False)
    return record(name=name, status=status, actor=actor, site=site,
                  _projection=projection, **overrides)


class WriteApiTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.frappe.session.user = "test-user"
        self.frappe.roles = {"test-user": ["System Manager"]}
        self.proposals = types.ModuleType("erpnext_ai_copilot.proposals")
        self.proposals.ProposalError = ProposalError
        self.proposals.WRITE_OPERATION = "business_write"
        self.proposals.WRITE_SCHEMA_VERSION = 1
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
        self.proposals.list_proposals = mock.Mock(return_value=[])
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

    def test_legacy_code_edit_methods_are_absent(self):
        for name in ("create_tool_proposal", "approve_tool_proposal",
                     "reject_tool_proposal", "get_tool_proposal",
                     "execute_tool_proposal"):
            self.assertFalse(hasattr(self.api, name), name)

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

    # -- list ------------------------------------------------------------

    def test_list_is_post_only_with_cmd_only_input(self):
        self.assertEqual(self.api.list_write_proposals._whitelist_kwargs,
                         {"methods": ["POST"]})
        self.assertEqual(self.api.list_write_proposals._whitelist_args, ())

        self.frappe.form_dict = {"cmd": "x"}
        self.assertIn("proposals", self.api.list_write_proposals())

        for form in ({"cmd": "x", "proposal_id": "NMTP-00001"},
                     {"cmd": "x", "actor": "Administrator"},
                     {"cmd": "x", "site": "other-site"},
                     {"cmd": "x", "status": "pending"},
                     {"cmd": "x", "limit": 5}):
            with self.subTest(form=form):
                self.frappe.form_dict = form
                with self.assertRaises(Exception) as caught:
                    self.api.list_write_proposals()
                self.assertEqual(str(caught.exception),
                                 "unsupported_gateway_fields")
        self.proposals.list_proposals.assert_called_once()

    def test_list_guest_is_refused(self):
        self.frappe.session.user = "Guest"
        with self.assertRaises(Exception):
            self.api.list_write_proposals()
        self.proposals.list_proposals.assert_not_called()

    def test_list_queries_only_the_session_actor_and_site(self):
        self.api.list_write_proposals()
        self.proposals.list_proposals.assert_called_once_with(
            actor="test-user", site="test-site",
            statuses=frozenset({"pending", "approved"}), limit=50)
        self.proposals.get_write_proposal.assert_not_called()

    def test_list_omits_legacy_m5_rows(self):
        legacy_operation = listed("NMTP-LEGACY-OP", operation="code_edit")
        legacy_schema = listed("NMTP-LEGACY-SCHEMA", proposal_schema_version=0)
        self.proposals.list_proposals.return_value = [
            legacy_operation, legacy_schema, listed("NMTP-OWN"),
        ]
        result = self.api.list_write_proposals()
        self.assertEqual([item["proposal_id"] for item in result["proposals"]],
                         ["NMTP-OWN"])

    def test_list_omits_foreign_and_other_site_records(self):
        self.proposals.list_proposals.return_value = [
            listed("NMTP-OWN"),
            listed("NMTP-FOREIGN", actor="other-user"),
            listed("NMTP-OTHERSITE", site="other-site"),
            listed("NMTP-ANON", actor=""),
        ]
        result = self.api.list_write_proposals()
        self.assertEqual([item["proposal_id"] for item in result["proposals"]],
                         ["NMTP-OWN"])

    def test_list_returns_the_exact_projection_and_no_raw_fields(self):
        self.proposals.list_proposals.return_value = [
            listed("NMTP-00001", database="secret"),
        ]
        result = self.api.list_write_proposals()
        self.assertEqual(set(result), {"proposals"})
        self.assertEqual(len(result["proposals"]), 1)
        projection = result["proposals"][0]
        self.assertEqual(set(projection), set(PROJECTION))
        for raw in ("payload", "field_payload", "field_diff", "actor", "site",
                    "snapshot", "approval_snapshot_hash", "correlation",
                    "preconditions", "payload_hash", "idempotency_key",
                    "permission_summary", "validation_summary", "database"):
            self.assertNotIn(raw, projection)

    def test_list_filters_to_pending_and_approved(self):
        self.proposals.list_proposals.return_value = [
            listed("NMTP-PENDING", status="pending",
                   expires_at="2026-11-29T12:20:00+00:00"),
            listed("NMTP-APPROVED", status="approved",
                   expires_at="2026-11-29T12:19:00+00:00"),
            listed("NMTP-REJECTED", status="rejected"),
            listed("NMTP-SUPERSEDED", status="superseded"),
            listed("NMTP-EXECUTING", status="executing"),
            listed("NMTP-SUCCEEDED", status="succeeded"),
            listed("NMTP-FAILED", status="failed"),
            listed("NMTP-UNCERTAIN", status="uncertain"),
            listed("NMTP-AUDIT", status="audit_pending"),
        ]
        result = self.api.list_write_proposals()
        self.assertEqual([item["proposal_id"] for item in result["proposals"]],
                         ["NMTP-PENDING", "NMTP-APPROVED"])

    def test_list_empty_shape(self):
        self.assertEqual(self.api.list_write_proposals(), {"proposals": []})

    def test_list_sorts_newest_first_and_caps_at_fifty(self):
        self.proposals.list_proposals.return_value = [
            listed(f"NMTP-{index:03d}",
                   expires_at=f"2026-11-29T12:{index:02d}:00+00:00")
            for index in range(60)
        ]
        result = self.api.list_write_proposals()
        self.assertEqual(len(result["proposals"]), 50)
        expires = [item["expires_at"] for item in result["proposals"]]
        self.assertEqual(expires, sorted(expires, reverse=True))
        self.assertEqual(result["proposals"][0]["proposal_id"], "NMTP-059")
        self.assertNotIn("NMTP-000",
                         [item["proposal_id"] for item in result["proposals"]])

    def test_list_skips_one_unreadable_record(self):
        bad = listed("NMTP-BAD")
        good = listed("NMTP-GOOD")
        self.proposals.write_proposal_projection.side_effect = (
            lambda value: (_ for _ in ()).throw(RuntimeError("boom"))
            if value["name"] == "NMTP-BAD" else dict(value["_projection"]))
        self.proposals.list_proposals.return_value = [bad, good]
        result = self.api.list_write_proposals()
        self.assertEqual([item["proposal_id"] for item in result["proposals"]],
                         ["NMTP-GOOD"])

    def test_list_never_decides_or_executes(self):
        self.proposals.list_proposals.return_value = [
            listed("NMTP-00001", status="approved")]
        result = self.api.list_write_proposals()
        self.assertEqual(result["proposals"][0]["status"], "approved")
        self.proposals.decide_write_proposal.assert_not_called()
        self.proposals.execute_write_proposal.assert_not_called()

    def test_list_denies_a_store_failure_without_disclosure(self):
        self.proposals.list_proposals.side_effect = ProposalError(
            "frappe_unavailable", "detail")
        with self.assertRaises(Exception) as caught:
            self.api.list_write_proposals()
        self.assertEqual(str(caught.exception),
                         "Proposals are unavailable right now.")

    def test_list_surfaces_a_frappe_query_failure_as_a_bounded_error(self):
        # The durable store now re-raises a Frappe query failure instead of
        # returning [], so the API must report an error, never an empty inbox.
        self.proposals.list_proposals.side_effect = RuntimeError(
            "database unavailable at 10.0.0.1")
        with self.assertRaises(Exception) as caught:
            self.api.list_write_proposals()
        self.assertEqual(str(caught.exception),
                         "Proposals are unavailable right now.")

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
