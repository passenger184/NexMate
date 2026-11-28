"""Offline tests for the provider registry and adapter (BYOK upgrade)."""

import json
import types
import unittest
from unittest import mock

import requests

from rag import providers


class _Response:
    def __init__(self, status=200, text=""):
        self.status_code = status
        self.content = text.encode("utf-8")

    def close(self):
        pass


class _Session:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def _config(provider, model="model", base=None, key="sk-test", consent=True):
    return types.SimpleNamespace(provider=provider, model=model, base_url=base,
                                 api_key=key, cloud_consent=consent)


class RegistryTest(unittest.TestCase):
    def test_matrix_keys_and_routes(self):
        self.assertEqual(set(providers.PROVIDER_KEYS), set(providers.PROVIDER_PRESETS))
        self.assertEqual(providers.PROVIDER_PRESETS["groq"].model_string("llama"),
                         "groq/llama")
        self.assertEqual(providers.PROVIDER_PRESETS["ollama"].model_string("qwen"),
                         "ollama_chat/qwen")
        self.assertEqual(providers.PROVIDER_PRESETS["custom_openai"].model_string("x"),
                         "openai/x")

    def test_base_normalization(self):
        v1 = providers.PROVIDER_PRESETS["custom_openai"]
        self.assertEqual(providers.resolve_base(v1, "http://host:1234/"),
                         "http://host:1234/v1")
        self.assertEqual(providers.resolve_base(v1, "http://host:1234/v1/"),
                         "http://host:1234/v1")
        root = providers.PROVIDER_PRESETS["litellm_proxy"]
        self.assertEqual(providers.resolve_base(root, "http://proxy:4000/v1"),
                         "http://proxy:4000")
        self.assertEqual(providers.resolve_base(root, "http://proxy:4000/"),
                         "http://proxy:4000")

    def test_bad_base_refused(self):
        preset = providers.PROVIDER_PRESETS["litellm_proxy"]
        for value in ("", "ftp://x", "http://u:p@x", "http://x?q=1", " http://x"):
            with self.subTest(value=value):
                with self.assertRaises(providers.ProviderError):
                    providers.resolve_base(preset, value)


class ModelsTest(unittest.TestCase):
    def test_openai_models_url_and_bearer(self):
        session = _Session(_Response(200, json.dumps({"data": [
            {"id": "b"}, {"id": "a"}, {"id": "a"}]})))
        with mock.patch.object(providers.requests, "Session", return_value=session):
            models = providers.fetch_available_models(_config("openai"))
        self.assertEqual(models, ("a", "b"))
        url, kwargs = session.calls[0]
        self.assertEqual(url, "https://api.openai.com/v1/models")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sk-test")

    def test_anthropic_headers(self):
        session = _Session(_Response(200, json.dumps({"data": [{"id": "claude"}]})))
        with mock.patch.object(providers.requests, "Session", return_value=session):
            models = providers.fetch_available_models(_config("anthropic"))
        self.assertEqual(models, ("claude",))
        url, kwargs = session.calls[0]
        self.assertEqual(url, "https://api.anthropic.com/v1/models")
        self.assertEqual(kwargs["headers"]["x-api-key"], "sk-test")
        self.assertEqual(kwargs["headers"]["anthropic-version"], "2023-06-01")

    def test_gemini_strips_models_prefix(self):
        session = _Session(_Response(200, json.dumps({"models": [
            {"name": "models/gemini-2.0-flash"},
            {"name": "models/gemini-2.5-pro"}]})))
        with mock.patch.object(providers.requests, "Session", return_value=session):
            models = providers.fetch_available_models(_config("gemini"))
        self.assertEqual(models, ("gemini-2.0-flash", "gemini-2.5-pro"))
        self.assertEqual(session.calls[0][1]["headers"]["x-goog-api-key"], "sk-test")

    def test_ollama_tags_and_local_no_key(self):
        session = _Session(_Response(200, json.dumps({"models": [
            {"name": "qwen2.5-coder:7b"}]})))
        with mock.patch.object(providers.requests, "Session", return_value=session):
            models = providers.fetch_available_models(
                _config("ollama", base="http://ollama:11434", key=None,
                        consent=False))
        self.assertEqual(models, ("qwen2.5-coder:7b",))
        self.assertEqual(session.calls[0][0], "http://ollama:11434/api/tags")
        self.assertNotIn("Authorization", session.calls[0][1]["headers"])

    def test_error_codes(self):
        for status, code in ((401, "invalid_key"), (403, "invalid_key"),
                             (404, "bad_base_url"), (429, "rate_limited"),
                             (500, "provider_error")):
            with self.subTest(status=status):
                session = _Session(_Response(status, "{}"))
                with mock.patch.object(providers.requests, "Session",
                                       return_value=session):
                    check = providers.validate_connection(_config("openai"))
                self.assertFalse(check.ok)
                self.assertEqual(check.code, code)

    def test_timeout_is_unreachable(self):
        session = _Session(_Response(200, "{}"))
        session.get = mock.Mock(side_effect=requests.Timeout())
        with mock.patch.object(providers.requests, "Session", return_value=session):
            check = providers.validate_connection(_config("openai"))
        self.assertEqual((check.ok, check.code), (False, "unreachable"))

    def test_non_json_is_sanitized(self):
        session = _Session(_Response(200, "<html>nope"))
        with mock.patch.object(providers.requests, "Session", return_value=session):
            check = providers.validate_connection(_config("openai"))
        self.assertEqual((check.ok, check.code), (False, "provider_error"))


class CompletionTest(unittest.TestCase):
    def test_groq_uses_native_prefix(self):
        response = types.SimpleNamespace(
            choices=[types.SimpleNamespace(
                message=types.SimpleNamespace(content="ok"))])
        with mock.patch.object(providers, "completion",
                               return_value=response) as call:
            self.assertEqual(providers.complete_text(_config("groq"), []), "ok")
        self.assertEqual(call.call_args.kwargs["model"], "groq/model")

    def test_unknown_provider_refused(self):
        with self.assertRaises(providers.ProviderError):
            providers.complete_text(_config("nope"), [])

    def test_completion_error_mapping(self):
        exc = mock.Mock(status_code=401)
        exc.__str__ = lambda self: "unauthorized"
        self.assertEqual(providers.map_completion_error(exc).code, "invalid_key")
        exc.status_code = 404
        self.assertEqual(providers.map_completion_error(exc).code,
                         "model_not_found")
        exc.status_code = 429
        self.assertEqual(providers.map_completion_error(exc).code, "rate_limited")
        timeout = requests.Timeout()
        self.assertEqual(providers.map_completion_error(timeout).code,
                         "unreachable")


if __name__ == "__main__":
    unittest.main()
