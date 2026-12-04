"""Offline tests for Frappe-owned provider connections (owner/site/consent)."""

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"
USER = "owner@example.com"
SITE = "frontend"


class Row:
    def __init__(self, **values):
        for key, value in values.items():
            setattr(self, key, value)


class Doc:
    def __init__(self, doctype, name=None):
        self.doctype = doctype
        self.name = name
        self.owner_user = None
        self.site = None
        self.label = None
        self.provider = None
        self.api_key = None
        self.cloud_consent = 0
        self.consent_prompt = 0
        self.consent_history = 0
        self.consent_company_content = 0
        self.consent_live_result = 0
        self.consent_at = None
        self.active_model = None
        self.last_test_at = None
        self.last_test_status = None
        self.last_sync_at = None
        self.models = []
        self.plain_key = None

    def get(self, key, default=None):
        return getattr(self, key, default)

    def set(self, key, value):
        setattr(self, key, value)

    def append(self, key, value):
        row = Row(**value)
        getattr(self, key).append(row)

    def get_password(self, field):
        if not self.api_key:
            raise Exception("no password")
        return self.api_key

    def save(self, *args, **kwargs):
        return self


class Frappe:
    DoesNotExistError = LookupError

    class _Session:
        user = USER

    class _Local:
        site = SITE

    session = _Session
    local = _Local

    def __init__(self):
        self.docs = {}
        self.settings = Doc("NexMate Settings", "NexMate Settings")
        self.settings.allow_user_model_configs = 1
        self.settings.ollama_base_url = "http://ollama:11434/"
        self.settings.lm_studio_base_url = "http://lm:1234"
        self.settings.litellm_proxy_base_url = "http://proxy:4000"
        self.settings.custom_openai_base_url = ""
        self.utils = types.SimpleNamespace(now=lambda: "2026-11-28 00:00:00")
        self._seq = 0

    def get_doc(self, doctype, name=None, **kwargs):
        if doctype == "NexMate Settings":
            return self.settings
        if name not in self.docs:
            raise self.DoesNotExistError(name)
        return self.docs[name]

    def new_doc(self, doctype):
        self._seq += 1
        doc = Doc(doctype, f"NMC-{self._seq:05d}")
        self.docs[doc.name] = doc
        return doc

    def delete_doc(self, doctype, name, **kwargs):
        self.docs.pop(name, None)

    def get_all(self, doctype, filters=None, fields=None, pluck=None,
                limit=None, order_by=None):
        filters = filters or {}
        rows = []
        for doc in self.docs.values():
            if doc.doctype != doctype:
                continue
            if any(getattr(doc, key, None) != value for key, value in filters.items()
                   if not isinstance(value, tuple)):
                continue
            active = filters.get("active_model")
            if active == ("is", "set") and not doc.active_model:
                continue
            if pluck:
                rows.append(getattr(doc, pluck))
            else:
                rows.append({key: getattr(doc, key, None)
                             for key in (fields or ["name"])})
        return rows[:limit] if limit else rows


