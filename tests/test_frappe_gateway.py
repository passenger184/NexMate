import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"

import importlib.util
import inspect
import json
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

import requests


ROOT = Path(__file__).resolve().parents[1]
KEY = "9f81ba760235e4cd7b60a19dca57e8234802bf6159ce743a182b9fdce03657a4"


class GatewayError(Exception):
    pass


class GatewayPermissionError(GatewayError):
    pass


class GatewayNotFound(Exception):
    pass


class FakeRow:
    def __init__(self, role, content):
        self.role = role
        self.content = content


class FakeDoc:
    """Minimal Frappe-document stand-in with a real turns list."""

    def __init__(self, name="NM-00001", owner="synthetic-user",
                 site="synthetic-site", turns=()):
        self.name = name
        self.owner_user = owner
        self.site = site
        self.turns = [FakeRow(role, content) for role, content in turns]
        self.saved = 0
        self.inserted = False

    def get(self, key, default=None):
        return {"turns": self.turns}.get(key, default)

    def set(self, key, value):
        setattr(self, key, value)

    def append(self, key, value):
        getattr(self, key).append(FakeRow(value["role"], value["content"]))

    def save(self, *args, **kwargs):
        self.saved += 1

    def update(self, values):
        for key, value in values.items():
            setattr(self, key, value)

    def insert(self, *args, **kwargs):
        self.inserted = True
        return self


