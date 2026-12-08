"""Offline wiring tests for the rebuilt cloud generation path.

No network and no real key: the proxy is faked at the ``rag.providers``
boundary and the key is a synthetic string. Covers rag-rebuild-v2 Phase 3
generation wiring:

- the proxy is the default provider/base and the RAGAS judge is a different
  model;
- the key comes from the environment at call time and is excluded from
  prompts, logs and errors by the egress check;
- ``reasoning_content`` is never the answer and an empty answer fails loud;
- ``max_tokens`` is budgeted from config;
- ``OLLAMA_BASE_URL`` is not consulted on the rebuilt default path (only for a
  legacy ``GENERATION_PROVIDER=ollama`` selection);
- the explicit rebuild grant covers the proxy purposes while every other
  cloud provider stays deny-by-default.

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_generation_wiring -v
"""

import os

os.environ.setdefault("PYTHON_DOTENV_DISABLED", "1")

import asyncio
import json
import unittest
from contextlib import contextmanager
from unittest import mock

import config
import orchestrator
from rag import egress, generator, model_allowlist, providers
from rag.model_config import ModelConfig

PROXY = "litellm_proxy"
SYNTHETIC_KEY = "sk-test-proxy-key"


@contextmanager
def env_vars(**values):
    """Set env values for the block; a None value removes the variable."""
    set_values = {key: value for key, value in values.items()
                  if value is not None}
    with mock.patch.dict(os.environ, set_values, clear=False):
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
        yield


def _response(content=None, reasoning=None):
    message = mock.Mock()
    message.content = content
    message.reasoning_content = reasoning
    return mock.Mock(choices=[mock.Mock(message=message)])


class RebuildConfigDefaultsTest(unittest.TestCase):
    def test_rebuilt_generation_defaults_are_the_proxy(self) -> None:
        self.assertEqual(config.GENERATION_PROVIDER, PROXY)
        self.assertEqual(config.GENERATION_MODEL, "deepseek-v4.1-flash")
        self.assertEqual(config.GENERATION_BASE_URL,
                         "http://127.0.0.1:49015")
        self.assertEqual(config.GENERATION_MAX_TOKENS, 2048)

    def test_ragas_judge_is_glm_and_differs_from_generator(self) -> None:
        self.assertEqual(config.RAGAS_JUDGE_MODEL, "glm-5.3-flash")
        self.assertNotEqual(config.RAGAS_JUDGE_MODEL, config.GENERATION_MODEL)


