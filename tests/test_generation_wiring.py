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

import unittest
from contextlib import contextmanager
from unittest import mock

import config
from rag import egress, generator, providers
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
        with env_vars(GENERATION_PROVIDER=PROXY, GENERATION_MODEL="m",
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
                    for data_class in ("prompt", "history", "company_content")
                    for purpose in ("answer", "retry", "condense", "nlu")}
        expected.add(("eval", PROXY, "evaluate"))
        self.assertTrue(expected <= grants)
        with mock.patch.object(egress, "_grants", grants):
            for data_class, provider, purpose in expected:
                egress.check(data_class, provider, purpose,
                             "synthetic payload")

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