class ProviderConfigTest(unittest.TestCase):
    def setUp(self):
        self.frappe = Frappe()
        spec = importlib.util.spec_from_file_location(
            "provider_config_test", APP / "provider_config.py")
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"frappe": self.frappe}):
            spec.loader.exec_module(module)
        self.pc = module

    def connect(self, provider="ollama", key=None, consent=False, name=None,
                label="Local", **classes):
        return self.pc.save_connection(USER, SITE, name, label, provider,
                                       key, consent, False, **classes)

    def test_settings_summary_matrix_and_endpoints(self):
        from rag import providers
        self.assertEqual(set(self.pc.PROVIDERS), set(providers.PROVIDER_KEYS))
        summary = self.pc.settings_summary()
        self.assertTrue(summary["allow_user_configs"])
        self.assertEqual(set(summary["providers"]), set(self.pc.PROVIDERS))
        self.assertTrue(summary["providers"]["litellm_proxy"]["base_configured"])
        self.assertFalse(summary["providers"]["custom_openai"]["base_configured"])
        self.assertTrue(summary["providers"]["anthropic"]["consent_required"])

    def test_one_connection_many_models_and_active_payload(self):
        connection = self.connect()
        self.pc.save_model(USER, SITE, connection["id"], "qwen2.5-coder:7b", "", True)
        self.pc.save_model(USER, SITE, connection["id"], "llama3.1:8b", "Llama", True)
        self.pc.set_active(USER, SITE, connection["id"], "qwen2.5-coder:7b")
        payload = self.pc.active_payload(USER, SITE)
        self.assertEqual(payload["provider"], "ollama")
        self.assertEqual(payload["model"], "qwen2.5-coder:7b")
        self.assertEqual(payload["base_url"], "http://ollama:11434")
        self.assertIsNone(payload["api_key"])
        self.assertFalse(payload["cloud_consent"])
        self.assertEqual(payload["data_classes"], [])

    def test_cloud_key_required_and_consent_defaults_off(self):
        with self.assertRaises(self.pc.ProviderConfigError):
            self.connect("openai", key=None, consent=True)
        result = self.connect("openai", key="sk-secret")
        self.assertTrue(result["has_key"])
        self.assertFalse(result["cloud_consent"])
        self.assertEqual(result["data_classes"], [])
        self.assertFalse(result["consent"]["master"])
        self.assertNotIn("sk-secret", json.dumps(result))

    def test_cloud_per_class_consent_and_revocation(self):
        result = self.connect(
            "openai", key="sk-secret", consent=True,
            consent_prompt=True, consent_company_content=True,
        )
        self.pc.save_model(USER, SITE, result["id"], "gpt-4o-mini", "", True)
        self.pc.set_active(USER, SITE, result["id"], "gpt-4o-mini")
        payload = self.pc.active_payload(USER, SITE)
        self.assertTrue(payload["cloud_consent"])
        self.assertEqual(payload["data_classes"], ["prompt", "company_content"])
        # Turning the master switch off revokes every class on the next call.
        self.pc.save_connection(
            USER, SITE, result["id"], "OpenAI", "openai", None, False, False,
            consent_prompt=True, consent_company_content=True,
        )
        payload = self.pc.active_payload(USER, SITE)
        self.assertFalse(payload["cloud_consent"])
        self.assertEqual(payload["data_classes"], [])
        doc = self.pc._owned(result["id"])
        self.assertEqual(doc.consent_prompt, 0)
        self.assertEqual(doc.consent_company_content, 0)

    def test_local_provider_refuses_key(self):
        with self.assertRaises(self.pc.ProviderConfigError):
            self.connect("ollama", key="sk-x")

    def test_owner_isolation(self):
        result = self.connect()
        previous = self.frappe.session.user
        self.frappe.session.user = "other@example.com"
        try:
            with self.assertRaises(self.pc.NotOwnedConnection):
                self.pc.delete_connection(USER, SITE, result["id"])
        finally:
            self.frappe.session.user = previous

    def test_clear_key_disables_active_model(self):
        result = self.connect("openai", key="sk-secret", consent=True)
        self.pc.save_model(USER, SITE, result["id"], "gpt-4o-mini", "", True)
        self.pc.set_active(USER, SITE, result["id"], "gpt-4o-mini")
        self.assertIsNotNone(self.pc.active_payload(USER, SITE))
        self.pc.save_connection(USER, SITE, result["id"], "OpenAI", "openai",
                                None, True, True)
        self.assertIsNone(self.pc.active_payload(USER, SITE))
        self.assertFalse(self.pc._owned(result["id"]).api_key)

    def test_one_active_across_connections(self):
        first = self.connect()
        second = self.connect(label="Second")
        self.pc.save_model(USER, SITE, first["id"], "a", "", True)
        self.pc.save_model(USER, SITE, second["id"], "b", "", True)
        self.pc.set_active(USER, SITE, first["id"], "a")
        self.pc.set_active(USER, SITE, second["id"], "b")
        self.assertFalse(self.frappe.docs[first["id"]].active_model)
        self.assertEqual(self.frappe.docs[second["id"]].active_model, "b")
        self.pc.set_active(USER, SITE, None, None)
        self.assertFalse(self.frappe.docs[second["id"]].active_model)

    def test_apply_models_preserves_manual_and_choices(self):
        result = self.connect()
        self.pc.save_model(USER, SITE, result["id"], "manual-one", "", False)
        summary = self.pc.apply_models(USER, SITE, result["id"], {
            "ok": True, "code": "connected", "models": ["synced-a", "manual-one"],
        })
        self.assertEqual([m["model_id"] for m in summary["models"]],
                         ["manual-one", "synced-a"])
        self.assertEqual(summary["models"][0]["source"], "manual")
        self.assertFalse(summary["models"][0]["enabled"])

    def test_gate_off_uses_server_default(self):
        result = self.connect()
        self.pc.save_model(USER, SITE, result["id"], "a", "", True)
        self.pc.set_active(USER, SITE, result["id"], "a")
        self.frappe.settings.allow_user_model_configs = 0
        self.assertIsNone(self.pc.active_payload(USER, SITE))

    def test_probe_does_not_require_cloud_consent(self):
        result = self.connect("openai", key="sk-secret")
        payload = self.pc.connection_payload(USER, SITE, result["id"])
        self.assertEqual(payload["provider"], "openai")
        self.assertFalse(payload["cloud_consent"])
        self.assertEqual(payload["api_key"], "sk-secret")
        self.assertNotIn("sk-secret", json.dumps(result))

    def test_missing_admin_endpoint_blocks_connection(self):
        self.frappe.settings.custom_openai_base_url = ""
        result = self.connect("custom_openai", key="sk-x", consent=True)
        self.pc.save_model(USER, SITE, result["id"], "x", "", True)
        self.pc.set_active(USER, SITE, result["id"], "x")
        self.assertIsNone(self.pc.active_payload(USER, SITE))
        with self.assertRaises(self.pc.ProviderConfigError):
            self.pc.connection_payload(USER, SITE, result["id"])


if __name__ == "__main__":
    unittest.main()