class FrappeGatewayTest(unittest.TestCase):
    def setUp(self) -> None:
        self.frappe = types.ModuleType("frappe")
        self.frappe.conf = {
            "copilot_api_base": "http://inference.invalid:8000",
            "nexmate_service_key": KEY,
        }
        self.frappe.session = types.SimpleNamespace(user="synthetic-user")
        self.frappe.local = types.SimpleNamespace(site="synthetic-site")
        self.frappe.get_roles = mock.Mock(return_value=["System Manager", "Engineer"])
        self.frappe.PermissionError = GatewayPermissionError
        self.frappe.DoesNotExistError = GatewayNotFound
        self.frappe.whitelist = mock.Mock(return_value=lambda fn: fn)
        self.frappe.throw = mock.Mock(side_effect=self.throw)
        self.frappe.new_doc = mock.Mock(side_effect=lambda *a, **k: FakeDoc())
        self.frappe.get_doc = mock.Mock(side_effect=GatewayNotFound("no doc"))
        self.frappe.delete_doc = mock.Mock()
        self.frappe.publish_realtime = mock.Mock()
        self.frappe.db = mock.Mock()
        # Model genuine Settings absence: tabSingles proves the record was
        # never saved, so role resolution falls back to site_config. (A bare
        # Mock's truthy return would model "proven saved", which routes to
        # fail-closed instead; tests for that state override sql explicitly.)
        self.frappe.db.sql = mock.Mock(return_value=[])
        self.conversations = self.load_module("conversations")
        # U5: the gateway imports the Frappe-native read adapter alongside
        # conversations. Load the real module so the read seam is exercised.
        self.erpnext_read = self.load_module("erpnext_read")
        # Metadata: a separate control-plane surface from the business read,
        # loaded here so the gateway's kind dispatch is exercised offline.
        self.doctype_meta = self.load_module("doctype_meta")
        # Limits: the single source of truth for administrator settings and
        # immutable ceilings. Loaded real (it is dependency-free offline) so
        # capability derivation and bound resolution behave as in production.
        self.policy_limits = self.load_module("policy_limits")
        self.provider_config = self.load_module("provider_config")
        package = types.ModuleType("erpnext_ai_copilot")
        package.conversations = self.conversations
        package.erpnext_read = self.erpnext_read
        package.doctype_meta = self.doctype_meta
        package.policy_limits = self.policy_limits
        package.provider_config = self.provider_config
        self.audit = self.load_module("audit")
        self.audit.record_audit = mock.Mock(return_value={"name": "NMAU-1"})
        self.modules_patch = mock.patch.dict(
            sys.modules, {"frappe": self.frappe,
                          "erpnext_ai_copilot": package,
                          "erpnext_ai_copilot.conversations": self.conversations,
                          "erpnext_ai_copilot.erpnext_read": self.erpnext_read,
                          "erpnext_ai_copilot.doctype_meta": self.doctype_meta,
                          "erpnext_ai_copilot.policy_limits": self.policy_limits,
                          "erpnext_ai_copilot.provider_config": self.provider_config,
                          "frappe_app.erpnext_ai_copilot.audit": self.audit})
        self.modules_patch.start()
        self.addCleanup(self.modules_patch.stop)
        self.api = self.load_module("api")
        # boot.py imports erpnext_ai_copilot.api lazily; expose the stubbed
        # module under its full dotted name so the import resolves offline.
        sys.modules.setdefault("erpnext_ai_copilot.api", self.api)
        self.addCleanup(sys.modules.pop, "erpnext_ai_copilot.api", None)
        self.warnings = self.enterContext(mock.patch.object(self.api.logger, "warning"))
        self.frappe.form_dict = {}
        self.client = mock.MagicMock()
        self.client.__enter__.return_value = self.client
        self.response = mock.MagicMock()
        self.response.__enter__.return_value = self.response
        self.client.post.return_value = self.response
        self.session = self.enterContext(mock.patch.object(
            self.api.requests, "Session", return_value=self.client))
        self.response.status_code = 200
        self.body = {
            "answer": "Synthetic answer [1].", "sources": [{"title": "Manual"}],
            "confidence": "high", "route": "rag", "mode": "employee",
            "conversation_id": None,
            "version_info": {"status": "unavailable", "frappe": None, "erpnext": None},
        }
        self.response.iter_content.side_effect = lambda **kwargs: iter([
            json.dumps(self.body).encode("utf-8")])

    @staticmethod
    def throw(message, exc=GatewayError):
        raise exc(message)

    def load_module(self, name):
        spec = importlib.util.spec_from_file_location(
            "gateway_test_" + name, ROOT / "frappe_app" / "erpnext_ai_copilot" / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"frappe": self.frappe}):
            spec.loader.exec_module(module)
        return module

    def assert_safe_failure(self, expected, **kwargs):
        with self.assertRaises(GatewayError) as caught:
            self.api.ask("help", **kwargs)
        self.assertEqual(str(caught.exception), expected)
        self.assertNotIn(KEY, str(caught.exception))
        self.assertNotIn("X-NexMate-Key", str(caught.exception))
        self.assertIsNone(caught.exception.__context__)

    def test_provider_sync_relays_only_sanitized_results(self) -> None:
        payload = {"provider": "openai", "base_url": None,
                   "api_key": "sk-synthetic", "cloud_consent": True}
        self.response.iter_content.side_effect = lambda **kwargs: iter([
            json.dumps({"ok": True, "code": "connected", "detail": "",
                        "models": ["gpt-4o-mini"]}).encode("utf-8")])
        with mock.patch.object(self.provider_config, "connection_payload",
                               return_value=payload), \
                mock.patch.object(self.provider_config, "apply_models") as apply:
            result = self.api.sync_provider_models("NMC-1")
        self.assertEqual(result, {"ok": True, "code": "connected", "detail": "",
                                  "models": ["gpt-4o-mini"]})
        self.client.post.assert_called_once_with(
            "http://inference.invalid:8000/provider/models", json=payload,
            headers={"X-NexMate-Key": KEY}, timeout=(5, 300),
            allow_redirects=False, stream=True)
        apply.assert_called_once()
        self.assertNotIn("sk-synthetic", json.dumps(result))

    def test_ask_refuses_cloud_connection_with_master_off(self) -> None:
        with mock.patch.object(self.provider_config, "allow_user_configs",
                               return_value=True), \
                mock.patch.object(
                    self.provider_config, "active_payload", return_value={
                        "provider": "openai", "model": "gpt-4o-mini",
                        "cloud_consent": False, "data_classes": [],
                    }):
            self.assert_safe_failure(
                "Cloud data consent is off for this connection. "
                "Enable it in Model settings.")
        self.client.post.assert_not_called()

    def test_provider_connection_saves_per_class_consent(self) -> None:
        result = self.api.save_provider_connection(
            "OpenAI", "openai", "sk-synthetic", 1, None, 0,
            consent_prompt=1, consent_history=0,
            consent_company_content=1, consent_live_result=0)
        connection = result["connection"]
        self.assertEqual(connection["provider"], "openai")
        self.assertTrue(connection["consent"]["master"])
        self.assertTrue(connection["consent"]["prompt"])
        self.assertFalse(connection["consent"]["history"])
        self.assertTrue(connection["consent"]["company_content"])
        self.assertFalse(connection["consent"]["live_result"])
        self.assertEqual(connection["data_classes"], ["prompt", "company_content"])
        self.assertNotIn("sk-synthetic", json.dumps(result))

    def test_whitelist_is_non_guest_and_guest_refused(self) -> None:
        # 26 whitelisted methods: 12 gateway/provider-config methods,
        # ask, 6 write-proposal/audit/debug methods (get, decide, execute,
        # repair, query_audit, get_debug_view) and 7 knowledge-registry
        # methods (dashboard, reindex, delete, deactivate, chunks, sync,
        # index_codebase). State-changing methods declare POST only because
        # Frappe's CSRF check does not cover GET: ask, decide, execute,
        # repair, knowledge_reindex, knowledge_delete, knowledge_deactivate,
        # knowledge_sync and knowledge_index_codebase (9 in total).
        self.assertEqual(self.frappe.whitelist.call_count, 26)
        post_only = 0
        for call in self.frappe.whitelist.call_args_list:
            if call == mock.call(methods=["POST"]):
                post_only += 1
            else:
                self.assertEqual(call, mock.call())
        self.assertEqual(post_only, 9)
        self.frappe.session.user = "Guest"
        with self.assertRaises(GatewayPermissionError):
            self.api.ask("help")
        self.session.assert_not_called()

    def test_configured_key_required_without_fallback(self) -> None:
        for key in (None, "", " ", "bad", "g" * 64, "a" * 64, "abcd" * 16,
                    KEY + "\n", KEY[:-1], 123):
            with self.subTest(kind=type(key).__name__):
                self.frappe.conf["nexmate_service_key"] = key
                self.assert_safe_failure("NexMate gateway configuration error.")
        del self.frappe.conf["nexmate_service_key"]
        self.assert_safe_failure("NexMate gateway configuration error.")
        self.session.assert_not_called()

    def test_server_constructed_envelope_and_transport(self) -> None:
        self.assertEqual(self.api.ask("help"),
                         {**self.body, "write_proposal": None})
        self.client.post.assert_called_once_with(
            "http://inference.invalid:8000/orchestrate",
            json={"question": "help",
                  "user": "synthetic-user", "site": "synthetic-site",
                  "mode": "employee", "execution_scope": "frappe-attributed",
                  "scope": {"site": "synthetic-site", "tiers": ["public"],
                            "roles": [], "derived_by": "frappe-gateway"}},
            headers={"X-NexMate-Key": KEY}, timeout=(5, 300),
            allow_redirects=False, stream=True)
        self.assertFalse(self.client.trust_env)
        self.assertNotIn(KEY, json.dumps(self.api.ask("help")))

    def test_live_site_versions_are_added_to_the_envelope(self) -> None:
        versions = {"frappe": "16.31.0", "erpnext": "16.33.0",
                    "status": "live"}
        with mock.patch.object(self.api, "_site_versions",
                               return_value=versions):
            self.api.ask("help")
        sent = self.client.post.call_args.kwargs["json"]
        self.assertEqual(sent["version_info"], versions)

    def test_unavailable_site_versions_are_not_sent(self) -> None:
        with mock.patch.object(
                self.api, "_site_versions",
                return_value={"frappe": "unknown", "erpnext": "unknown",
                              "status": "unavailable"}):
            self.api.ask("help")
        sent = self.client.post.call_args.kwargs["json"]
        self.assertNotIn("version_info", sent)

    def test_absent_conversation_is_not_invented(self) -> None:
        self.api.ask("help")
        self.assertNotIn("conversation", self.client.post.call_args.kwargs["json"])

    def test_invalid_conversation_ids_are_refused_before_transport(self) -> None:
        for conv in ("", "../bad", "has space", "x" * 141, "valid\n", 123, [], {}):
            self.assert_safe_failure("Invalid conversation identifier.",
                                     conversation_id=conv)
        self.session.assert_not_called()

    def test_question_is_bounded_and_not_coerced(self) -> None:
        for question in (None, "", " \n", "x" * 2001, 42, {}, []):
            with self.assertRaisesRegex(GatewayError, "Invalid chat question"):
                self.api.ask(question)
        self.session.assert_not_called()
        for question in ("hi", "x" * 2000):
            self.api.ask(question)
            self.assertEqual(self.client.post.call_args.kwargs["json"]["question"], question)

    def test_default_employee_even_for_administrator(self) -> None:
        for user in ("synthetic-user", "Administrator"):
            self.frappe.session.user = user
            self.api.ask("help")
            self.assertEqual(self.client.post.call_args.kwargs["json"]["mode"], "employee")
        # Exactly one live role read per request: an empty mapping is decided
        # without consulting roles, so no lookup is performed at all.
        self.frappe.get_roles.assert_not_called()

    def test_explicit_matching_role_selects_developer_only(self) -> None:
        self.frappe.conf["nexmate_developer_roles"] = ["Engineer"]
        self.body["mode"] = "developer"
        self.api.ask("help")
        # Capability derivation and authorization-scope construction share ONE
        # live role read per request (task 4.5).
        self.assertEqual(self.frappe.get_roles.call_args_list,
                         [mock.call("synthetic-user")])
        payload = self.client.post.call_args.kwargs["json"]
        self.assertEqual(payload["mode"], "developer")
        self.assertEqual(payload["execution_scope"], "frappe-attributed")
        self.frappe.conf["nexmate_developer_roles"] = ["Other Role"]
        self.body["mode"] = "employee"
        self.api.ask("help")
        self.assertEqual(self.client.post.call_args.kwargs["json"]["mode"], "employee")

    def test_malformed_role_mapping_fails_closed(self) -> None:
        for mapping in (None, "Engineer", {"Engineer": True}, ("Engineer",), 42,
                        ["Engineer", None], ["Engineer", ""], [" Engineer"],
                        ["Engineer", []], ["Engineer", "bad\nrole"]):
            self.warnings.reset_mock()
            self.frappe.conf["nexmate_developer_roles"] = mapping
            self.api.ask("help")
            self.assertEqual(self.client.post.call_args.kwargs["json"]["mode"], "employee")
            self.warnings.assert_called_once_with("invalid_developer_roles_config")
        self.frappe.get_roles.assert_not_called()

    def dispatch_form(self):
        parameters = inspect.signature(self.api.ask).parameters
        return self.api.ask(**{k: v for k, v in self.frappe.form_dict.items() if k in parameters})

    def test_browser_fields_are_refused_despite_dispatch_filtering(self) -> None:
        self.assertEqual(list(inspect.signature(self.api.ask).parameters),
                         ["question", "conversation_id"])
        for field in ("identity", "user", "site", "execution_scope", "operation", "target", "url",
                      "session_id", "history", "turns",
                      "nexmate_inference_timeout", "unknown", KEY):
            for value in (None, "", KEY, [], {}):
                self.warnings.reset_mock()
                self.frappe.form_dict = {
                    "cmd": "erpnext_ai_copilot.api.ask", "question": "help", field: value,
                }
                with self.assertRaisesRegex(GatewayError, "^unsupported_gateway_fields$"):
                    self.dispatch_form()
                self.warnings.assert_called_once_with("unsupported_gateway_fields")
        self.session.assert_not_called()
        self.client.post.assert_not_called()
        self.frappe.get_roles.assert_not_called()

    def test_framework_cmd_and_browser_mode_are_not_forwarded(self) -> None:
        for mode in ("developer", "employee", None, {}, KEY):
            self.frappe.form_dict = {
                "cmd": "erpnext_ai_copilot.api.ask", "question": "help", "mode": mode,
            }
            # A browser-supplied mode is REFUSED as an unsupported field, not
            # accepted and silently ignored (task 10.4).
            with self.assertRaisesRegex(GatewayError, "^unsupported_gateway_fields$"):
                self.dispatch_form()
        self.session.assert_not_called()
        self.client.post.assert_not_called()
        self.warnings.assert_called_with("unsupported_gateway_fields")

    def test_browser_mode_is_not_an_allowed_form_field(self) -> None:
        self.assertNotIn("mode", self.api.ALLOWED_FORM_FIELDS)
        self.assertEqual(list(inspect.signature(self.api.ask).parameters),
                         ["question", "conversation_id"])

    def test_scope_field_cannot_be_supplied_by_browser(self) -> None:
        for scope in (None, "", "developer", {"site": "synthetic-site"}, [], {}):
            self.frappe.form_dict = {
                "cmd": "erpnext_ai_copilot.api.ask", "question": "help", "scope": scope,
            }
            with self.assertRaisesRegex(GatewayError, "^unsupported_gateway_fields$"):
                self.dispatch_form()
        self.session.assert_not_called()
        self.client.post.assert_not_called()

    def test_developer_scope_carries_actual_roles(self) -> None:
        self.frappe.conf["nexmate_developer_roles"] = ["Engineer"]
        self.body["mode"] = "developer"
        self.body["conversation_id"] = None
        self.api.ask("help")
        sent = self.client.post.call_args.kwargs["json"]
        self.assertEqual(sent["mode"], "developer")
        self.assertEqual(sent["scope"], {
            "site": "synthetic-site",
            "tiers": ["public", "site", "restricted"],
            "roles": ["System Manager", "Engineer"],
            "derived_by": "frappe-gateway"})

    def test_empty_roles_mapping_is_valid_without_warning(self) -> None:
        self.frappe.conf["nexmate_developer_roles"] = []
        self.api.ask("help")
        self.warnings.assert_not_called()
        self.frappe.get_roles.assert_not_called()

    def test_roles_warning_never_logs_configuration_contents(self) -> None:
        self.frappe.conf["nexmate_developer_roles"] = ["Engineer", {"X-NexMate-Key": KEY}]
        self.api.ask("help")
        self.warnings.assert_called_once_with("invalid_developer_roles_config")
        self.assertEqual(self.client.post.call_args.kwargs["json"]["mode"], "employee")

    def test_timeout_setting_is_server_controlled_and_bounded(self) -> None:
        for value in (0.5, 1, 300, 600.5, 900):
            self.frappe.conf["nexmate_inference_timeout"] = value
            self.api.ask("help")
            self.assertEqual(self.client.post.call_args.kwargs["timeout"], (5, float(value)))
        self.warnings.assert_not_called()

    def test_invalid_timeout_setting_refuses_without_transport(self) -> None:
        for value in (None, True, False, "300", "", 0, -1, 900.1, 10 ** 1000,
                      float("nan"), float("inf"), float("-inf"), [], {}, KEY):
            self.warnings.reset_mock()
            self.frappe.conf["nexmate_inference_timeout"] = value
            self.assert_safe_failure("invalid_inference_timeout_config")
            self.warnings.assert_called_once_with("invalid_inference_timeout_config")
        self.session.assert_not_called()

    def test_current_site_is_canonical_not_public_hostname(self) -> None:
        self.frappe.conf["host_name"] = "https://public.invalid"
        self.api.ask("help")
        self.assertEqual(self.client.post.call_args.kwargs["json"]["site"], "synthetic-site")

    def test_bad_authoritative_identity_fails_without_repair(self) -> None:
        for field, obj in (("user", self.frappe.session), ("site", self.frappe.local)):
            original = getattr(obj, field)
            for invalid in (None, " ", " leading", "trailing ", "a\nb", "a\u200bb", "x" * 256):
                setattr(obj, field, invalid)
                with self.assertRaises(GatewayError):
                    self.api.ask("help")
            setattr(obj, field, original)
        self.session.assert_not_called()

    def test_invalid_destination_is_sanitized(self) -> None:
        for base in (None, "", "file:///tmp/test", "http://", "http://user:pass@host",
                     "http://host?target=other", "http://host#fragment", "http://host:bad",
                     "http://host\n", 123):
            self.frappe.conf["copilot_api_base"] = base
            self.assert_safe_failure("NexMate gateway configuration error.")
        self.session.assert_not_called()

    def test_upstream_errors_and_redirects_are_not_relayed(self) -> None:
        for status in (301, 302, 307, 308, 401, 403, 422, 500, 503):
            self.response.status_code = status
            self.response.headers = {"Location": "http://untrusted.invalid/" + KEY}
            if status == 403:
                self.response.iter_content.side_effect = lambda **kwargs: iter([
                    b'{"detail":"cloud_consent_required"}'])
                self.assert_safe_failure(
                    "Cloud data consent is off for this connection. "
                    "Enable it in Model settings.")
                self.warnings.assert_called_with("cloud_consent_required")
            else:
                self.assert_safe_failure("gateway_upstream_http_error")
                self.warnings.assert_called_with("gateway_upstream_http_error")
        self.assertEqual(self.client.post.call_count, 9)

    def test_stream_egress_error_code_is_not_retried(self) -> None:
        self.response.headers = {"content-type": "application/x-ndjson"}
        self.response.iter_content.side_effect = lambda **kwargs: iter([
            b'{"kind":"egress_error","code":"cloud_consent_required"}\n'])
        status, payload = self.api._consume_stream(
            self.response, "synthetic-user", "NM-00001", KEY,
            {"mode": "employee"})
        self.assertEqual((status, payload),
                         ("egress_error", "cloud_consent_required"))

    def test_unknown_403_body_is_still_generic(self) -> None:
        self.response.status_code = 403
        self.response.iter_content.side_effect = lambda **kwargs: iter([
            b'{"detail":"secret-provider-error"}'])
        self.assert_safe_failure("gateway_upstream_http_error")

    def test_transport_errors_do_not_leak_exception_context(self) -> None:
        cases = (
            (requests.Timeout(KEY), "gateway_upstream_timeout"),
            (requests.ConnectTimeout(KEY), "gateway_upstream_timeout"),
            (requests.ReadTimeout(KEY), "gateway_upstream_timeout"),
            (requests.ConnectionError(KEY), "gateway_upstream_transport_error"),
            (requests.exceptions.ChunkedEncodingError("X-NexMate-Key: " + KEY),
             "gateway_upstream_protocol_error"),
            (requests.exceptions.ContentDecodingError(KEY), "gateway_upstream_protocol_error"),
        )
        for error, code in cases:
            self.client.post.reset_mock()
            self.warnings.reset_mock()
            self.client.post.side_effect = error
            self.assert_safe_failure(code)
            self.warnings.assert_called_once_with(code)
            self.client.post.assert_called_once()

    def test_stream_failure_is_safe_and_does_not_retry(self) -> None:
        for error, code in (
                (requests.ReadTimeout(KEY), "gateway_upstream_timeout"),
                (requests.exceptions.ChunkedEncodingError(KEY), "gateway_upstream_protocol_error")):
            self.client.post.reset_mock()
            self.warnings.reset_mock()
            self.response.iter_content.side_effect = error
            self.assert_safe_failure(code)
            self.warnings.assert_called_once_with(code)
            self.client.post.assert_called_once()
            self.assertTrue(self.response.__exit__.called)

    def test_malformed_or_oversized_response_is_sanitized(self) -> None:
        for raw, code in (
                (b"not json", "gateway_upstream_protocol_error"),
                (b"[]", "gateway_upstream_protocol_error"),
                (b"{}", "gateway_upstream_protocol_error"),
                (b"\xff", "gateway_upstream_protocol_error"),
                (b"x" * (self.api.MAX_RESPONSE_BYTES + 1), "gateway_upstream_response_too_large")):
            self.response.iter_content.side_effect = lambda **kwargs: iter([raw])
            self.warnings.reset_mock()
            self.assert_safe_failure(code)
            self.warnings.assert_called_once_with(code)
        self.assertTrue(self.response.__exit__.called)

    def test_response_has_only_allowed_fields(self) -> None:
        self.body.update(headers={"X-NexMate-Key": KEY}, internal="not for browser")
        result = self.api.ask("help")
        self.assertEqual(set(result),
                         set(self.api.RESPONSE_FIELDS) | {"write_proposal"})
        self.assertNotIn(KEY, json.dumps(result))
        self.assertEqual(result["version_info"]["status"], "unavailable")

    def test_reflected_transport_secret_is_never_returned(self) -> None:
        for answer in (KEY, KEY.upper(), "X-NexMate-Key: hidden"):
            self.body["answer"] = answer
            self.warnings.reset_mock()
            self.assert_safe_failure("gateway_upstream_protocol_error")
            self.warnings.assert_called_once_with("gateway_upstream_protocol_error")

    def test_owned_ask_flow_appends_both_turns(self) -> None:
        doc = FakeDoc(turns=[])
        self.frappe.get_doc = mock.Mock(return_value=doc)
        self.body["conversation_id"] = "NM-00001"
        result = self.api.ask("help", "NM-00001")
        self.assertEqual(result["conversation_id"], "NM-00001")
        sent = self.client.post.call_args.kwargs["json"]
        self.assertEqual(sent["conversation"], {
            "id": "NM-00001", "owner": "synthetic-user",
            "site": "synthetic-site", "turns": []})
        self.assertEqual([(row.role, row.content) for row in doc.turns],
                         [("user", "help"), ("assistant", "Synthetic answer [1].")])
        self.assertEqual(doc.saved, 2)
        # The user turn commits before the upstream call so a later
        # inference failure cannot silently discard it (Frappe rolls back
        # the request on error).
        self.frappe.db.commit.assert_called()
        lock_calls = [call for call in self.frappe.db.sql.call_args_list
                      if "FOR UPDATE" in str(call)]
        self.assertTrue(lock_calls)

    def test_ask_on_foreign_thread_refused(self) -> None:
        self.frappe.get_doc = mock.Mock(return_value=FakeDoc(owner="other-user"))
        self.assert_safe_failure(
            "Conversation is not owned by this user on this site.",
            conversation_id="NM-00001")
        self.session.assert_not_called()

    def test_ask_on_missing_thread_refused(self) -> None:
        self.frappe.get_doc = mock.Mock(side_effect=GatewayNotFound("gone"))
        self.assert_safe_failure("Unknown conversation.", conversation_id="NM-00001")
        self.session.assert_not_called()

    def test_privileged_role_cannot_use_others_thread(self) -> None:
        self.frappe.session.user = "Administrator"
        self.frappe.conf["nexmate_developer_roles"] = ["System Manager"]
        self.body["mode"] = "developer"
        self.frappe.get_doc = mock.Mock(return_value=FakeDoc(owner="synthetic-user"))
        self.assert_safe_failure(
            "Conversation is not owned by this user on this site.",
            conversation_id="NM-00001")
        self.session.assert_not_called()

    def test_conversation_id_echo_mismatch_is_protocol_error(self) -> None:
        self.frappe.get_doc = mock.Mock(return_value=FakeDoc())
        self.body["conversation_id"] = "NM-99999"
        self.assert_safe_failure("gateway_upstream_protocol_error",
                                 conversation_id="NM-00001")
        self.body["conversation_id"] = "NM-00001"
        result = self.api.ask("help", "NM-00001")
        self.assertEqual(result["conversation_id"], "NM-00001")

    def test_lock_conflict_fails_loud_without_losing_turns(self) -> None:
        doc = FakeDoc(turns=[("user", "prior")])
        self.frappe.get_doc = mock.Mock(return_value=doc)
        self.frappe.db.sql = mock.Mock(side_effect=Exception("Lock wait timeout"))
        self.assert_safe_failure("Conversation is busy; please retry.",
                                 conversation_id="NM-00001")
        self.assertEqual(doc.saved, 0)
        self.assertEqual([(row.role, row.content) for row in doc.turns],
                         [("user", "prior")])
        self.session.assert_not_called()

    def test_start_get_reset_lifecycle(self) -> None:
        created = self.api.start_conversation()
        self.assertEqual(created, {"conversation_id": "NM-00001"})
        doc = FakeDoc(turns=[("user", "q"), ("assistant", "a")])
        self.frappe.get_doc = mock.Mock(return_value=doc)
        fetched = self.api.get_conversation("NM-00001")
        self.assertEqual(fetched, {
            "conversation_id": "NM-00001",
            "turns": [{"role": "user", "content": "q"},
                      {"role": "assistant", "content": "a"}]})
        self.assertEqual(self.api.reset_conversation("NM-00001"), {"reset": True})
        self.frappe.delete_doc.assert_called_once_with(
            "NexMate Conversation", "NM-00001", ignore_permissions=True)

    def test_lifecycle_guest_and_malformed_refused(self) -> None:
        self.frappe.session.user = "Guest"
        for call in (lambda: self.api.start_conversation(),
                     lambda: self.api.get_conversation("NM-00001"),
                     lambda: self.api.reset_conversation("NM-00001")):
            with self.assertRaises(GatewayPermissionError):
                call()
        self.session.assert_not_called()
        self.frappe.session.user = "synthetic-user"
        for call in (lambda: self.api.get_conversation("../x"),
                     lambda: self.api.reset_conversation(""),
                     lambda: self.api.get_conversation(None)):
            with self.assertRaisesRegex(GatewayError, "^Invalid conversation identifier.$"):
                call()
        self.session.assert_not_called()

    def test_lifecycle_cross_user_and_cross_site_refused(self) -> None:
        self.frappe.get_doc = mock.Mock(return_value=FakeDoc(owner="other"))
        with self.assertRaisesRegex(GatewayError, "not owned"):
            self.api.get_conversation("NM-00001")
        with self.assertRaisesRegex(GatewayError, "not owned"):
            self.api.reset_conversation("NM-00001")
        self.frappe.delete_doc.assert_not_called()
        self.frappe.get_doc = mock.Mock(
            return_value=FakeDoc(site="other-site"))
        with self.assertRaisesRegex(GatewayError, "not owned"):
            self.api.get_conversation("NM-00001")
        self.session.assert_not_called()

    def test_budget_helper_bounds_most_recent_wins(self) -> None:
        bounded = self.conversations.bounded_tail
        self.assertEqual(bounded("nope"), [])
        turns = [{"role": "user", "content": f"q{i}"} for i in range(20)]
        tail = bounded(turns)
        self.assertLessEqual(len(tail), self.conversations.FORWARD_MAX_TURNS)
        self.assertEqual(tail[-1]["content"], "q19")
        huge = [{"role": "user", "content": "x" * 100000}]
        self.assertEqual(bounded(huge), huge)  # newest never dropped
        over = [{"role": "user", "content": "y" * 5000},
                {"role": "assistant", "content": "z" * 5000}]
        tail = bounded(over, max_chars=6000)
        self.assertEqual([t["content"] for t in tail], ["z" * 5000])

    def test_boot_contains_only_address_not_secret(self) -> None:
        bootinfo = types.SimpleNamespace()
        self.load_module("boot").boot_session(bootinfo)
        self.assertEqual(bootinfo.copilot_settings, {
            "api_base": "http://inference.invalid:8000",
            "capability": "employee"})
        self.assertNotIn(KEY, json.dumps(vars(bootinfo)))
        # A configured developer role elevates the boot value truthfully;
        # the role configuration itself never enters the payload.
        self.frappe.conf["nexmate_developer_roles"] = ["System Manager"]
        bootinfo2 = types.SimpleNamespace()
        self.load_module("boot").boot_session(bootinfo2)
        self.assertEqual(bootinfo2.copilot_settings["capability"], "developer")
        bootJson = json.dumps(vars(bootinfo2))
        self.assertNotIn(KEY, bootJson)
        self.assertNotIn("System Manager", bootJson)

    def test_bundle_gateway_and_preview_guards(self) -> None:
        frontend = ROOT / "frappe_app/frontend/src"
        gateway = (frontend / "services/gateway.ts").read_text()
        store = (frontend / "services/chatStore.ts").read_text()
        storage = (frontend / "lib/storage.ts").read_text()
        markdown = (frontend / "lib/markdown.ts").read_text()
        approval = (frontend / "components/ApprovalBar.vue").read_text()

        self.assertIn('window.location.pathname === "/ui/preview.html"', gateway)
        self.assertIn('fetch("/api/method/erpnext_ai_copilot.api.ask"', gateway)
        self.assertIn('credentials: "same-origin"', gateway)
        self.assertIn('headers["X-Frappe-CSRF-Token"] = token', gateway)
        self.assertLess(
            gateway.index("if (!isPreviewPage())"),
            gateway.index("fetch(apiBase() + path"))
        self.assertIn('post("/orchestrate"', gateway)
        self.assertNotIn("session_id", gateway)
        self.assertNotIn("mode: state.mode", gateway)
        desk = gateway.split(
            'return fetch("/api/method/erpnext_ai_copilot.api.ask"', 1)[1]
        self.assertNotIn("apiBase", desk)
        self.assertNotIn("mode:", desk)
        self.assertNotIn("post(", desk)
        self.assertIn("conversation_id: options.getConversationId()", gateway)
        self.assertEqual(gateway.count('post("/orchestrate"'), 1)
        self.assertIn("if (!preview) {", store)
        self.assertIn("DESK_UNAVAILABLE", store)
        self.assertIn("isPreview", approval)
        # Deletion exists only in the explicit history action; new chat and
        # restore both ensure a conversation without ever resetting one.
        self.assertEqual(store.count('frappeCall("reset_conversation"'), 1)
        # Restore and new chat share the single startDeskConversation helper.
        self.assertEqual(store.count('frappeCall("start_conversation"'), 1)
        self.assertIn('frappeCall("list_conversations"', store)
        self.assertIn('frappeCall("get_conversation"', store)
        self.assertIn('window.confirm(', store)
        self.assertIn('STREAM_EVENT = "nexmate_chat_delta"', gateway)
        self.assertIn("new AbortController()", store)
        self.assertNotIn("freshDeskConversation", store)
        self.assertNotIn("S.els.mode.disabled", store)
        # The markdown renderer stays escape-first: untrusted snippets,
        # restored turns and streamed deltas all pass through it.
        self.assertIn("escapeHtml(src)", markdown)
        self.assertNotIn("/tools/session/reset", store)
        self.assertNotIn("copilot.session", store)
        self.assertIn("remove(STORAGE_KEYS.conversation)", store)
        self.assertIn('localStorage.removeItem(key)', storage)
        combined = "\n".join(
            path.read_text()
            for path in frontend.rglob("*")
            if path.is_file() and path.suffix in (".ts", ".vue", ".css")
        )
        self.assertNotIn("nexmate_service_key", combined)
        self.assertNotIn("X-NexMate-Key", combined)
        self.assertNotIn(KEY, combined)


