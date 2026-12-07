"""Phase 1B Gate A — bounded write intent and capability (tasks 6.1–6.5).

Offline only. Proves the presence signal is structural, the intent is bounded
and never authoritative, and `ask()` creates a proposal without executing any
business write. No real Frappe behavior is claimed.
"""

import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"

import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))

from write_fakes import FakeFrappe, load_module  # noqa: E402

import capabilities  # noqa: E402
import orchestrator  # noqa: E402
from service import auth as service_auth  # noqa: E402


def valid_intent(**overrides):
    base = {
        "schema_version": 1,
        "action": "create",
        "doctype": "Customer",
        "docname": None,
        "fields": {"customer_name": "Acme"},
        "reason": "Create the requested customer",
        "confidence": 0.8,
    }
    base.update(overrides)
    return base


class WriteScopeValidationTest(unittest.TestCase):
    def test_exact_shape_is_accepted(self):
        scope = {"schema_version": 1, "policy_version": "2026-11-29.1"}
        self.assertEqual(service_auth.validate_write_scope(scope), scope)

    def test_unknown_key_is_refused(self):
        with self.assertRaises(service_auth.HTTPException):
            service_auth.validate_write_scope({
                "schema_version": 1, "policy_version": "x", "doctypes": ["Customer"]})

    def test_missing_key_is_refused(self):
        with self.assertRaises(service_auth.HTTPException):
            service_auth.validate_write_scope({"schema_version": 1})

    def test_wrong_types_and_versions_are_refused(self):
        for scope in (
            {"schema_version": True, "policy_version": "x"},
            {"schema_version": "1", "policy_version": "x"},
            {"schema_version": 2, "policy_version": "x"},
            {"schema_version": 1, "policy_version": ""},
            {"schema_version": 1, "policy_version": "x" * 65},
            {"schema_version": 1, "policy_version": " x "},
            "not-a-dict",
            None,
        ):
            with self.subTest(scope=scope):
                with self.assertRaises(service_auth.HTTPException):
                    service_auth.validate_write_scope(scope)

    def test_envelope_refuses_write_scope_without_attribution(self):
        request = types.SimpleNamespace(state=types.SimpleNamespace(
            service_authenticated=True))
        with self.assertRaises(service_auth.HTTPException) as ctx:
            service_auth.validate_gateway_envelope(
                {"write_scope": {"schema_version": 1, "policy_version": "x"}},
                {"write_scope"}, request)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail, "unattributed_authorization_state")