class RebuiltGenerationPathTest(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(
            config, "EGRESS_REBUILD_CLOUD_APPROVED", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_default_path_uses_proxy_base_and_environment_key(self) -> None:
        with env_vars(GENERATION_PROVIDER=None, GENERATION_MODEL=None,
                      GENERATION_BASE_URL=None,
                      LITELLM_MASTER_KEY=SYNTHETIC_KEY,
                      OLLAMA_BASE_URL="http://ollama.invalid:11434"), \
                mock.patch.object(config, "GENERATION_PROVIDER", PROXY), \
                mock.patch.object(config, "GENERATION_MODEL",
                                  "deepseek-v4.1-flash"), \
                mock.patch.object(config, "GENERATION_BASE_URL",
                                  "http://127.0.0.1:49015"), \
                mock.patch.object(config, "GENERATION_MAX_TOKENS", 2048), \
                mock.patch.object(egress, "_grants", None), \
                mock.patch.object(providers, "complete_text",
                                  return_value="Answer [1].") as complete:
            answer = generator._complete(
                [{"role": "user", "content": "q"}])
        self.assertEqual(answer, "Answer [1].")
        adapter = complete.call_args.args[0]
        self.assertEqual(adapter.provider, PROXY)
        self.assertEqual(adapter.model, "deepseek-v4.1-flash")
        self.assertEqual(adapter.base_url, "http://127.0.0.1:49015")
        self.assertEqual(adapter.api_key, SYNTHETIC_KEY)
        self.assertEqual(complete.call_args.kwargs["max_tokens"], 2048)

    def test_rebuilt_path_never_reads_ollama_base_url(self) -> None:
        sentinel = "http://ollama.invalid:11434"
        with env_vars(GENERATION_PROVIDER=None, GENERATION_MODEL=None,
                      GENERATION_BASE_URL=None,
                      LITELLM_MASTER_KEY=SYNTHETIC_KEY,
                      OLLAMA_BASE_URL=sentinel), \
                mock.patch.object(config, "GENERATION_PROVIDER", PROXY), \
                mock.patch.object(egress, "_grants", None), \
                mock.patch.object(providers, "complete_text",
                                  return_value="ok") as complete:
            generator._complete([{"role": "user", "content": "q"}])
        self.assertEqual(complete.call_args.args[0].base_url,
                         config.GENERATION_BASE_URL)
        self.assertNotEqual(complete.call_args.args[0].base_url, sentinel)

    def test_legacy_ollama_selection_keeps_its_base_url(self) -> None:
        grants = frozenset({("prompt", "ollama", "answer")})
        with env_vars(GENERATION_PROVIDER="ollama",
                      GENERATION_MODEL="legacy-model",
                      OLLAMA_BASE_URL="http://ollama.invalid:11434"), \
                mock.patch.object(egress, "_grants", grants), \
                mock.patch.object(providers, "complete_text",
                                  return_value="ok") as complete:
            generator._complete([{"role": "user", "content": "q"}])
        adapter = complete.call_args.args[0]
        self.assertEqual(adapter.provider, "ollama")
        self.assertEqual(adapter.base_url, "http://ollama.invalid:11434")

    def test_missing_proxy_key_fails_loud_without_calling(self) -> None:
        with env_vars(GENERATION_PROVIDER=PROXY,
                      GENERATION_MODEL="m",
                      LITELLM_MASTER_KEY=None), \
                mock.patch.object(providers, "complete_text") as complete:
            with self.assertRaises(RuntimeError) as caught:
                generator._complete([{"role": "user", "content": "q"}])
        self.assertIn("LITELLM_MASTER_KEY", str(caught.exception))
        complete.assert_not_called()


class ReasoningContentTest(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(
            egress, "_grants",
            frozenset({("prompt", "synthetic", "answer")}))
        patcher.start()
        self.addCleanup(patcher.stop)
        self._env = env_vars(GENERATION_PROVIDER="synthetic",
                             GENERATION_MODEL="m")
        self._env.__enter__()
        self.addCleanup(self._env.__exit__, None, None, None)

    def test_reasoning_content_never_becomes_the_answer(self) -> None:
        with mock.patch.object(
                providers, "completion",
                return_value=_response(content="Final [1].",
                                       reasoning="hidden chain of thought")):
            answer = generator._complete(
                [{"role": "user", "content": "q"}])
        self.assertEqual(answer, "Final [1].")
        self.assertNotIn("hidden chain", answer)

    def test_reasoning_only_response_fails_loud(self) -> None:
        with mock.patch.object(
                providers, "completion",
                return_value=_response(content=None,
                                       reasoning="hidden chain of thought")):
            with self.assertRaises(RuntimeError) as caught:
                generator._complete([{"role": "user", "content": "q"}])
        self.assertIn("empty content", str(caught.exception))
        self.assertNotIn("hidden chain", str(caught.exception))


class MaxTokensBudgetTest(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(
            egress, "_grants",
            frozenset({("prompt", "synthetic", "answer")}))
        patcher.start()
        self.addCleanup(patcher.stop)
        self._env = env_vars(GENERATION_PROVIDER="synthetic",
                             GENERATION_MODEL="m")
        self._env.__enter__()
        self.addCleanup(self._env.__exit__, None, None, None)

    def test_buffered_call_carries_the_configured_budget(self) -> None:
        with mock.patch.object(config, "GENERATION_MAX_TOKENS", 321), \
                mock.patch.object(providers, "complete_text",
                                  return_value="ok") as complete:
            generator._complete([{"role": "user", "content": "q"}])
        self.assertEqual(complete.call_args.kwargs["max_tokens"], 321)

    def test_streaming_call_carries_the_configured_budget(self) -> None:
        sink = mock.Mock()
        token = generator._STREAM_SINK.set(sink)
        self.addCleanup(generator._STREAM_SINK.reset, token)
        with mock.patch.object(config, "GENERATION_MAX_TOKENS", 777), \
                mock.patch.object(providers, "stream_chat_completion",
                                  return_value=iter(["ok [1]"])) as stream:
            generator._complete([{"role": "user", "content": "q"}],
                                _streamable=True)
        self.assertEqual(stream.call_args.kwargs["max_tokens"], 777)


class ProxySecretTest(unittest.TestCase):
    def test_proxy_key_is_excluded_from_prompts_and_errors(self) -> None:
        grants = frozenset({("prompt", PROXY, "answer")})
        with env_vars(GENERATION_PROVIDER=PROXY,
                      GENERATION_MODEL="deepseek-v4.1-flash",
                      LITELLM_MASTER_KEY=SYNTHETIC_KEY), \
                mock.patch.object(egress, "_grants", grants), \
                mock.patch.object(providers, "complete_text",
                                  return_value="ok") as complete:
            with self.assertRaises(egress.EgressDenied) as caught:
                generator._complete([
                    {"role": "user", "content": f"leak {SYNTHETIC_KEY}"}])
        self.assertNotIn(SYNTHETIC_KEY, str(caught.exception))
        complete.assert_not_called()

    def test_proxy_key_is_a_declared_secret(self) -> None:
        with env_vars(LITELLM_MASTER_KEY=SYNTHETIC_KEY):
            with self.assertRaises(egress.EgressDenied):
                egress.assert_no_secrets(f"payload {SYNTHETIC_KEY}")
            egress.assert_no_secrets("clean payload")


class RebuildCloudGrantTest(unittest.TestCase):
    @staticmethod
    def _grants(approved):
        with mock.patch.object(
                config, "EGRESS_REBUILD_CLOUD_APPROVED", approved):
            return egress.default_generation_grants()

    def test_approved_proxy_grant_covers_rebuilt_purposes(self) -> None:
        grants = self._grants(True)
        expected = {(data_class, PROXY, purpose)
                    for data_class in ("prompt", "history")
                    for purpose in ("answer", "retry", "condense", "nlu")}
        expected |= {("company_content", PROXY, purpose)
                     for purpose in ("answer", "retry", "nlu")}
        # Phase 5: the independent RAGAS judge transmits under eval/evaluate.
        expected |= {("eval", PROXY, "evaluate")}
        self.assertTrue(expected <= grants)
        with mock.patch.object(egress, "_grants", grants):
            for data_class, provider, purpose in expected:
                egress.check(data_class, provider, purpose,
                             "synthetic payload")

    def test_unused_grants_are_not_carried(self) -> None:
        # Over-grants widen what could leave the box with no caller needing
        # it: company content is never condensed, and only the eval data
        # class may use the evaluate purpose.
        grants = self._grants(True)
        self.assertNotIn(("company_content", PROXY, "condense"), grants)
        self.assertIn(("eval", PROXY, "evaluate"), grants)
        for data_class in ("prompt", "history", "company_content"):
            self.assertNotIn((data_class, PROXY, "evaluate"), grants)

    def test_grant_absent_when_not_approved(self) -> None:
        grants = self._grants(False)
        self.assertFalse(any(provider == PROXY
                             for _cls, provider, _purpose in grants))
        with mock.patch.object(egress, "_grants", grants):
            with self.assertRaises(egress.EgressDenied):
                egress.check("prompt", PROXY, "answer", "synthetic")

    def test_other_cloud_providers_remain_denied(self) -> None:
        grants = self._grants(True)
        for provider in ("openai", "anthropic", "gemini", "openrouter",
                         "deepseek", "groq", "custom_openai"):
            self.assertFalse(any(entry == provider
                                 for _cls, entry, _purpose in grants))
            with mock.patch.object(egress, "_grants", grants):
                with self.assertRaises(egress.EgressDenied):
                    egress.check("prompt", provider, "answer", "synthetic")

    def test_secrets_excluded_even_under_the_grant(self) -> None:
        grants = self._grants(True)
        with env_vars(LITELLM_MASTER_KEY=SYNTHETIC_KEY), \
                mock.patch.object(egress, "_grants", grants):
            egress.check("prompt", PROXY, "answer", "clean payload")
            with self.assertRaises(egress.EgressDenied):
                egress.check("prompt", PROXY, "answer",
                             f"payload {SYNTHETIC_KEY}")

    def test_live_result_answer_is_not_granted(self) -> None:
        # SECURITY.md: live ERP results need recorded owner approval before a
        # cloud transmission; none is recorded, so the grant excludes them.
        with mock.patch.object(egress, "_grants", self._grants(True)):
            for purpose in ("answer", "retry"):
                with self.assertRaises(egress.EgressDenied):
                    egress.check("live_result", PROXY, purpose, "synthetic")


# Every (data_class, purpose) the rebuilt flow can hand to a provider: the
# call sites in orchestrator.py / rag/generator.py plus every pair the rebuild
# grant covers. A new call site with a new pair must update this table, which
# forces an explicit granted-or-refused decision instead of leaving it
# unclassified. Local embedding (embedding/local/embed) never leaves the box,
# so it is outside this cloud-grant table.
REBUILT_TRANSMISSIONS = frozenset({
    # Granted: RAG answer, corrective retries, condensation and NLU.
    ("prompt", "answer"), ("prompt", "retry"), ("prompt", "condense"),
    ("prompt", "nlu"),
    ("history", "answer"), ("history", "retry"), ("history", "condense"),
    ("history", "nlu"),
    # Company content rides answer/retry/NLU only: condense carries prompt
    # and history, so a company_content/condense pair has no call site.
    ("company_content", "answer"), ("company_content", "retry"),
    ("company_content", "nlu"),
    # The independent RAGAS judge (evaluation/ragas_glm.py) transmits the
    # eval data class with the evaluate purpose.
    ("eval", "evaluate"),
    # REFUSED pending recorded owner approval (SECURITY.md): live ERP
    # results for answering/retrying ...
    ("live_result", "answer"), ("live_result", "retry"),
    # ... and write-intent extraction over any class present in the turn.
    ("prompt", "write_intent"), ("history", "write_intent"),
    ("company_content", "write_intent"), ("live_result", "write_intent"),
})

# Transmissions that must stay refused until the owner records an approval
# for them (they are never silently dropped or downgraded).
REFUSED_PENDING_APPROVAL = frozenset({
    ("live_result", "answer"), ("live_result", "retry"),
    ("prompt", "write_intent"), ("history", "write_intent"),
    ("company_content", "write_intent"), ("live_result", "write_intent"),
})


class RebuildGrantCompletenessTest(unittest.TestCase):
    def test_every_transmission_is_granted_or_explicitly_refused(self) -> None:
        grants = RebuildCloudGrantTest._grants(True)
        granted = {(data_class, purpose)
                   for data_class, provider, purpose in grants
                   if provider == PROXY}
        # The grant itself is pinned: any over-grant (a new class or purpose)
        # fails here and must be justified by an owner approval.
        self.assertEqual(granted, {
            (data_class, purpose)
            for data_class in ("prompt", "history")
            for purpose in ("answer", "retry", "condense", "nlu")
        } | {("company_content", purpose)
             for purpose in ("answer", "retry", "nlu")}
        | {("eval", "evaluate")})
        # No pair is unclassified: everything not granted is on the explicit
        # refused list, and nothing on it is granted.
        self.assertEqual(REBUILT_TRANSMISSIONS - granted,
                         REFUSED_PENDING_APPROVAL)
        self.assertFalse(REFUSED_PENDING_APPROVAL & granted)
        for data_class, purpose in sorted(REBUILT_TRANSMISSIONS):
            with self.subTest(data_class=data_class, purpose=purpose), \
                    mock.patch.object(egress, "_grants", grants):
                if (data_class, purpose) in REFUSED_PENDING_APPROVAL:
                    with self.assertRaises(egress.EgressDenied):
                        egress.check(data_class, PROXY, purpose, "synthetic")
                else:
                    egress.check(data_class, PROXY, purpose, "synthetic")


class RebuildTransmissionRecordingTest(unittest.TestCase):
    """The triples the real call sites reach are all classified by the table.

    ``egress.check`` records every (data_class, provider, purpose) it sees;
    this test drives the RAG answer, NLU, condensation, ERPNext answer and
    write-intent flows through their real entry points (transport faked) and
    asserts nothing unclassified escaped. The static table alone could drift
    from the call sites; this pins it to what actually runs.
    """

    ANSWER_CHUNK = {"text": "invoice payment terms", "title": "T",
                    "section": "S", "source_type": "erpnext_docs"}
    COMPANY_CHUNK = {"text": "runbook deployment notes", "title": "C",
                     "section": "S", "source_type": "company_doc"}

    def setUp(self) -> None:
        patcher = mock.patch.object(
            config, "EGRESS_REBUILD_CLOUD_APPROVED", True)
        patcher.start()
        self.addCleanup(patcher.stop)
        egress.reset_used_transmissions()
        self.addCleanup(egress.reset_used_transmissions)
        env = env_vars(GENERATION_PROVIDER=PROXY,
                       GENERATION_MODEL="deepseek-v4.1-flash",
                       LITELLM_MASTER_KEY=SYNTHETIC_KEY)
        env.__enter__()
        self.addCleanup(env.__exit__, None, None, None)
        patcher = mock.patch.object(
            egress, "_grants", egress.default_generation_grants())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_used_transmissions_are_a_subset_of_the_table(self) -> None:
        with mock.patch.object(providers, "complete_text",
                               return_value="Answer [1]."):
            generator.generate_answer("how do I create an invoice?",
                                      [dict(self.ANSWER_CHUNK)])
            generator.generate_answer(
                "how do I create an invoice?", [dict(self.COMPANY_CHUNK)],
                history=[{"role": "user", "content": "prior question"}])
        with mock.patch.object(
                providers, "complete_text",
                return_value=json.dumps({"kind": "task", "subtype": None,
                                         "topic": None,
                                         "context_dependency": "none",
                                         "confidence": 1.0})):
            orchestrator._understand_with_llm("how do I create an invoice?",
                                              None)
        with mock.patch.object(providers, "complete_text",
                               return_value="rewritten invoice query"):
            generator.condense_followup(
                [{"role": "user", "content": "prior question"}],
                "what about that invoice?")
        with mock.patch.object(providers, "complete_text",
                               return_value="ok"):
            with self.assertRaises(egress.EgressDenied):
                # The live-data answer leg is refused pending owner approval.
                orchestrator.run_erpnext_branch(
                    "show customer C",
                    preextracted={"op": "document", "doctype": "Customer",
                                  "name": "C"},
                    authorized_context={
                        "operation": "document", "doctype": "Customer",
                        "fields_returned": ["name"], "row_count": 1,
                        "data": {"name": "C"}},
                    version_info=orchestrator.unavailable_versions())
            # Write-intent extraction is refused the same way.
            self.assertIsNone(orchestrator.extract_write_intent(
                "create a customer", "Create customer Acme"))
        self.assertEqual(orchestrator.write_intent_egress_denial(),
                         "egress_denied")

        used = egress.used_transmissions()
        self.assertEqual({provider for _, provider, _ in used}, {PROXY})
        self.assertLessEqual(
            {(data_class, purpose)
             for data_class, provider, purpose in used
             if provider == PROXY},
            REBUILT_TRANSMISSIONS)
        # The flows really reached these call sites (a subset assertion on an
        # empty set would pass vacuously).
        for triple in (
                ("prompt", PROXY, "answer"),
                ("history", PROXY, "answer"),
                ("company_content", PROXY, "answer"),
                ("prompt", PROXY, "nlu"),
                ("prompt", PROXY, "condense"),
                ("history", PROXY, "condense"),
                ("live_result", PROXY, "answer"),
                ("prompt", PROXY, "write_intent"),
        ):
            self.assertIn(triple, used)


class LiveDataEgressSurfaceTest(unittest.TestCase):
    """The live-data answer leg has no cloud grant; refusal is a bounded 403.

    Transmitting live ERP results needs owner approval recorded in
    DECISIONS.md (SECURITY.md); none is recorded, so the rebuilt grant omits
    ``live_result`` and the service maps the refusal to a 403 carrying only
    the error code.
    """

    def test_live_result_answer_refusal_is_a_bounded_403(self) -> None:
        from service import main as service_main
        exc = egress.EgressDenied(
            "no grant for live_result/litellm_proxy/answer")
        response = asyncio.run(
            service_main._egress_denied_handler(None, exc))
        self.assertEqual(response.status_code, 403)
        body = response.body.decode()
        self.assertEqual(json.loads(body), {"detail": "egress_denied"})
        self.assertNotIn("live_result", body)


class ModelAllowlistTest(unittest.TestCase):
    def test_default_configuration_passes(self) -> None:
        model_allowlist.assert_model_allowlist()

    def test_non_allowlisted_generation_model_fails(self) -> None:
        with self.assertRaises(model_allowlist.ModelNotAllowed) as ctx:
            model_allowlist.assert_model_allowlist(
                generation_model="qwen3-8b")
        self.assertIn("generation", str(ctx.exception))

    def test_non_allowlisted_judge_model_fails(self) -> None:
        with self.assertRaises(model_allowlist.ModelNotAllowed) as ctx:
            model_allowlist.assert_model_allowlist(judge_model="gpt-4o-mini")
        self.assertIn("judge", str(ctx.exception))

    def test_equal_judge_is_refused(self) -> None:
        with self.assertRaises(model_allowlist.ModelNotAllowed) as ctx:
            model_allowlist.assert_model_allowlist(
                generation_model="deepseek-v4.1-flash",
                judge_model="deepseek-v4.1-flash")
        self.assertIn("self-judge", str(ctx.exception))

    def test_complete_refuses_a_non_allowlisted_proxy_model(self) -> None:
        with env_vars(GENERATION_PROVIDER=PROXY,
                      GENERATION_MODEL="qwen3-8b",
                      LITELLM_MASTER_KEY=SYNTHETIC_KEY), \
                mock.patch.object(egress, "_grants",
                                  frozenset({("prompt", PROXY, "answer")})), \
                mock.patch.object(providers, "complete_text") as complete:
            with self.assertRaises(model_allowlist.ModelNotAllowed):
                generator._complete([{"role": "user", "content": "q"}])
        complete.assert_not_called()

    def test_service_startup_enforces_the_allowlist(self) -> None:
        from service import main as service_main

        async def run_startup():
            async with service_main._lifespan(None):
                pass

        with env_vars(GENERATION_PROVIDER=PROXY), \
                mock.patch.object(service_main,
                                  "assert_model_allowlist") as allow, \
                mock.patch.object(service_main.retrieval,
                                  "get_active_index"):
            asyncio.run(run_startup())
        allow.assert_called_once_with()

    def test_service_startup_boots_the_legacy_rollback_provider(self) -> None:
        # GENERATION_PROVIDER=ollama is the legacy rollback path, not a cloud
        # transmission: the allowlist must not refuse to boot it.
        from service import main as service_main

        async def run_startup():
            async with service_main._lifespan(None):
                pass

        with env_vars(GENERATION_PROVIDER="ollama",
                      GENERATION_MODEL="legacy-model"), \
                mock.patch.object(service_main,
                                  "assert_model_allowlist") as allow, \
                mock.patch.object(service_main.retrieval,
                                  "get_active_index"):
            asyncio.run(run_startup())
        allow.assert_not_called()


class AdapterBudgetForwardingTest(unittest.TestCase):
    @staticmethod
    def _config():
        return ModelConfig(provider=PROXY, model="m",
                           base_url="http://127.0.0.1:49015",
                           api_key=SYNTHETIC_KEY)

    def test_budget_reaches_the_litellm_call(self) -> None:
        with mock.patch.object(providers, "completion",
                               return_value=_response(content="ok")) as comp:
            providers.complete_text(self._config(),
                                    [{"role": "user", "content": "q"}],
                                    max_tokens=99)
        self.assertEqual(comp.call_args.kwargs["max_tokens"], 99)

    def test_invalid_budget_refused(self) -> None:
        for bad in (0, -1, "9", True):
            with self.subTest(value=bad):
                with self.assertRaises(providers.ProviderError):
                    providers.complete_text(self._config(), [],
                                            max_tokens=bad)


if __name__ == "__main__":
    unittest.main()