class ConversationHistoryTest(FrappeGatewayTest):
    """x-style-desk-chat-ui: owner-bounded conversation listing."""

    def test_list_returns_only_owned_entries_with_snippets(self):
        rows = [
            {"name": "NM-00001", "creation": "2026-11-28 10:00:00.000000"},
            {"name": "NM-00002", "creation": "2026-11-27 09:00:00.000000"},
        ]
        self.frappe.get_all = mock.Mock(return_value=rows)
        docs = {
            "NM-00001": FakeDoc(name="NM-00001", turns=[
                ("user", "What is a Sales Invoice?"), ("assistant", "a")]),
            "NM-00002": FakeDoc(name="NM-00002", turns=[("assistant", "no question")]),
        }
        self.frappe.get_doc = mock.Mock(
            side_effect=lambda dt, nm, **kw: docs[nm])
        out = self.api.list_conversations()
        self.assertEqual(self.frappe.get_all.call_args.kwargs["filters"],
                         {"owner_user": "synthetic-user", "site": "synthetic-site"})
        self.assertLessEqual(
            self.frappe.get_all.call_args.kwargs["limit_page_length"],
            self.conversations.HISTORY_LIST_LIMIT)
        self.assertEqual(out, {"conversations": [
            {"id": "NM-00001", "created": "2026-11-28 10:00:00.000000",
             "snippet": "What is a Sales Invoice?"},
            {"id": "NM-00002", "created": "2026-11-27 09:00:00.000000",
             "snippet": ""}]})

    def test_list_drops_rows_the_owner_check_refuses(self):
        self.frappe.get_all = mock.Mock(
            return_value=[{"name": "NM-00001", "creation": "x"}])
        self.frappe.get_doc = mock.Mock(return_value=FakeDoc(owner="other-user"))
        self.assertEqual(self.api.list_conversations(), {"conversations": []})

    def test_list_unavailable_is_sanitized(self):
        self.frappe.get_all = mock.Mock(side_effect=RuntimeError("db down"))
        with self.assertRaisesRegex(GatewayError, "history is unavailable"):
            self.api.list_conversations()

    def test_list_guest_and_extra_fields_refused(self):
        self.frappe.session.user = "Guest"
        with self.assertRaises(GatewayPermissionError):
            self.api.list_conversations()
        self.frappe.session.user = "synthetic-user"
        self.frappe.form_dict = {
            "cmd": "erpnext_ai_copilot.api.list_conversations", "user": "x"}
        with self.assertRaisesRegex(GatewayError, "^unsupported_gateway_fields$"):
            self.api.list_conversations()

    def test_snippet_bounds_first_user_turn_only(self):
        snip = self.conversations.conversation_snippet
        self.assertEqual(snip("nope"), "")
        self.assertEqual(snip([{"role": "user", "content": "   "}]), "")
        turns = [{"role": "assistant", "content": "x"},
                 {"role": "user",
                  "content": "<script>alert(1)</script>" + "y" * 200}]
        out = snip(turns)
        # Raw and bounded here; the client's escape-first renderer is the
        # DOM boundary (asserted in the Node harness hostile-input cases).
        self.assertTrue(out.startswith("<script>"))
        self.assertLessEqual(len(out), self.conversations.HISTORY_SNIPPET_CHARS)