class IntentValidationTest(unittest.TestCase):
    def setUp(self):
        token = orchestrator._LAST_WRITE_INTENT_EGRESS.set(None)
        self.addCleanup(orchestrator._LAST_WRITE_INTENT_EGRESS.reset, token)

    def test_valid_create_and_update(self):
        create = orchestrator.validate_write_intent(valid_intent())
        self.assertEqual(create["action"], "create")
        self.assertIsNone(create["docname"])
        update = orchestrator.validate_write_intent(
            valid_intent(action="update", docname="CUST-1"))
        self.assertEqual(update["docname"], "CUST-1")

    def test_unknown_or_missing_properties_are_refused(self):
        extra = valid_intent()
        extra["site"] = "frontend"
        for raw in (extra, {k: v for k, v in valid_intent().items() if k != "reason"}, {}):
            with self.subTest(raw=raw):
                self.assertIsNone(orchestrator.validate_write_intent(raw))

    def test_action_and_target_rules(self):
        cases = (
            valid_intent(action="delete"),
            valid_intent(docname="CUST-1"),          # create + docname
            valid_intent(action="update", docname=None),
            valid_intent(action="update", docname=""),
            valid_intent(doctype=""),
            valid_intent(doctype="Customer "),
            valid_intent(doctype="C" * 141),
            valid_intent(docname=None, action="update"),
        )
        for raw in cases:
            with self.subTest(raw=raw):
                self.assertIsNone(orchestrator.validate_write_intent(raw))

    def test_bounds(self):
        many = valid_intent(fields={f"f{i}": 1 for i in range(51)})
        self.assertIsNone(orchestrator.validate_write_intent(many))
        huge = valid_intent(fields={"customer_name": "x" * 5000})
        self.assertIsNone(orchestrator.validate_write_intent(huge))
        nested = valid_intent(fields={"customer_name": {"nested": True}})
        self.assertIsNone(orchestrator.validate_write_intent(nested))
        long_reason = valid_intent(reason="r" * 501)
        self.assertIsNone(orchestrator.validate_write_intent(long_reason))
        for conf in (-0.1, 1.1, True, "0.5"):
            with self.subTest(confidence=conf):
                self.assertIsNone(
                    orchestrator.validate_write_intent(valid_intent(confidence=conf)))

    def test_payload_parsing(self):
        self.assertIsNone(orchestrator._parse_intent_payload("NONE"))
        self.assertIsNone(orchestrator._parse_intent_payload("not json"))
        fenced = "```json\n" + json.dumps(valid_intent()) + "\n```"
        self.assertEqual(orchestrator._parse_intent_payload(fenced)["doctype"], "Customer")

    def test_extraction_failure_is_silent(self):
        q, a = "create a customer", "Create customer Acme"
        with mock.patch.object(orchestrator.generator, "_complete",
                               side_effect=RuntimeError("provider down")):
            self.assertIsNone(orchestrator.extract_write_intent(q, a))
        # A generic failure is not an egress refusal: no marker.
        self.assertIsNone(orchestrator.write_intent_egress_denial())
        with mock.patch.object(orchestrator.generator, "_complete",
                               return_value="NONE"):
            self.assertIsNone(orchestrator.extract_write_intent(q, a))
        with mock.patch.object(orchestrator.generator, "_complete",
                               return_value=json.dumps(valid_intent())):
            self.assertEqual(
                orchestrator.extract_write_intent(q, a)["doctype"], "Customer")

    def test_egress_refusal_is_marked_and_logged_without_payload(self):
        from rag.egress import EgressDenied
        with mock.patch.object(
                orchestrator.generator, "_complete",
                side_effect=EgressDenied("no grant", "egress_denied")), \
                self.assertLogs("orchestrator", level="WARNING") as logs:
            self.assertIsNone(orchestrator.extract_write_intent(
                "create a customer named Secretco", "Create Secretco"))
        self.assertEqual(orchestrator.write_intent_egress_denial(),
                         "egress_denied")
        logged = "\n".join(logs.output)
        self.assertIn("write-intent", logged)
        self.assertNotIn("Secretco", logged)
        self.assertNotIn("no grant", logged)

    def test_denied_extraction_is_surfaced_on_the_result(self):
        routed = {"answer": "a", "sources": [], "confidence": "high",
                  "route": "rag", "route_how": "heuristic"}

        def denied(*args):
            orchestrator._LAST_WRITE_INTENT_EGRESS.set("egress_denied")
            return None

        with mock.patch.object(orchestrator, "_route_question",
                               return_value=dict(routed)), \
                mock.patch.object(orchestrator, "extract_write_intent",
                                  side_effect=denied):
            result = orchestrator.handle_question(
                "create a customer",
                write_scope={"schema_version": 1, "policy_version": "x"})
        self.assertNotIn("write_intent", result)
        self.assertEqual(result["write_intent_egress"], "egress_denied")

    def test_concurrent_turn_cannot_drop_another_turns_marker(self):
        # The service runs turns on a threadpool. The refusal marker must be
        # per-turn (ContextVar), not process-global: a concurrent turn that
        # completes normally must not clear a refusal another turn is about
        # to surface.
        import threading
        from rag.egress import EgressDenied

        denied_ready = threading.Event()
        clean_done = threading.Event()
        observed: dict[str, str | None] = {}

        def fake_complete(messages, **kwargs):
            if threading.current_thread().name == "denied-turn":
                raise EgressDenied("no grant", "egress_denied")
            return "NONE"

        def denied_turn():
            orchestrator.extract_write_intent("create a customer", "Create Acme")
            observed["denied_before"] = orchestrator.write_intent_egress_denial()
            denied_ready.set()
            clean_done.wait(5)
            observed["denied_after"] = orchestrator.write_intent_egress_denial()

        def clean_turn():
            denied_ready.wait(5)
            orchestrator.extract_write_intent("create a customer", "Create Acme")
            observed["clean"] = orchestrator.write_intent_egress_denial()
            clean_done.set()

        with mock.patch.object(orchestrator.generator, "_complete",
                               side_effect=fake_complete), \
                self.assertLogs("orchestrator", level="WARNING"):
            threads = [threading.Thread(target=denied_turn, name="denied-turn"),
                       threading.Thread(target=clean_turn, name="clean-turn")]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(10)
                self.assertFalse(thread.is_alive())

        self.assertEqual(observed["denied_before"], "egress_denied")
        self.assertIsNone(observed["clean"])
        # The concurrent clean turn ran in between and must not have
        # dropped the denied turn's marker.
        self.assertEqual(observed["denied_after"], "egress_denied")

    def test_company_content_types_derive_from_the_metadata_contract(self):
        from rag import metadata
        self.assertEqual(
            orchestrator.COMPANY_CONTENT_SOURCE_TYPES,
            metadata.SOURCE_TYPES - metadata.PUBLIC_SITE_SOURCE_TYPES)
        for source_type in metadata.SOURCE_TYPES:
            with self.subTest(source_type=source_type):
                self.assertEqual(
                    source_type in orchestrator.COMPANY_CONTENT_SOURCE_TYPES,
                    source_type not in metadata.PUBLIC_SITE_SOURCE_TYPES)

    def test_intent_only_attached_when_scope_present(self):
        routed = {"answer": "a", "sources": [], "confidence": "high",
                  "route": "rag", "route_how": "heuristic"}
        with mock.patch.object(orchestrator, "_route_question", return_value=dict(routed)):
            without = orchestrator.handle_question("q")
            self.assertNotIn("write_intent", without)
        with mock.patch.object(orchestrator, "_route_question", return_value=dict(routed)), \
                mock.patch.object(orchestrator, "extract_write_intent",
                                  return_value=valid_intent()):
            with_scope = orchestrator.handle_question(
                "q", write_scope={"schema_version": 1, "policy_version": "x"})
            self.assertEqual(with_scope["write_intent"]["doctype"], "Customer")


    def test_intent_classes_follow_the_answer_sources(self):
        cases = [
            ([{"source_type": "public_doc"}], "rag", ("prompt",)),
            ([{"source_type": "company_doc"}], "rag",
             ("prompt", "company_content")),
            ([], "erpnext", ("prompt", "live_result")),
        ]
        for sources, route, expected in cases:
            with self.subTest(route=route, sources=sources):
                routed = {"answer": "a", "sources": sources,
                          "confidence": "high", "route": route,
                          "route_how": "classifier"}
                with mock.patch.object(orchestrator, "_route_question",
                                       return_value=dict(routed)), \
                        mock.patch.object(orchestrator,
                                          "extract_write_intent",
                                          return_value=None) as extract:
                    orchestrator.handle_question(
                        "create a customer",
                        write_scope={"schema_version": 1,
                                     "policy_version": "x"})
                extract.assert_called_once()
                self.assertEqual(extract.call_args.args[2], expected)

    def test_cue_synonyms_trigger_extraction(self):
        for question in (
                "make a customer named Acme",
                "save a new customer named Acme",
                "correct the customer name to Acme",
                "register a customer called Acme",
                "we need a new customer named Acme",
                "we need to create a customer named Acme",
                "could you please create a customer named Acme",
                "can you please add a customer named Acme",
                "I want a new customer named Acme",
                "I\u2019d like a new customer named Acme",
                "I'd like to update Customer CUST-1",
                "let's create a customer named Acme",
                "would you mind creating a customer named Acme",
                "please can you create a customer named Acme",
                "could you kindly create a customer named Acme",
                "can you go ahead and create a customer named Acme",
                "I want you to create a customer named Acme",
                "we need you to update Customer CUST-1",
                "I'd like you to update Customer CUST-1",
                "I'd love to create a customer named Acme",
                "would you be able to create a customer named Acme",
                "I wish to create a customer named Acme",
                "I'm going to create a customer named Acme",
                "I will create a customer named Acme",
                "I am going to create a customer named Acme"):
            with self.subTest(question=question):
                with mock.patch.object(orchestrator.generator, "_complete",
                                       return_value=json.dumps(valid_intent())) as call:
                    intent = orchestrator.extract_write_intent(question, "ok")
                call.assert_called_once()
                self.assertEqual(intent["doctype"], "Customer")

    def test_read_only_wording_is_not_a_cue(self):
        for question in ("show me the draft invoices",
                         "how do I add a custom field to a DocType?",
                         "how do I change my password?",
                         "how do I register a webhook?",
                         "what is the record count?",
                         "please show the customer list",
                         "I want the customer list",
                         "I need the record count",
                         "we want a list of customers",
                         "I'd like the customer list",
                         "we need some information about Customer",
                         "I want an overview of Sales Orders",
                         "I want some customer information",
                         "I need a customer status",
                         "I want an updated customer list"):
            with self.subTest(question=question):
                with mock.patch.object(orchestrator.generator, "_complete") as call:
                    self.assertIsNone(orchestrator.extract_write_intent(
                        question, "Here is the information."))
                call.assert_not_called()

    def test_no_cue_skips_the_extra_model_call(self):
        with mock.patch.object(orchestrator.generator, "_complete") as call:
            self.assertIsNone(orchestrator.extract_write_intent(
                "what is a doctype", "A DocType is a model."))
        call.assert_not_called()

    def test_confidence_overflow_is_refused(self):
        huge = valid_intent(confidence=10 ** 400)
        self.assertIsNone(orchestrator.validate_write_intent(huge))

    def test_extraction_passes_the_real_egress_boundary(self):
        import os
        from rag import egress
        os.environ["GENERATION_PROVIDER"] = "ollama"
        os.environ["GENERATION_MODEL"] = "synthetic"
        previous = egress._grants
        egress._grants = egress.default_generation_grants()
        try:
            with mock.patch("rag.providers.complete_text",
                            return_value=json.dumps(valid_intent())) as transport:
                intent = orchestrator.extract_write_intent(
                    "create a customer", "Create customer Acme")
        finally:
            egress._grants = previous
            os.environ.pop("GENERATION_PROVIDER", None)
            os.environ.pop("GENERATION_MODEL", None)
        self.assertEqual(intent["doctype"], "Customer")
        transport.assert_called_once()


