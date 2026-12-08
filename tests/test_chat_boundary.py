import itertools
import json
import unittest
from contextlib import ExitStack
from unittest import mock

from fastapi.testclient import TestClient

import config
import orchestrator
from rag import retrieval
from rag.egress import EgressDenied
from service import main
from tests.test_service_auth import KEY

ENVELOPE = {
    "question": "help", "user": "synthetic-user", "site": "synthetic-site",
    "mode": "employee", "execution_scope": "frappe-attributed",
}
CONVERSATION = {
    "id": "NM-00001", "owner": "synthetic-user", "site": "synthetic-site",
    "turns": [{"role": "user", "content": "Prior synthetic question"},
              {"role": "assistant", "content": "Prior synthetic answer [1]."}],
}
NLU_TASK = {"kind": "task", "confidence": 1.0, "topic": None,
            "context_dependency": "none"}
CHUNK = {"title": "Synthetic manual", "section": "Steps", "url_or_path": "manual",
         "source_type": "public_doc", "text": "Synthetic reference text."}


class ChatBoundaryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.stack = self.enterContext(ExitStack())
        self.stack.enter_context(mock.patch.multiple(
            config, NEXMATE_SERVICE_KEY=KEY, NEXMATE_ENV="production",
            NEXMATE_DEV_UNAUTHENTICATED="0", NEXMATE_FRAPPE_SITE=ENVELOPE["site"]))
        self.forbidden = []
        for obj, names in (
            (main.retrieval, ("get_active_index",)),
            (main.files, ("read_project_file",)),
            (main.search_tool, ("search_project", "list_project_files")),
            (main.explain_tool, ("locate_and_explain",)),
            (main.edit_tool, ("propose_edit", "apply_edit")),
            (orchestrator, ("get_instance_versions",)),
        ):
            for name in names:
                patched = self.stack.enter_context(mock.patch.object(
                    obj, name, side_effect=AssertionError("forbidden boundary call")))
                self.forbidden.append(patched)
        self.retrieve = self.stack.enter_context(mock.patch.object(
            main.retrieval, "retrieve", return_value=[CHUNK]))
        self.confidence = self.stack.enter_context(mock.patch.object(
            main.retrieval, "classify_confidence", return_value="high"))
        self.generate = self.stack.enter_context(mock.patch.object(
            main.generator, "generate_answer", return_value="Synthetic answer [1]."))
        self.complete = self.stack.enter_context(mock.patch.object(
            main.generator, "_complete", side_effect=AssertionError("unmocked model call")))
        self.condense = self.stack.enter_context(mock.patch.object(
            main.generator, "condense_followup", return_value=None))
        self.logs = self.stack.enter_context(mock.patch.object(main.logger, "info"))
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(self.assert_no_tools)

    def assert_no_tools(self) -> None:
        for patched in self.forbidden:
            patched.assert_not_called()

    def post(self, payload=None, credential=True):
        return self.client.post("/orchestrate", json=ENVELOPE if payload is None else payload,
                                headers={"X-NexMate-Key": KEY} if credential else {})

    def test_complete_envelope_both_personas_stateless_and_owned(self) -> None:
        for mode, conversation in itertools.product(
                ("employee", "developer"), (None, CONVERSATION)):
            payload = dict(ENVELOPE, mode=mode)
            if conversation is not None:
                payload["conversation"] = dict(
                    conversation, owner=ENVELOPE["user"], site=ENVELOPE["site"])
            response = self.post(payload)
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual(data["mode"], mode)
            self.assertEqual(data["conversation_id"],
                             CONVERSATION["id"] if conversation else None)
            self.assertEqual(data["version_info"], orchestrator.unavailable_versions())
            self.assertEqual(data["route"], "capability")
            self.assertEqual(data["answer"], orchestrator.DESK_CHAT_CAPABILITIES)
            if conversation is not None:
                self.assertEqual(data["turn_count"], 2)  # one prior pair + this turn
            else:
                self.assertIsNone(data["turn_count"])
        for marker in (KEY, ENVELOPE["user"], ENVELOPE["site"], "X-NexMate-Key"):
            self.assertNotIn(marker, str(self.logs.call_args_list))
        self.complete.assert_not_called()
        self.retrieve.assert_not_called()

    def test_cloud_consent_refusal_is_a_sanitized_403(self) -> None:
        payload = dict(ENVELOPE, question="Explain this project")
        self.generate.side_effect = EgressDenied(
            "cloud data consent is off", "cloud_consent_required")
        with mock.patch.object(orchestrator, "_understand_with_llm",
                               return_value=NLU_TASK), \
                mock.patch.object(orchestrator, "decide_route",
                                  return_value=("rag", "classifier")):
            response = self.post(payload)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {"detail": "cloud_consent_required"})
        self.assertNotIn(KEY, response.text)

    def test_restricted_scope_is_an_honest_refusal_not_a_500(self) -> None:
        # A restricted-tier scope cannot be enforced by Phase 3 row metadata.
        # The HTTP surface must carry a bounded refusal, never an uncaught
        # 500 from the typed retrieval error.
        restricted = {"site": ENVELOPE["site"], "tiers": ["restricted"],
                      "roles": [], "derived_by": "frappe-gateway"}
        payload = dict(ENVELOPE, question="Explain this project",
                       scope=restricted)
        self.retrieve.side_effect = retrieval.ScopeNotSupported(
            "restricted tier")
        with mock.patch.object(orchestrator, "_understand_with_llm",
                               return_value=NLU_TASK), \
                mock.patch.object(orchestrator, "decide_route",
                                  return_value=("rag", "classifier")):
            response = self.post(payload)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["route"], "rag")
        self.assertEqual(data["confidence"], "low")
        self.assertEqual(data["answer"], orchestrator.NO_ANSWER)

    def test_version_info_live_block_is_used_and_returned(self) -> None:
        versions = {"frappe": "16.31.0", "erpnext": "16.33.0",
                    "status": "live"}
        payload = dict(ENVELOPE, question="Explain this project",
                       version_info=versions)
        with mock.patch.object(orchestrator, "_understand_with_llm",
                               return_value=NLU_TASK), \
                mock.patch.object(orchestrator, "decide_route",
                                  return_value=("rag", "classifier")):
            response = self.post(payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["version_info"], versions)
        self.generate.assert_called_once()
        self.assertIn("16.31.0", self.generate.call_args.kwargs["extra_system"])
        self.assertIn("16.33.0", self.generate.call_args.kwargs["extra_system"])

    def test_unavailable_version_info_has_no_preamble(self) -> None:
        versions = {"frappe": "unknown", "erpnext": "unknown",
                    "status": "unavailable"}
        payload = dict(ENVELOPE, question="Explain this project",
                       version_info=versions)
        with mock.patch.object(orchestrator, "_understand_with_llm",
                               return_value=NLU_TASK), \
                mock.patch.object(orchestrator, "decide_route",
                                  return_value=("rag", "classifier")):
            response = self.post(payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["version_info"], versions)
        self.assertEqual(self.generate.call_args.kwargs["extra_system"], "")

    def test_telemetry_omits_question_and_refined_content(self) -> None:
        payload = dict(ENVELOPE, question="Explain this project")
        self.logs.reset_mock()
        with mock.patch.object(orchestrator, "_understand_with_llm",
                               return_value=NLU_TASK), \
                mock.patch.object(orchestrator, "decide_route",
                                  return_value=("rag", "classifier")):
            response = self.post(payload)
        self.assertEqual(response.status_code, 200)
        lines = [json.loads(call.args[0]) for call in self.logs.call_args_list
                 if call.args and isinstance(call.args[0], str)]
        self.assertTrue(lines)
        for line in lines:
            self.assertNotIn("refined_question", line)
            self.assertNotIn("intent_topic", line)
            self.assertNotIn("Explain this project", json.dumps(line))

    def test_attributed_erpnext_without_versions_does_not_use_shared_lookup(self) -> None:
        context = {
            "doctype": "Customer", "operation": "list",
            "fields_returned": ["name"], "row_count": 1,
            "data": [{"name": "CUST-1"}],
        }
        payload = dict(ENVELOPE, question="List customers",
                       authorized_context=context)
        recorder = mock.Mock(return_value={
            "frappe": "99.0", "erpnext": "99.0", "status": "live"})
        with mock.patch.object(orchestrator, "_understand_with_llm",
                               return_value=NLU_TASK), \
                mock.patch.object(orchestrator, "decide_route",
                                  return_value=("erpnext", "classifier")), \
                mock.patch.object(orchestrator, "_extract_erpnext_request",
                                  return_value={"op": "list",
                                                "doctype": "Customer"}), \
                mock.patch.object(orchestrator, "get_instance_versions",
                                  recorder), \
                mock.patch.object(main.generator, "_complete",
                                  return_value="Synthetic [1]"):
            response = self.post(payload)
        recorder.assert_not_called()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["route"], "erpnext")
        self.assertEqual(response.json()["version_info"],
                         orchestrator.unavailable_versions())

    def test_owned_turns_flow_into_history(self) -> None:
        payload = dict(ENVELOPE, question="Explain this project",
                       conversation=dict(CONVERSATION))
        with mock.patch.object(orchestrator, "_understand_with_llm", return_value=NLU_TASK), \
                mock.patch.object(orchestrator, "decide_route", return_value=("rag", "classifier")):
            response = self.post(payload)
        self.assertEqual(response.status_code, 200, response.text)
        # Supplied owned turns reach generation as history; inference
        # persists nothing (no store exists to assert against).
        self.generate.assert_called_with(
            "Explain this project", [CHUNK], CONVERSATION["turns"],
            extra_system="", persona="employee")
        self.assertEqual(response.json()["conversation_id"], CONVERSATION["id"])
        source = response.json()["sources"][0]
        for key in ("site", "visibility", "generation"):
            self.assertIn(key, source)
        self.assertFalse(hasattr(main, "session_store"))

    def test_legacy_session_id_refused_explicitly(self) -> None:
        # Retired caller-owned continuity fails loud, never silently stateless.
        for payload in ({"question": "help", "session_id": "Legacy_123-id"},
                        dict(ENVELOPE, session_id="Legacy_123-id")):
            response = self.post(payload)
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json(), {"detail": "invalid_orchestrate_request"})
        self.retrieve.assert_not_called()
        self.complete.assert_not_called()
        self.logs.assert_not_called()

    def test_over_budget_conversation_refused(self) -> None:
        # Wire budget mirrors the prompt budget with headroom (auth.py);
        # Frappe enforces the tighter forward budget before sending.
        huge = "x" * (config.SESSION_MAX_CHARS * 4 + 1)
        cases = [
            dict(CONVERSATION, turns=[{"role": "user", "content": huge}]),
            dict(CONVERSATION, turns=[{"role": "user", "content": "q"}] * 200),
            dict(CONVERSATION, turns=[{"role": "note", "content": "q"}]),
            dict(CONVERSATION, turns=[{"role": "user"}]),
            dict(CONVERSATION, turns="not-a-list"),
            dict(CONVERSATION, owner="someone-else"),
            dict(CONVERSATION, site="wrong-site"),
            dict(CONVERSATION, id="../evil"),
            dict(CONVERSATION, id=""),
            {"id": "NM-1", "owner": "synthetic-user", "site": "synthetic-site"},
            dict(CONVERSATION, extra="field"),
        ]
        for conv in cases:
            with self.subTest(conv=str(conv)[:60]):
                response = self.post(dict(ENVELOPE, conversation=conv))
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json(), {"detail": "invalid_conversation_context"})
                self.assertNotIn(KEY, response.text)
                self.assertNotIn(ENVELOPE["user"], response.text)
        # Non-dict conversation values fail even earlier, at the schema.
        response = self.post(dict(ENVELOPE, conversation="not-a-dict"))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json(), {"detail": "invalid_orchestrate_request"})
        self.retrieve.assert_not_called()
        self.complete.assert_not_called()
        self.logs.assert_not_called()

    def test_reject_invalid_envelopes_before_any_work(self) -> None:
        cases = []
        for field in ("user", "site", "execution_scope", "mode"):
            payload = dict(ENVELOPE)
            del payload[field]
            cases.append(payload)
            for invalid in (None, "", 42, [], {}, True):
                cases.append(dict(ENVELOPE, **{field: invalid}))
        for field in ("user", "site"):
            for invalid in (" leading", "trailing ", "a\nb", "a\x00b", "a\x7fb",
                            "a\x85b", "a\u200bb", "x" * 256):
                cases.append(dict(ENVELOPE, **{field: invalid}))
        cases.extend([
            dict(ENVELOPE, user="Guest"), dict(ENVELOPE, execution_scope="tools"),
            dict(ENVELOPE, mode="admin"), dict(ENVELOPE, site="wrong-site"),
            dict(ENVELOPE, question=" "),
            dict(ENVELOPE, question="x" * 2001),
        ])
        for field in ("user", "site", "execution_scope"):
            cases.append({"question": "help", field: None})
        for operation in ("read", "search", "explain", "file", "edit", "create",
                          "update", "propose", "apply", "approve", "reject", "reset"):
            cases.append(dict(ENVELOPE, operation=operation))
        for payload in cases:
            with self.subTest(fields=list(payload)):
                response = self.post(payload)
                self.assertIn(response.status_code, (403, 422), response.text)
                self.assertNotIn(KEY, response.text)
                self.assertNotIn(ENVELOPE["user"], response.text)
        self.retrieve.assert_not_called()
        self.complete.assert_not_called()
        self.logs.assert_not_called()

    def test_expected_site_missing_or_invalid_refuses(self) -> None:
        for site in (None, "", " synthetic-site", "a\nb", "x" * 256, 42):
            with mock.patch.object(config, "NEXMATE_FRAPPE_SITE", site):
                response = self.post(dict(ENVELOPE))
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"detail": "invalid_frappe_site_config"})

    def test_canonical_identifiers_are_not_repaired(self) -> None:
        for user in ("Administrator", "CaseSensitive", "not-an-email", "x" * 255):
            response = self.post(dict(ENVELOPE, user=user))
            self.assertEqual(response.status_code, 200)
        response = self.post(dict(ENVELOPE, site=ENVELOPE["site"].upper()))
        self.assertEqual(response.status_code, 403)

    def test_dev_bypass_never_authenticates_envelope(self) -> None:
        with mock.patch.multiple(config, NEXMATE_ENV="development", NEXMATE_DEV_UNAUTHENTICATED="1"):
            for key in (KEY, None):
                with mock.patch.object(config, "NEXMATE_SERVICE_KEY", key):
                    for payload in (ENVELOPE, {"question": "help", "user": None},
                                    dict(ENVELOPE, conversation=dict(CONVERSATION))):
                        response = self.post(payload, credential=False)
                        self.assertEqual(response.status_code, 401)
                        self.assertEqual(response.json(), {"detail": "gateway_credential_required"})
            self.assertEqual(self.post().status_code, 200)

    def test_forced_code_route_is_developer_only(self) -> None:
        # `code` is read-only search/explain. An employee is denied before any
        # tool; a role-derived developer may use it, but no edit/commit route is
        # reachable from Desk.
        for mode, question in itertools.product(
                ("developer", "employee"),
                ("Read this file", "Approve the edit", "Reset my session")):
            with mock.patch.object(orchestrator, "_understand_with_llm", return_value=NLU_TASK), \
                    mock.patch.object(orchestrator, "decide_route", return_value=("code", "classifier")), \
                    mock.patch.object(orchestrator.explain, "locate_and_explain",
                                      return_value={"located": False}) as explain:
                response = self.post(dict(ENVELOPE, question=question, mode=mode))
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            if mode == "employee":
                self.assertEqual(data["answer"], orchestrator.EMPLOYEE_OUT_OF_SCOPE)
                self.assertEqual(data["route_how"], "classifier+denied")
                explain.assert_not_called()
            else:
                self.assertEqual(data["route"], "code")
                self.assertEqual(data["answer"], orchestrator.NO_ANSWER)
                explain.assert_called_once()
            self.assertEqual(data["confidence"], "low")
            self.assertEqual(data["sources"], [])
        self.retrieve.assert_not_called()
        self.generate.assert_not_called()

    def test_forced_erpnext_route_reaches_the_control_plane(self) -> None:
        # The `erpnext` route is NOT denied pre-entry any more: authorized
        # business reads and capability-gated metadata are authorized by the
        # Frappe control plane, so the turn must reach it. Inference only
        # REQUESTS; no ERPNext client is called (design D3, D9).
        for mode in ("developer", "employee"):
            with mock.patch.object(orchestrator, "_understand_with_llm", return_value=NLU_TASK), \
                    mock.patch.object(orchestrator, "decide_route", return_value=("erpnext", "classifier")), \
                    mock.patch.object(orchestrator, "_extract_erpnext_request",
                                      return_value={"op": "list", "doctype": "Customer"}):
                response = self.post(dict(ENVELOPE, question="List all invoices", mode=mode))
            self.assertEqual(response.status_code, 200, response.text)
            # A read REQUEST, not an answer: Frappe performs the authorized read.
            self.assertEqual(response.json(), {"read_request": {
                "operation": "list", "doctype": "Customer", "name": None,
                "fields": ["name"], "filters": {}, "limit": 20}})
        self.retrieve.assert_not_called()
        self.generate.assert_not_called()

    def test_employee_troubleshooting_and_degraded_paths_are_denied(self) -> None:
        cases = ((dict(NLU_TASK, kind="troubleshoot"), "Traceback: ValueError: failure"),
                 (None, "Where is it implemented in this project?"))
        for nlu, question in cases:
            with mock.patch.object(orchestrator, "_understand_with_llm", return_value=nlu):
                response = self.post(dict(ENVELOPE, question=question,
                                          mode="employee"))
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn(response.json()["route"], ("code", "clarify"))
            self.assertNotIn("desk-chat-denied", response.json()["route_how"])
        self.retrieve.assert_not_called()

    def test_followup_rewrites_cannot_change_scope(self) -> None:
        history_payload = dict(ENVELOPE, question="What about that?",
                               conversation=dict(
                                   CONVERSATION,
                                   turns=[{"role": "user",
                                           "content": "Prior synthetic question"}]))
        with mock.patch.object(orchestrator, "_understand_with_llm", return_value=dict(
                NLU_TASK, context_dependency="follows_topic", topic="code", gateway_attributed=False,
                execution_scope="tools")), \
                mock.patch.object(orchestrator, "decide_route", return_value=("code", "classifier")):
            response = self.post(history_payload)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["route_how"].endswith("+denied"))
        self.assertIn("employee mode", response.json()["answer"])
        self.assertGreaterEqual(self.condense.call_count, 2)
        self.retrieve.assert_not_called()

    def test_rag_keeps_citations_persona_filtering_and_no_version_calls(self) -> None:
        for mode in ("employee", "developer"):
            with mock.patch.object(orchestrator, "_understand_with_llm", return_value=NLU_TASK), \
                    mock.patch.object(orchestrator, "decide_route", return_value=("rag", "classifier")):
                response = self.post(dict(ENVELOPE, question="Explain this project", mode=mode))
            self.assertEqual(response.status_code, 200, response.text)
            self.retrieve.assert_called_with("Explain this project", include_company=mode == "developer",
                                               scope=None, personal_session_id=None)
            self.generate.assert_called_with("Explain this project", [CHUNK], [],
                                             extra_system="", persona=mode)
            self.assertEqual(response.json()["sources"][0]["url_or_path"], "manual")
        for marker in (KEY, ENVELOPE["user"], ENVELOPE["site"], "X-NexMate-Key"):
            self.assertNotIn(marker, str(self.generate.call_args_list))

    def test_all_conversational_paths_and_low_rag_skip_versions(self) -> None:
        for nlu in (dict(NLU_TASK, kind="conversational", subtype="greeting"),
                    dict(NLU_TASK, kind="capability"), dict(NLU_TASK, kind="clarify"),
                    dict(NLU_TASK, kind="out_of_scope"), dict(NLU_TASK, kind="troubleshoot"), None):
            with mock.patch.object(orchestrator, "_understand_with_llm", return_value=nlu):
                response = self.post(dict(ENVELOPE, question="Something vague"))
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["version_info"], orchestrator.unavailable_versions())
        for confidence in ("low", "no_match"):
            self.confidence.return_value = confidence
            with mock.patch.object(orchestrator, "_understand_with_llm", return_value=NLU_TASK), \
                    mock.patch.object(orchestrator, "decide_route", return_value=("rag", "default")):
                response = self.post(dict(ENVELOPE, question="Explain a DocType"))
            self.assertEqual(response.json()["confidence"], confidence)
        self.generate.assert_not_called()

    def test_scope_aware_guidance_offers_only_documentation(self) -> None:
        topic = "live data and source code"
        cases = (
            (None, "clarify", "degraded",
             orchestrator.capabilities.render_clarification(None)),
            (dict(NLU_TASK, kind="clarify", topic=topic), "clarify", "classifier",
             orchestrator.capabilities.render_clarification(topic)),
            (dict(NLU_TASK, confidence=0.0, topic=topic), "clarify", "classifier",
             orchestrator.capabilities.render_clarification(topic)),
            (dict(NLU_TASK, kind="out_of_scope"), "out_of_scope", "classifier",
             orchestrator.capabilities.render_out_of_scope()),
            (dict(NLU_TASK, kind="troubleshoot"), "clarify", "classifier",
             orchestrator._TROUBLESHOOT_CLARIFY),
        )
        for mode, (nlu, route, how, legacy_answer) in itertools.product(
                ("employee", "developer"), cases):
            with self.subTest(mode=mode, kind=nlu, how=how), \
                    mock.patch.object(orchestrator, "_understand_with_llm", return_value=nlu):
                response = self.post(dict(ENVELOPE, question="Something vague", mode=mode))
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertEqual(data["route"], route)
                self.assertEqual(data["route_how"], how)
                self.assertEqual(data["confidence"], "low")
                self.assertEqual(data["sources"], [])
                answer = data["answer"].lower()
                self.assertIn("indexed documentation", answer)
                self.assertIn("erpnext/frappe", answer)
                for unsupported in ("live", "source code", "repository", "file",
                                    "connected instance", "look up", "lists", "statuses",
                                    "counts", "diagnose", "traceback", "approve", "reset"):
                    self.assertNotIn(unsupported, answer)
                legacy = orchestrator.handle_question("Something vague", mode=mode)
                self.assertEqual(legacy["answer"], legacy_answer)
                self.assertEqual(legacy["route"], route)
        self.complete.assert_not_called()
        self.retrieve.assert_not_called()
        self.generate.assert_not_called()

    def test_authz_scope_accepted_and_threaded(self) -> None:
        scope = {"site": ENVELOPE["site"], "tiers": ["public"],
                 "roles": [], "derived_by": "frappe-gateway"}
        with mock.patch.object(orchestrator, "handle_question",
                               wraps=orchestrator.handle_question) as handle:
            response = self.post(dict(ENVELOPE, scope=scope))
            self.assertEqual(response.status_code, 200, response.text)
            handle.assert_called_once_with(
                "help", None, [], mode="employee", gateway_attributed=True, scope=scope,
                authorized_context=None, write_scope=None,
                version_info=orchestrator.unavailable_versions())
            self.assertEqual(response.json()["route"], "capability")

    def test_authz_scope_none_is_stateless(self) -> None:
        response = self.post(dict(ENVELOPE, scope=None))
        self.assertEqual(response.status_code, 200, response.text)

    def test_invalid_authz_scope_refused(self) -> None:
        good = {"site": ENVELOPE["site"], "tiers": ["public"],
                "roles": [], "derived_by": "frappe-gateway"}
        cases = [
            dict(good, site="wrong-site"),
            dict(good, site=""),
            dict(good, tiers=[]),
            dict(good, tiers=["public", "secret"]),
            dict(good, tiers="public"),
            dict(good, roles="Engineer"),
            dict(good, roles=["ok", 42]),
            dict(good, derived_by="browser"),
            dict(good, derived_by="legacy-direct"),
            dict(good, extra="field"),
            {"site": ENVELOPE["site"]},
        ]
        for scope in cases:
            with self.subTest(scope=str(scope)[:60]):
                response = self.post(dict(ENVELOPE, scope=scope))
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json(),
                                 {"detail": "invalid_authz_scope"})
                self.assertNotIn(KEY, response.text)
        # Non-mapping scopes fail even earlier, at the schema.
        for scope in ("not-a-dict", ["scope"]):
            response = self.post(dict(ENVELOPE, scope=scope))
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json(),
                             {"detail": "invalid_orchestrate_request"})
        self.retrieve.assert_not_called()
        self.complete.assert_not_called()
        self.logs.assert_not_called()

    def test_direct_stateless_mode_and_dispatch_remain_separate(self) -> None:
        with mock.patch.object(orchestrator, "handle_question", wraps=orchestrator.handle_question) as handle, \
                mock.patch.object(orchestrator, "get_instance_versions", return_value={"status": "legacy"}) as versions:
            response = self.post({"question": "help", "mode": "developer"})
            self.assertEqual(response.status_code, 200)
            handle.assert_called_once_with("help", None, [], mode="developer", gateway_attributed=False,
                                               scope=None, authorized_context=None, write_scope=None,
                                               version_info=None)
            versions.assert_called_once_with()
        self.assertIn("Authorized ERPNext records", response.json()["answer"])

    def test_provider_probes_are_service_authenticated_and_bounded(self) -> None:
        payload = {"provider": "openai", "base_url": None,
                   "api_key": "sk-synthetic", "cloud_consent": True}
        with mock.patch.object(main, "check_provider",
                               return_value={"ok": True, "code": "connected",
                                             "detail": "", "models": []}) as check:
            for path in ("/provider/test", "/provider/models"):
                self.assertEqual(
                    self.client.post(path, json=payload).status_code, 401)
                self.assertEqual(
                    self.client.post(path, json=payload, headers={
                        "X-NexMate-Key": KEY}).status_code, 200)
            self.assertEqual(check.call_count, 2)
            self.assertFalse(check.call_args_list[0].kwargs["include_models"])
            self.assertTrue(check.call_args_list[1].kwargs["include_models"])
            invalid = dict(payload, provider="not-a-provider")
            self.assertEqual(self.client.post(
                "/provider/test", json=invalid,
                headers={"X-NexMate-Key": KEY}).status_code, 422)
            self.assertEqual(check.call_count, 2)

    def test_legacy_direct_tool_retained_behind_gate(self) -> None:
        with mock.patch.object(main.search_tool, "search_project", return_value={
                "query": "synthetic", "regex_source": "synthetic", "literal_fallback": False,
                "ignore_case": False, "matches": [], "total_matches": 0, "truncated": False,
                "files_searched": 0, "skipped_binary": 0, "skipped_large": 0}) as search:
            for credential, status in ((False, 401), (True, 200)):
                response = self.client.post("/tools/search", json={"query": "synthetic"},
                    headers={"X-NexMate-Key": KEY} if credential else {})
                self.assertEqual(response.status_code, status)
            search.assert_called_once_with("synthetic", False)

    def test_route_inventory_and_outer_cors_gate(self) -> None:
        # The three legacy ERPNext read routes were REMOVED by
        # retire-chat-only-developer-capability-model and are absent from the
        # inventory. Every other previously existing route remains.
        expected = {"/ask", "/orchestrate", "/provider/test", "/provider/models", "/health",
                    "/tools/read_file", "/tools/search", "/tools/explain",
                    "/tools/propose_edit", "/tools/apply_edit",
                    "/ui", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
        for retired in (main.RETIRED_ERPNEXT_READ_ROUTES
                        + main.RETIRED_LEGACY_WRITE_ROUTES):
            self.assertNotIn(retired, expected, retired)
        self.assertEqual({route.path for route in main.app.routes}, expected)
        for path, method in itertools.product(expected - {"/health"} | {"/unknown", "/health/"},
                                              ("GET", "POST", "OPTIONS")):
            response = self.client.request(method, path, headers={
                "Origin": "http://localhost", "Access-Control-Request-Method": "POST"})
            self.assertEqual(response.status_code, 401, path)
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_retired_write_routes_are_unknown_operations(self) -> None:
        """Gate B: the direct write routes are gone, not merely disabled."""
        paths = {route.path for route in main.app.routes
                 if hasattr(route, "path")}
        for retired in main.RETIRED_LEGACY_WRITE_ROUTES:
            self.assertNotIn(retired, paths, retired)
            self.assertNotIn(retired, main.app.openapi()["paths"], retired)
            with_key = self.client.post(
                retired, json={}, headers={"X-NexMate-Key": KEY})
            self.assertEqual(with_key.status_code, 404, retired)
            without_key = self.client.post(retired, json={})
            self.assertEqual(without_key.status_code, 401, retired)

    def test_invalid_request_body_is_not_reflected(self) -> None:
        response = self.client.post("/orchestrate", content='{"user":"' + KEY,
                                    headers={"X-NexMate-Key": KEY, "Content-Type": "application/json"})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(KEY, response.text)
        response = self.post(dict(ENVELOPE, mode={"synthetic-secret": KEY}))
        self.assertEqual(response.json(), {"detail": "invalid_orchestrate_request"})
        self.logs.assert_not_called()


if __name__ == "__main__":
    unittest.main()