class StreamRelayTest(FrappeGatewayTest):
    """x-style-desk-chat-ui: conversation turns relay NDJSON streams over
    Frappe realtime; the validated final response stays the source of truth.

    The fake upstream answers NDJSON only when a test scripts it; the
    default MagicMock ``headers`` attribute is deliberately not a string, so
    every legacy conversation test above exercises the buffered fallthrough.
    """

    def _owned_doc(self):
        doc = FakeDoc(turns=[])
        self.frappe.get_doc = mock.Mock(return_value=doc)
        return doc

    def _stream_body(self):
        body = dict(self.body)
        body["conversation_id"] = "NM-00001"
        return body

    def _events(self):
        return list(self.frappe.publish_realtime.call_args_list)

    def _script_ndjson(self, events):
        lines = [json.dumps(event).encode("utf-8") + b"\n" for event in events]
        self.response.headers = {"content-type": "application/x-ndjson"}
        self.response.iter_content.side_effect = lambda **kwargs: iter(lines)

    def _script_retry(self, first_setup):
        """First upstream call scripted via first_setup(); second buffered."""
        attempts = {"n": 0}

        def _post(url, **kwargs):
            attempts["n"] += 1
            if attempts["n"] == 1:
                first_setup()
            else:
                self.response.headers = {}
                self.response.iter_content.side_effect = lambda **kw: iter(
                    [json.dumps(self.body).encode("utf-8")])
            return self.response

        self.client.post.side_effect = _post
        return attempts

    def test_streamed_turn_relays_deltas_and_validates_final(self):
        doc = self._owned_doc()
        self.body["conversation_id"] = "NM-00001"
        self._script_ndjson([
            {"kind": "delta", "text": "Hel"},
            {"kind": "delta", "text": "lo [1]."},
            {"kind": "final", **self._stream_body()},
        ])
        result = self.api.ask("help", "NM-00001")
        self.assertEqual(result["answer"], "Synthetic answer [1].")
        calls = self._events()
        self.assertEqual([c.args[1]["kind"] for c in calls],
                         ["delta", "delta", "done"])
        for c in calls:
            self.assertEqual(c.args[0], self.api.STREAM_EVENT)
            self.assertEqual(c.kwargs.get("user"), "synthetic-user")
            self.assertEqual(c.args[1].get("conversation_id"), "NM-00001")
            self.assertNotIn(KEY, json.dumps(c.args[1]))
        # the validated final payload — not the deltas — is what persists
        self.assertEqual([(r.role, r.content) for r in doc.turns],
                         [("user", "help"),
                          ("assistant", "Synthetic answer [1].")])
        # the streaming trigger is a server-constructed header
        headers = self.client.post.call_args.kwargs["headers"]
        self.assertEqual(headers["Accept"], self.api.NDJSON_ACCEPT)
        self.assertEqual(headers["X-NexMate-Key"], KEY)

    def test_non_ndjson_answer_falls_through_to_buffered_parse(self):
        doc = self._owned_doc()
        self.body["conversation_id"] = "NM-00001"
        result = self.api.ask("help", "NM-00001")
        self.assertEqual(result["answer"], "Synthetic answer [1].")
        self.frappe.publish_realtime.assert_not_called()
        self.assertEqual([(r.role, r.content) for r in doc.turns],
                         [("user", "help"),
                          ("assistant", "Synthetic answer [1].")])

    def test_mid_stream_failure_preserves_partial_and_interrupts(self):
        doc = self._owned_doc()
        self.body["conversation_id"] = "NM-00001"

        def first():
            self.response.headers = {"content-type": "application/x-ndjson"}

            def _gen(**kw):
                yield json.dumps({"kind": "delta", "text": "partial"}).encode("utf-8") + b"\n"
                raise requests.ReadTimeout(KEY)

            self.response.iter_content.side_effect = _gen

        attempts = self._script_retry(first)
        result = self.api.ask("help", "NM-00001")
        self.assertEqual(result["answer"], "Synthetic answer [1].")
        self.assertEqual(attempts["n"], 2)
        first_headers = self.client.post.call_args_list[0].kwargs["headers"]
        second_headers = self.client.post.call_args_list[1].kwargs["headers"]
        self.assertIn("Accept", first_headers)
        self.assertNotIn("Accept", second_headers)
        self.assertEqual([c.args[1]["kind"] for c in self._events()],
                         ["delta", "interrupted"])
        self.warnings.assert_any_call("gateway_stream_retry_buffered")
        self.assertEqual([(r.role, r.content) for r in doc.turns],
                         [("user", "help"),
                          ("assistant", "Synthetic answer [1].")])

    def test_truncated_stream_retries_buffered(self):
        self._owned_doc()
        self.body["conversation_id"] = "NM-00001"

        def first():
            self.response.headers = {"content-type": "application/x-ndjson"}
            self.response.iter_content.side_effect = lambda **kw: iter(
                [json.dumps({"kind": "delta", "text": "no end"}).encode("utf-8") + b"\n"])

        attempts = self._script_retry(first)
        result = self.api.ask("help", "NM-00001")
        self.assertEqual(result["answer"], "Synthetic answer [1].")
        self.assertEqual(attempts["n"], 2)
        self.assertEqual([c.args[1]["kind"] for c in self._events()],
                         ["delta", "interrupted"])

    def test_final_contract_violation_after_deltas_fails_closed(self):
        doc = self._owned_doc()
        bad = self._stream_body()
        bad.pop("confidence")
        self._script_ndjson([
            {"kind": "delta", "text": "partial "},
            {"kind": "final", **bad},
        ])
        with self.assertRaises(GatewayError) as caught:
            self.api.ask("help", "NM-00001")
        self.assertEqual(str(caught.exception), "gateway_upstream_protocol_error")
        self.assertEqual([c.args[1]["kind"] for c in self._events()],
                         ["delta", "error"])
        # the assistant turn is NOT appended; the user turn stands alone
        self.assertEqual([(r.role, r.content) for r in doc.turns],
                         [("user", "help")])

    def test_read_request_event_enters_the_authorized_round(self):
        self._owned_doc()
        self.body["conversation_id"] = "NM-00001"
        read_request = {"operation": "list", "doctype": "Customer",
                        "fields": ["name"], "limit": 10}
        attempts = {"n": 0}

        def _post(url, **kwargs):
            attempts["n"] += 1
            self.response.headers = {"content-type": "application/x-ndjson"}
            if attempts["n"] == 1:
                self.response.iter_content.side_effect = lambda **kw: iter(
                    [json.dumps({"kind": "read_request",
                                 "read_request": read_request}).encode("utf-8") + b"\n"])
            else:
                self.response.iter_content.side_effect = lambda **kw: iter(
                    [json.dumps({"kind": "final", **self.body}).encode("utf-8") + b"\n"])
            return self.response

        self.client.post.side_effect = _post
        with mock.patch.object(
                self.erpnext_read, "attempt_read",
                return_value={"doctype": "Customer", "operation": "list",
                              "fields_returned": ["name"], "row_count": 0,
                              "data": []}) as attempt:
            result = self.api.ask("how many customers?", "NM-00001")
        attempt.assert_called_once()
        self.assertEqual(result["answer"], "Synthetic answer [1].")
        self.assertEqual(attempts["n"], 2)

    def test_publish_failure_does_not_break_the_turn(self):
        self._owned_doc()
        self.body["conversation_id"] = "NM-00001"
        self.frappe.publish_realtime = mock.Mock(
            side_effect=RuntimeError("redis down"))
        self._script_ndjson([
            {"kind": "delta", "text": "Hel"},
            {"kind": "final", **self._stream_body()},
        ])
        result = self.api.ask("help", "NM-00001")
        self.assertEqual(result["answer"], "Synthetic answer [1].")
        self.warnings.assert_any_call("gateway_stream_publish_failed")

    def test_stream_bound_breach_retries_buffered(self):
        self._owned_doc()
        self.body["conversation_id"] = "NM-00001"

        def first():
            self.response.headers = {"content-type": "application/x-ndjson"}
            over = [{"kind": "delta", "text": "x" * 400}
                    for _ in range(self.api.MAX_STREAM_DELTAS + 1)]
            self.response.iter_content.side_effect = lambda **kw: iter(
                [json.dumps(event).encode("utf-8") + b"\n" for event in over])

        self._script_retry(first)
        result = self.api.ask("help", "NM-00001")
        # Breaching the bound degrades to a buffered re-request; the client
        # never sees a truncated answer.
        self.assertEqual(result["answer"], "Synthetic answer [1].")
        self.warnings.assert_any_call("gateway_stream_bound_exceeded")