class CapabilityAdvertismentTest(unittest.TestCase):
    def test_no_write_entry_without_scope(self):
        text = capabilities.render_capability_answer("developer")
        self.assertNotIn("Draft business writes", text)
        self.assertNotIn("2026-11-29.1", text)

    def test_write_entry_only_with_scope(self):
        text = capabilities.render_capability_answer("developer", write_available=True)
        self.assertIn("Draft business writes", text)
        # The advertisement never leaks policy internals.
        self.assertNotIn("2026-11-29.1", text)
        self.assertNotIn("allowlist", text.lower())
        self.assertNotIn("max_write", text)

    def test_read_only_capabilities_unchanged(self):
        base = capabilities.render_capability_answer("employee")
        with_write = capabilities.render_capability_answer("employee", write_available=True)
        self.assertTrue(with_write.startswith(base))


class ApiIntentBridgeTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.policy = types.ModuleType("erpnext_ai_copilot.write_policy")
        self.policy.POLICY_VERSION = "2026-11-29.1"
        self.policy.MODE_ASK = "ask"
        self.policy.DECISION_ASK = "ask"
        self.policy.load_policy = mock.Mock(return_value=types.SimpleNamespace(
            is_staging=True, enabled=True, mode="ask", snapshot_hash="h",
            has_actionable_rule=lambda: True))
        self.policy.decide_write = mock.Mock(
            return_value=types.SimpleNamespace(decision="ask", code="ask"))
        self.erpnext_write = types.ModuleType("erpnext_ai_copilot.erpnext_write")

        class WriteRefusal(Exception):
            def __init__(self, code, reason=""):
                self.code = code
                super().__init__(code)

        self.erpnext_write.WriteRefusal = WriteRefusal
        self._WriteRefusal = WriteRefusal
        self.proposals = types.ModuleType("erpnext_ai_copilot.proposals")

        class _ProposalError(Exception):
            def __init__(self, category, detail=""):
                self.category = category
                super().__init__(detail or category)

        self.proposals.ProposalError = _ProposalError
        self._ProposalError = _ProposalError
        self.record = {"name": "NMTP-1", "_projection": {
            "proposal_id": "NMTP-1", "conversation_id": None, "schema_version": 1,
            "policy_version": "2026-11-29.1", "status": "pending", "action": "create",
            "doctype": "Customer", "docname": None, "reason": "r",
            "expires_at": "2026-11-29T12:15:00+00:00",
            "preview": {"fields": {"customer_name": "Acme"}, "diff": [],
                        "validation": {"draft_only": True, "field_count": 1,
                                       "warnings": []}},
            "decision": None, "decision_reason": None, "can_decide": True,
            "can_execute": False}}
        self.proposals.create_write_proposal = mock.Mock(return_value=self.record)
        self.proposals.write_proposal_projection = mock.Mock(
            side_effect=lambda value: dict(value["_projection"]))
        package = types.ModuleType("erpnext_ai_copilot")
        for name in ("conversations", "doctype_meta", "erpnext_read",
                     "policy_limits", "provider_config"):
            module = types.ModuleType(f"erpnext_ai_copilot.{name}")
            setattr(package, name, module)
            sys.modules[f"erpnext_ai_copilot.{name}"] = module
        package.write_policy = self.policy
        package.proposals = self.proposals
        package.erpnext_write = self.erpnext_write
        sys.modules["erpnext_ai_copilot.erpnext_write"] = self.erpnext_write
        modules = {
            "frappe": self.frappe,
            "frappe.model": self.frappe.model,
            "frappe.model.document": self.frappe.model.document,
            "erpnext_ai_copilot": package,
            "erpnext_ai_copilot.write_policy": self.policy,
            "erpnext_ai_copilot.proposals": self.proposals,
        }
        patcher = mock.patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.api = load_module(
            "erpnext_ai_copilot.api", APP / "api.py", self.frappe, package=package)
        self.frappe.form_dict = {}

    def tearDown(self):
        self.frappe.form_dict = {}

    def _proposals_refusal(self):
        return self._ProposalError("write_denied")

    def scope(self, **overrides):
        value = {"schema_version": 1, "policy_version": "2026-11-29.1"}
        value.update(overrides)
        return value

    def test_scope_signal_is_server_derived_and_omitted_when_off(self):
        self.assertEqual(self.api._write_scope_signal(), self.scope())
        for policy in (
            None,
            types.SimpleNamespace(is_staging=False, enabled=True, mode="ask",
                                  has_actionable_rule=lambda: True),
            types.SimpleNamespace(is_staging=True, enabled=False, mode="ask",
                                  has_actionable_rule=lambda: True),
            types.SimpleNamespace(is_staging=True, enabled=True, mode="read_only",
                                  has_actionable_rule=lambda: True),
        ):
            with self.subTest(policy=policy):
                self.policy.load_policy.return_value = policy
                self.assertIsNone(self.api._write_scope_signal())
        self.policy.load_policy.return_value = types.SimpleNamespace(
            is_staging=True, enabled=True, mode="ask",
            has_actionable_rule=lambda: False)
        self.assertIsNone(self.api._write_scope_signal())
        self.policy.load_policy.side_effect = RuntimeError("settings down")
        self.assertIsNone(self.api._write_scope_signal())

    def test_scope_match_is_strict(self):
        self.assertTrue(self.api._scope_is_current(self.scope()))
        self.assertFalse(self.api._scope_is_current(self.scope(policy_version="old")))
        self.assertFalse(self.api._scope_is_current(self.scope(schema_version=2)))
        self.assertFalse(self.api._scope_is_current(
            {**self.scope(), "doctypes": ["Customer"]}))
        self.assertFalse(self.api._scope_is_current(None))

    def test_attach_creates_one_proposal_and_replaces_intent(self):
        result = {"answer": "a", "_write_intent": valid_intent()}
        out = self.api._attach_write_proposal(
            result, self.scope(), "user@example.com", "site", "NM-1")
        self.assertNotIn("_write_intent", out)
        self.assertNotIn("write_intent", out)
        self.assertEqual(out["write_proposal"]["proposal_id"], "NMTP-1")
        self.proposals.create_write_proposal.assert_called_once()
        # No business write module is touched from this path.
        self.assertFalse(hasattr(self.api, "erpnext_write"))

    def test_final_payload_captures_intent_privately(self):
        body = {
            "answer": "a", "sources": [], "confidence": "high", "route": "rag",
            "mode": "developer", "conversation_id": None,
            "version_info": {"status": "unavailable"},
            "write_intent": valid_intent(),
        }
        out = self.api._validate_final(body, "key", {"mode": "developer"})
        self.assertIsInstance(out, dict)
        self.assertNotIn("write_intent", out)
        self.assertEqual(out["_write_intent"]["doctype"], "Customer")

    def test_final_payload_ignores_non_dict_intent(self):
        body = {
            "answer": "a", "sources": [], "confidence": "high", "route": "rag",
            "mode": "developer", "conversation_id": None,
            "version_info": {"status": "unavailable"},
            "write_intent": "send money",
        }
        out = self.api._validate_final(body, "key", {"mode": "developer"})
        self.assertNotIn("_write_intent", out)

    def test_attach_without_intent_or_scope_is_null(self):
        for result, scope in (
            ({"answer": "a"}, self.scope()),
            ({"answer": "a", "_write_intent": valid_intent()}, None),
            ({"answer": "a", "_write_intent": valid_intent()},
             self.scope(policy_version="stale")),
            ({"answer": "a", "_write_intent": {"action": "delete"}}, self.scope()),
        ):
            with self.subTest(scope=scope):
                out = self.api._attach_write_proposal(
                    dict(result), scope, "u", "s", None)
                self.assertIsNone(out["write_proposal"])
        self.proposals.create_write_proposal.assert_not_called()

    def test_internal_validator_rejects_float_schema_and_huge_confidence(self):
        self.assertIsNone(self.api._validate_write_intent_app(
            dict(valid_intent(), schema_version=1.0)))
        self.assertIsNone(self.api._validate_write_intent_app(
            dict(valid_intent(), confidence=10 ** 400)))

    def test_service_key_inside_intent_is_refused(self):
        body = {
            "answer": "a", "sources": [], "confidence": "high", "route": "rag",
            "mode": "developer", "conversation_id": None,
            "version_info": {"status": "unavailable"},
            "write_intent": valid_intent(reason="use key key-123", fields={"customer_name": "key-123"}),
        }
        self.assertEqual(
            self.api._validate_final(body, "key-123", {"mode": "developer"}),
            "gateway_upstream_protocol_error")

    def test_attach_pre_persistence_refusal_is_safe(self):
        self.proposals.create_write_proposal.side_effect = self._proposals_refusal()
        out = self.api._attach_write_proposal(
            {"answer": "a", "_write_intent": valid_intent()},
            self.scope(), "u", "s", None)
        self.assertIsNone(out["write_proposal"])
        self.assertEqual(out["answer"], "a")

    def test_attach_accepts_real_executor_refusals(self):
        for code in ("permission_denied", "stale_target", "submitted_target",
                     "protected_field", "field_not_allowed", "unknown_field",
                     "doctype_not_found", "invalid_target"):
            with self.subTest(code=code):
                self.proposals.create_write_proposal.side_effect = \
                    self._WriteRefusal(code)
                out = self.api._attach_write_proposal(
                    {"answer": "a", "_write_intent": valid_intent()},
                    self.scope(), "u", "s", None)
                self.assertIsNone(out["write_proposal"])
                self.assertEqual(out["answer"], "a")

    def test_attach_post_persistence_failure_propagates(self):
        # An audit/persistence error must roll the request back, not be
        # reported as a clean "no proposal".
        self.proposals.create_write_proposal.side_effect = RuntimeError("audit")
        with self.assertRaises(RuntimeError):
            self.api._attach_write_proposal(
                {"answer": "a", "_write_intent": valid_intent()},
                self.scope(), "u", "s", None)

    def test_attach_drops_intent_when_proposal_creation_denied(self):
        self.policy.decide_write.return_value = types.SimpleNamespace(
            decision="deny", code="writes_disabled")
        out = self.api._attach_write_proposal(
            {"answer": "a", "_write_intent": valid_intent()},
            self.scope(), "u", "s", None)
        self.assertIsNone(out["write_proposal"])
        self.proposals.create_write_proposal.assert_not_called()


if __name__ == "__main__":
    unittest.main()
