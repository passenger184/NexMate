"""Offline tests for the Knowledge Source registry and its dashboard API.

Frappe is stubbed (see ``frappe_stubs``) and the inference service is mocked:
no bench, database, GPU or network is used. What is therefore NOT covered
here is Frappe's own ORM, DocType permission engine and controller dispatch;
those are exercised only by a live-site run.
"""

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from frappe_stubs import (
    FakeFrappe,
    FakePermissionError,
    FakeValidationError,
    load_module,
)

APP_ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = APP_ROOT
DOCTYPE = "NexMate Knowledge Document"
SERVICE_KEY = "9f81ba760235e4cd7b60a19dca57e8234802bf6159ce743a182b9fdce03657a4"


class KnowledgeRegistryTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.frappe.conf.update({
            "copilot_api_base": "http://inference.invalid:8000",
            "nexmate_service_key": SERVICE_KEY,
        })
        self.frappe.session.user = "operator@example.invalid"
        self.frappe.roles["operator@example.invalid"] = ["NexMate User"]
        self.audit = types.SimpleNamespace(
            record_audit=mock.Mock(return_value={"name": "NMAU-1"}))
        self.package = types.ModuleType("erpnext_ai_copilot")
        self.package.__path__ = []
        self.package.audit = self.audit
        self.registry = load_module(
            "erpnext_ai_copilot.knowledge_registry",
            MODULE_DIR / "knowledge_registry.py",
            {"frappe": self.frappe})
        self.package.knowledge_registry = self.registry
        for name in ("conversations", "doctype_meta", "erpnext_read",
                     "policy_limits", "provider_config"):
            setattr(self.package, name, types.SimpleNamespace())
        self.modules = mock.patch.dict(sys.modules, {
            "frappe": self.frappe,
            "frappe.model": self.frappe.model,
            "frappe.model.document": self.frappe.model.document,
            "erpnext_ai_copilot": self.package,
            "erpnext_ai_copilot.knowledge_registry": self.registry,
        })
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.api = load_module(
            "erpnext_ai_copilot.api", MODULE_DIR / "api.py")
        self.package.api = self.api

    # -- helpers ---------------------------------------------------------

    def _upsert(self, doc_id, **overrides):
        values = dict(
            title="Accounts", source="https://example.invalid/accounts",
            source_type="erpnext_docs", audience="both", version=1,
            chunks=4, hash="a" * 64, site="")
        values.update(overrides)
        return self.registry.upsert_document(doc_id, **values)

    def _seed(self, doc_id, *, name=None, status="active", chunks=1,
              site="", hash="a" * 64, version=1,
              source_type="erpnext_docs"):
        doc = self.frappe.get_doc({
            "doctype": DOCTYPE, "doc_id": doc_id, "title": doc_id,
            "source_type": source_type, "audience": "both",
            "version": version, "chunks": chunks, "status": status,
            "site": site, "hash": hash,
        })
        if name:
            doc.name = name
        return doc.insert()

    def _stored(self, name):
        return self.frappe.store[(DOCTYPE, name)]

    # -- upsert and dedupe ----------------------------------------------

    def test_upsert_creates_one_row_and_updates_in_place(self):
        first = self._upsert("docs/accounts", chunks=4, hash="a" * 64)
        second = self._upsert(
            "docs/accounts", title="Accounts v2", version=2, chunks=9,
            hash="b" * 64)
        self.assertEqual(first, second)
        rows = self.frappe.get_all(
            DOCTYPE, fields=["name", "title", "version", "chunks", "hash"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Accounts v2")
        self.assertEqual(rows[0]["version"], 2)
        self.assertEqual(rows[0]["chunks"], 9)
        self.assertEqual(rows[0]["hash"], "b" * 64)

    def test_unchanged_hash_is_a_no_op(self):
        name = self._upsert("docs/accounts", chunks=4, hash="a" * 64)
        stored = self._stored(name)
        saves = stored.saves
        again = self._upsert("docs/accounts", chunks=99, version=3,
                            hash="a" * 64)
        self.assertEqual(again, name)
        self.assertEqual(stored.get("chunks"), 4)
        self.assertEqual(stored.get("version"), 1)
        self.assertEqual(stored.saves, saves)

    def test_doc_id_is_unique_and_case_sensitive(self):
        self._upsert("Docs/Accounts")
        with self.assertRaises(FakeValidationError) as caught:
            self._upsert("docs/accounts", hash="b" * 64)
        self.assertIn("case", str(caught.exception))
        rows = self.frappe.get_all(DOCTYPE, fields=["name", "doc_id"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["doc_id"], "Docs/Accounts")

    def test_hash_validation_refuses_non_sha256(self):
        for bad in ("A" * 64, "a" * 63, "a" * 65, "g" * 64, 123, " " * 64):
            with self.subTest(hash=bad):
                with self.assertRaises(FakeValidationError):
                    self._upsert("docs/bad-hash", hash=bad)
        self.assertEqual(self.frappe.get_all(DOCTYPE, fields=["name"]), [])
        # An absent hash is allowed (the dedupe no-op then does not apply).
        self._upsert("docs/no-hash", hash="")

    def test_site_required_for_company_rows(self):
        for source_type in ("company_doc", "code"):
            with self.subTest(source_type=source_type):
                with self.assertRaises(FakeValidationError):
                    self._upsert(f"company/{source_type}",
                                 source_type=source_type, site="")
                self._upsert(f"company/{source_type}",
                             source_type=source_type,
                             site="site1.example.invalid")

    # -- status machine ---------------------------------------------------

    def test_status_transitions_and_no_resurrection(self):
        self._seed("docs/active")
        self.registry.mark_superseded("docs/active", 2)
        self.assertEqual(self._stored("NKD-00001").get("status"), "superseded")
        with self.assertRaises(FakeValidationError):
            self.registry.mark_failed("docs/active", "late failure")

        self._seed("docs/failed", status="failed")
        self._upsert("docs/failed", hash="b" * 64)
        self.assertEqual(
            self._stored("NKD-00002").get("status"), "active")

        self._seed("docs/deleted")
        self.registry.mark_deleted("docs/deleted", storage_confirmed=True)
        self.assertEqual(self._stored("NKD-00003").get("status"), "deleted")
        for action in (
            lambda: self._upsert("docs/deleted", hash="b" * 64),
            lambda: self.registry.mark_failed("docs/deleted", "x"),
            lambda: self.registry.mark_superseded("docs/deleted", 1),
        ):
            with self.assertRaises(FakeValidationError):
                action()

    def test_mark_deleted_refuses_without_storage_confirmation(self):
        self._seed("docs/keep")
        with self.assertRaises(FakeValidationError):
            self.registry.mark_deleted("docs/keep", storage_confirmed=False)
        with self.assertRaises(FakeValidationError):
            self.registry.mark_deleted("docs/keep")
        self.assertEqual(self._stored("NKD-00001").get("status"), "active")
        self.registry.mark_deleted("docs/keep", storage_confirmed=True)
        self.assertEqual(self._stored("NKD-00001").get("status"), "deleted")

    def test_version_cannot_decrease(self):
        self._seed("docs/v", version=5)
        with self.assertRaises(FakeValidationError):
            self._upsert("docs/v", version=4, hash="b" * 64)

    # -- inference service actions ---------------------------------------

    def test_delete_source_keeps_row_active_when_service_fails(self):
        self._seed("docs/keep")
        with mock.patch.object(
                self.registry, "_service_request",
                side_effect=self.registry.KnowledgeServiceError(
                    "Inference service unreachable.")):
            result = self.registry.delete_source("docs/keep")
        self.assertFalse(result["ok"])
        stored = self._stored("NKD-00001")
        self.assertEqual(stored.get("status"), "active")
        self.assertEqual(stored.get("failure_reason"),
                         "Inference service unreachable.")
        audit = self.audit.record_audit.call_args.kwargs
        self.assertEqual(audit["outcome"], "failed")
        self.assertEqual(audit["details"]["action"], "knowledge_delete")

    def test_delete_source_marks_deleted_after_service_confirmation(self):
        self._seed("docs/gone")
        with mock.patch.object(
                self.registry, "_service_request",
                return_value={"deleted_rows": 7,
                              "generation": "gen-2"}) as service:
            result = self.registry.delete_source("docs/gone")
        service.assert_called_once_with(
            self.registry.DELETE_PATH, {"doc_id": "docs/gone"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "deleted")
        self.assertEqual(self._stored("NKD-00001").get("status"), "deleted")

    def test_reindex_service_failure_is_reported(self):
        self._seed("docs/reindex")
        with mock.patch.object(
                self.registry, "_service_request",
                side_effect=self.registry.KnowledgeServiceError("http_422")):
            result = self.registry.request_reindex("docs/reindex")
        self.assertFalse(result["ok"])
        self.assertEqual(self._stored("NKD-00001").get("status"), "active")
        self.assertEqual(
            self._stored("NKD-00001").get("failure_reason"), "http_422")

    def test_service_request_requires_gateway_configuration(self):
        self.package.api = types.SimpleNamespace(
            _inference_base=lambda: None, _valid_key=lambda key: True)
        with self.assertRaises(self.registry.KnowledgeServiceError):
            self.registry._service_request(
                self.registry.DELETE_PATH, {"doc_id": "docs/x"})

    def test_audit_events_are_metadata_only(self):
        self._seed("docs/audited")
        with mock.patch.object(
                self.registry, "_service_request",
                return_value={"deleted_rows": 1}):
            self.registry.delete_source("docs/audited")
        self.audit.record_audit.assert_called_once()
        kwargs = self.audit.record_audit.call_args.kwargs
        self.assertEqual(kwargs["correlation"], "nexmate-knowledge")
        self.assertEqual(kwargs["action"], "security_event")
        self.assertEqual(kwargs["outcome"], "success")
        self.assertEqual(kwargs["target"], DOCTYPE)
        self.assertEqual(kwargs["details"], {
            "doc_id": "docs/audited", "action": "knowledge_delete",
            "outcome": "success"})

    # -- dashboard ---------------------------------------------------------

    def test_dashboard_counts_and_filters_by_site(self):
        self._seed("pub/doc", name="NKD-00001", chunks=4, site="")
        self._seed("mine/doc", name="NKD-00002", chunks=6,
                   site="site1.example.invalid")
        self._seed("theirs/doc", name="NKD-00003", chunks=100,
                   site="other.example.invalid")
        self._seed("mine/failed", name="NKD-00004", status="failed",
                   site="site1.example.invalid")
        data = self.registry.dashboard_data()
        self.assertEqual(data["kpis"],
                         {"sources": 2, "chunks": 10, "failed_jobs": 1})
        doc_ids = {row["doc_id"] for row in data["sources"]}
        self.assertEqual(doc_ids, {"pub/doc", "mine/doc", "mine/failed"})
        self.assertNotIn("theirs/doc", doc_ids)

    def test_dashboard_respects_permission_scope(self):
        self._seed("allowed/doc", name="NKD-00001", chunks=3)
        self._seed("hidden/doc", name="NKD-00002", chunks=50)
        self.frappe.permitted = {"NKD-00001"}
        data = self.registry.dashboard_data()
        self.assertEqual(data["kpis"]["sources"], 1)
        self.assertEqual(data["kpis"]["chunks"], 3)
        self.assertEqual([row["doc_id"] for row in data["sources"]],
                         ["allowed/doc"])

    def test_dashboard_refuses_guest(self):
        self.frappe.session.user = "Guest"
        with self.assertRaises(FakePermissionError):
            self.registry.dashboard_data()

    def test_dashboard_is_bounded(self):
        limit = self.registry.MAX_DASHBOARD_ROWS
        for index in range(limit + 1):
            self._seed(f"docs/{index}", name=f"NKD-{index + 1:05d}")
        data = self.registry.dashboard_data()
        self.assertEqual(len(data["sources"]), limit)
        self.assertEqual(data["kpis"]["sources"], limit + 1)
        self.assertEqual(set(data), {"kpis", "sources"})

    # -- realtime progress -------------------------------------------------

    def test_publish_indexing_progress(self):
        self._seed("docs/progress", name="NKD-00001")
        payload = self.registry.publish_indexing_progress(
            "docs/progress", 5, 10)
        self.assertEqual(payload, {"doc_id": "docs/progress", "done": 5,
                                   "total": 10, "percent": 50})
        self.frappe.publish_realtime.assert_called_once_with(
            "nexmate_knowledge_indexing", payload,
            doctype=DOCTYPE, docname="NKD-00001")

    def test_publish_indexing_progress_drops_invalid_ticks(self):
        self._seed("docs/progress", name="NKD-00001")
        for done, total in ((-1, 10), (0, 0), (11, 10), ("1", 10)):
            with self.subTest(done=done, total=total):
                self.assertIsNone(
                    self.registry.publish_indexing_progress(
                        "docs/progress", done, total))
        self.assertIsNone(
            self.registry.publish_indexing_progress("", 0, 10))
        self.frappe.publish_realtime.assert_not_called()

    # -- role bootstrap ----------------------------------------------------

    def test_ensure_knowledge_role_is_idempotent(self):
        self.assertTrue(self.registry.ensure_knowledge_role())
        self.assertTrue(self.frappe.db.exists("Role", "NexMate User"))
        self.assertFalse(self.registry.ensure_knowledge_role())

    # -- API guard ---------------------------------------------------------

    def test_api_refuses_guest(self):
        self.frappe.session.user = "Guest"
        with self.assertRaises(FakePermissionError):
            self.api.knowledge_dashboard()

    def test_api_refuses_caller_without_knowledge_role(self):
        user = "employee@example.invalid"
        self.frappe.session.user = user
        self.frappe.roles[user] = ["Employee"]
        with self.assertRaises(FakePermissionError):
            self.api.knowledge_dashboard()

    def test_api_guard_runs_before_the_registry(self):
        user = "employee@example.invalid"
        self.frappe.session.user = user
        self.frappe.roles[user] = ["Employee"]
        with mock.patch.object(self.registry, "dashboard_data") as dashboard:
            with self.assertRaises(FakePermissionError):
                self.api.knowledge_dashboard()
        dashboard.assert_not_called()

    def test_api_allows_system_manager_and_nexmate_role(self):
        for role in ("System Manager", "NexMate User"):
            with self.subTest(role=role):
                self.frappe.roles["operator@example.invalid"] = [role]
                with mock.patch.object(
                        self.registry, "dashboard_data",
                        return_value={"kpis": {}}) as dashboard:
                    self.assertEqual(
                        self.api.knowledge_dashboard(), {"kpis": {}})
                dashboard.assert_called_once()

    def test_api_actions_validate_doc_id(self):
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
        for method in (self.api.knowledge_reindex,
                       self.api.knowledge_delete,
                       self.api.knowledge_deactivate):
            for bad in ("", "x" * 141, 123, " padded "):
                with self.subTest(method=method.__name__, doc_id=bad):
                    with self.assertRaises(FakeValidationError):
                        method(bad)

    def test_api_actions_delegate_to_the_registry(self):
        self.frappe.roles["operator@example.invalid"] = ["NexMate User"]
        cases = (
            ("request_reindex", self.api.knowledge_reindex),
            ("delete_source", self.api.knowledge_delete),
            ("deactivate_source", self.api.knowledge_deactivate),
        )
        for registry_name, method in cases:
            with self.subTest(registry=registry_name):
                with mock.patch.object(
                        self.registry, registry_name,
                        return_value={"ok": True}) as action:
                    self.assertEqual(
                        method("docs/one"), {"ok": True})
                action.assert_called_once_with("docs/one")


if __name__ == "__main__":
    unittest.main()