class AuthorizedReadSeamTest(FrappeGatewayTest):
    """U5: the gateway is the ERPNext read enforcement point.

    Inference may REQUEST a read; Frappe authorizes, executes, minimizes and
    audits it, then returns only authorized context. Inference never authorizes
    or executes, and the authorized context is never relayed to the browser.
    """

    def setUp(self):
        super().setUp()
        self._answer_body = dict(self.body)

    def _script_legs(self, *bodies):
        """Return `bodies` in order, one per upstream call."""
        queue = list(bodies)

        def _next(**kwargs):
            body = queue.pop(0) if queue else self._answer_body
            return iter([json.dumps(body).encode("utf-8")])

        self.response.iter_content.side_effect = _next

    def _read_then_answer(self, read_request):
        # Leg 1 asks for a read; leg 2 answers using the authorized context.
        self._script_legs({"read_request": read_request}, dict(self._answer_body))

    def _read_forever(self, read_request):
        # A peer that only ever asks for reads must not loop forever.
        self._script_legs(*[{"read_request": read_request}] * 10)

    def _valid_read_request(self):
        return {"operation": "list", "doctype": "Customer",
                "fields": ["name", "customer_name"], "limit": 20}

    def test_7_1_inference_request_is_executed_by_frappe_under_session_user(self):
        self._read_then_answer(self._valid_read_request())
        with mock.patch.object(
                self.erpnext_read, "attempt_read",
                return_value={"doctype": "Customer", "operation": "list",
                              "fields_returned": ["name", "customer_name"],
                              "row_count": 1,
                              "data": [{"name": "Test", "customer_name": "Test"}]},
        ) as attempt:
            out = self.api.ask("how many customers?")
        attempt.assert_called_once()
        # The authorized read is bound to the live session user, never a payload value.
        self.assertEqual(self.erpnext_read.current_subject(), "synthetic-user")

    def test_7_1_authorized_context_is_frappe_produced_and_bounded(self):
        self._read_then_answer(self._valid_read_request())
        with mock.patch.object(self.erpnext_read, "attempt_read",
                               return_value={"doctype": "Customer", "operation": "list",
                                             "fields_returned": ["name"],
                                             "row_count": 0, "data": []}):
            self.api.ask("how many customers?")
        posted = self.client.post.call_args.kwargs["json"]
        self.assertIn("authorized_context", posted)
        ctx = posted["authorized_context"]
        self.assertEqual(set(ctx), {"doctype", "operation", "fields_returned",
                                    "row_count", "data"})
        for forbidden in ("api_key", "api_secret", "user", "actor", "site", "credential"):
            self.assertNotIn(forbidden, ctx)

    def test_7_4_response_allowlist_unchanged_and_context_not_relayed(self):
        self._read_then_answer(self._valid_read_request())
        with mock.patch.object(self.erpnext_read, "attempt_read",
                               return_value={"doctype": "Customer", "operation": "list",
                                             "fields_returned": ["name"],
                                             "row_count": 1,
                                             "data": [{"name": "SECRET-CUSTOMER"}]}):
            out = self.api.ask("how many customers?")
        self.assertEqual(set(out),
                         set(self.api.RESPONSE_FIELDS) | {"write_proposal"})
        self.assertNotIn("authorized_context", out)
        self.assertNotIn("SECRET-CUSTOMER", json.dumps(out))

    def test_9_1_denial_collapsed_and_audited(self):
        refusal = self.erpnext_read.NotFound("nope")
        self._read_then_answer(self._valid_read_request())
        with mock.patch.object(self.erpnext_read, "attempt_read", side_effect=refusal):
            out = self.api.ask("how many customers?")
        self.assertEqual(out["answer"], "Document not found or access denied.")
        self.assertEqual(out["sources"], [])
        self.assertEqual(out["confidence"], "low")

    def test_6_4_audit_failure_denies_the_read(self):
        self._read_then_answer(self._valid_read_request())
        with mock.patch.object(self.erpnext_read, "attempt_read",
                               side_effect=RuntimeError("audit store down")):
            out = self.api.ask("how many customers?")
        self.assertEqual(out["answer"], "Document not found or access denied.")
        self.assertEqual(out["sources"], [])

    def test_7_5_browser_cannot_supply_authorized_context_or_read(self):
        for field in ("authorized_context", "read_request", "erpnext_read"):
            with self.subTest(field=field):
                self.frappe.form_dict = {"cmd": "erpnext_ai_copilot.api.ask",
                                         "question": "hi", field: "x"}
                with self.assertRaises(GatewayError):
                    self.api.ask("hi")
                self.assertEqual(self.client.post.call_count, 0)

    def test_7_3_read_round_trip_is_bounded(self):
        # A peer that only ever asks for reads must not loop forever.
        self._read_forever(self._valid_read_request())
        with mock.patch.object(self.erpnext_read, "attempt_read",
                               return_value={"doctype": "Customer", "operation": "list",
                                             "fields_returned": ["name"],
                                             "row_count": 0, "data": []}):
            with self.assertRaises(GatewayError):
                self.api.ask("how many customers?")
        self.assertLessEqual(self.client.post.call_count,
                               self.policy_limits.DEFAULT_READ_ROUNDS)

    def test_10_14_user_read_path_reaches_no_legacy_endpoint(self):
        src = open(self.api.__file__, encoding="utf-8").read()
        for legacy in ("/tools/erpnext/document", "/tools/erpnext/list",
                       "/tools/erpnext/schema", "tools.erpnext"):
            self.assertNotIn(legacy, src, legacy)


if __name__ == "__main__":
    unittest.main()
