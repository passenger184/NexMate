"""Offline tests for the Knowledge Source registry and its dashboard API.

Frappe is stubbed (see ``frappe_stubs``) and the inference service is mocked:
no bench, database, GPU or network is used. What is therefore NOT covered
here is Frappe's own ORM, DocType permission engine and controller dispatch;
those are exercised only by a live-site run.
"""

import sys
import os
import shutil
import subprocess
import tempfile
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

    def test_delete_source_marks_failed_when_service_fails(self):
        self._seed("docs/keep")
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
        with mock.patch.object(
                self.registry, "_service_request",
                side_effect=self.registry.KnowledgeServiceError(
                    "Inference service unreachable.")):
            result = self.registry.delete_source("docs/keep")
        self.assertFalse(result["ok"])
        stored = self._stored("NKD-00001")
        self.assertEqual(stored.get("status"), "failed")
        self.assertEqual(stored.get("failure_reason"),
                         "Inference service unreachable.")
        self.assertEqual(self.registry.dashboard_data()["kpis"]["failed_jobs"], 1)
        audit = self.audit.record_audit.call_args.kwargs
        self.assertEqual(audit["outcome"], "failed")
        self.assertEqual(audit["details"]["action"], "knowledge_delete")

    def test_delete_source_marks_deleted_after_service_confirmation(self):
        self._seed("docs/gone")
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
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
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self._stored("NKD-00001").get("status"), "failed")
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
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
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
                         {"sources": 2, "chunks": 10, "failed_jobs": 1,
                          "company_sources": 0})
        doc_ids = {row["doc_id"] for row in data["sources"]}
        self.assertEqual(doc_ids, {"pub/doc", "mine/doc", "mine/failed"})
        self.assertNotIn("theirs/doc", doc_ids)

    def test_dashboard_rows_respect_permission_scope_kpis_are_aggregates(self):
        self._seed("allowed/doc", name="NKD-00001", chunks=3)
        self._seed("hidden/doc", name="NKD-00002", chunks=50)
        self.frappe.permitted = {"NKD-00001"}
        data = self.registry.dashboard_data()
        # Row content stays permission-scoped...
        self.assertEqual([row["doc_id"] for row in data["sources"]],
                         ["allowed/doc"])
        # ...while the KPIs are database aggregates over the site scope.
        self.assertEqual(data["kpis"],
                         {"sources": 2, "chunks": 53, "failed_jobs": 0,
                          "company_sources": 0})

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

    def test_company_sources_kpi_ignores_public_baseline_docs(self):
        self._seed("public/doc", name="NKD-00001", source_type="erpnext_docs")
        data = self.registry.dashboard_data()
        self.assertEqual(data["kpis"]["sources"], 1)
        # Public baseline docs alone must not hide the onboarding prompt.
        self.assertEqual(data["kpis"]["company_sources"], 0)
        self._seed("company/doc", name="NKD-00002", source_type="company_doc",
                   site="site1.example.invalid")
        self._seed("company/code", name="NKD-00003", source_type="code",
                   site="site1.example.invalid")
        self._seed("company/failed", name="NKD-00004", source_type="code",
                   site="site1.example.invalid", status="failed")
        self._seed("other/doc", name="NKD-00005", source_type="company_doc",
                   site="other.example.invalid")
        data = self.registry.dashboard_data()
        # Active company knowledge on this site only; failed and other-site
        # rows do not count.
        self.assertEqual(data["kpis"]["company_sources"], 2)

    # -- realtime progress -------------------------------------------------

    def test_publish_indexing_progress(self):
        payload = self.registry.publish_indexing_progress(
            "docs/progress", 5, 10)
        self.assertEqual(payload, {"doc_id": "docs/progress", "done": 5,
                                   "total": 10, "percent": 50})
        self.frappe.publish_realtime.assert_called_once_with(
            "nexmate_knowledge_indexing", payload,
            user="operator@example.invalid")
        self.registry.publish_indexing_progress(
            "docs/progress", 1, 4, user="worker@example.invalid")
        self.assertEqual(
            self.frappe.publish_realtime.call_args.kwargs["user"],
            "worker@example.invalid")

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


    # -- registry sync -----------------------------------------------------

    def _source(self, doc_id, **overrides):
        row = {
            "doc_id": doc_id, "source_type": "erpnext_docs", "site": "",
            "visibility": "company", "audience": "both",
            "erpnext_version": "16", "chunks": 1, "hash": "a" * 64,
        }
        row.update(overrides)
        return row

    def test_sync_mirrors_generation_and_kpis_match(self):
        self._seed("docs/keep", name="NKD-00001", chunks=3,
                   hash="a" * 64, version=2)
        self._seed("docs/gone", name="NKD-00002")
        page = {"generation": "gen-2", "total": 3, "sources": [
            self._source("docs/keep", chunks=5, hash="b" * 64),
            self._source("docs/new", source_type="company_doc",
                         site="site1.example.invalid", audience="employee",
                         chunks=2, hash="c" * 64),
            self._source("docs/new2", chunks=7, hash="d" * 64),
        ]}
        with mock.patch.object(self.registry, "_service_get",
                               return_value=page):
            result = self.registry.sync_registry_from_service()
        self.assertTrue(result["ok"])
        self.assertEqual(result["generation"], "gen-2")
        self.assertEqual(
            (result["created"], result["updated"], result["deleted"]),
            (2, 1, 1))
        data = self.registry.dashboard_data()
        self.assertEqual(data["kpis"],
                         {"sources": 3, "chunks": 14, "failed_jobs": 0,
                          "company_sources": 1})
        self.assertEqual(self._stored("NKD-00001").get("version"), 3)
        self.assertEqual(self._stored("NKD-00001").get("chunks"), 5)
        self.assertEqual(self._stored("NKD-00002").get("status"), "deleted")

    def test_sync_paginates_until_total(self):
        pages = [
            {"generation": "gen-2", "total": 3, "sources": [
                self._source("a"), self._source("b")]},
            {"generation": "gen-2", "total": 3, "sources": [
                self._source("c")]},
        ]
        with mock.patch.object(self.registry, "_service_get",
                               side_effect=pages) as service:
            result = self.registry.sync_registry_from_service()
        self.assertEqual(result["created"], 3)
        self.assertEqual(
            [call.args[1]["offset"] for call in service.call_args_list],
            [0, 2])

    def test_sync_never_deletes_after_an_incomplete_scan(self):
        self._seed("docs/keep", name="NKD-00001")
        pages = [
            {"generation": "gen-2", "total": 2, "sources": [
                self._source("docs/other")]},
            {"generation": "gen-2", "total": 2, "sources": []},
        ]
        with mock.patch.object(self.registry, "_service_get",
                               side_effect=pages):
            result = self.registry.sync_registry_from_service()
        self.assertFalse(result["ok"])
        self.assertEqual(result["deleted"], 0)
        self.assertEqual(self._stored("NKD-00001").get("status"), "active")

    def test_sync_same_hash_refreshes_chunks_without_version_bump(self):
        self._seed("docs/same", name="NKD-00001", chunks=3,
                   hash="a" * 64, version=4)
        page = {"generation": "gen-2", "total": 1, "sources": [
            self._source("docs/same", chunks=9, hash="a" * 64)]}
        with mock.patch.object(self.registry, "_service_get",
                               return_value=page):
            result = self.registry.sync_registry_from_service()
        self.assertEqual(result["updated"], 1)
        stored = self._stored("NKD-00001")
        self.assertEqual(stored.get("version"), 4)
        self.assertEqual(stored.get("chunks"), 9)

    def test_sync_skips_and_never_deletes_another_sites_rows(self):
        self._seed("other/secret", name="NKD-00001",
                   site="other.example.invalid")
        page = {"generation": "gen-2", "total": 1, "sources": [
            self._source("other/secret", site="other.example.invalid")]}
        with mock.patch.object(self.registry, "_service_get",
                               return_value=page):
            result = self.registry.sync_registry_from_service()
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(self._stored("NKD-00001").get("status"), "active")

    def test_sync_reports_service_failure(self):
        with mock.patch.object(
                self.registry, "_service_get",
                side_effect=self.registry.KnowledgeServiceError("http_503")):
            result = self.registry.sync_registry_from_service()
        self.assertFalse(result["ok"])
        self.assertEqual(result["detail"], "http_503")
        self.assertEqual(result["deleted"], 0)

    def test_service_get_requires_gateway_configuration(self):
        self.package.api = types.SimpleNamespace(
            _inference_base=lambda: None, _valid_key=lambda key: True)
        with self.assertRaises(self.registry.KnowledgeServiceError):
            self.registry._service_get(self.registry.SOURCES_PATH)

    # -- chunk viewer ------------------------------------------------------

    def test_fetch_chunks_is_bounded(self):
        self._seed("docs/chunky")
        data = {"doc_id": "docs/chunky", "total": 7, "chunks": [
            {"section": "H1 > H2", "url_or_path": "docs/a.md",
             "preview": "x" * 2000},
            {"section": None, "url_or_path": 12, "preview": "ok"},
        ]}
        with mock.patch.object(self.registry, "_service_get",
                               return_value=data) as service:
            result = self.registry.fetch_chunks("docs/chunky", 5)
        self.assertTrue(result["ok"])
        self.assertEqual(result["total"], 7)
        self.assertEqual(len(result["chunks"]), 2)
        self.assertLessEqual(len(result["chunks"][0]["preview"]),
                             self.registry.MAX_PREVIEW_CHARS)
        self.assertEqual(result["chunks"][1]["section"], "")
        self.assertEqual(result["chunks"][1]["url_or_path"], "")
        service.assert_called_once_with(
            self.registry.CHUNKS_PATH, {"doc_id": "docs/chunky", "limit": 5})

    def test_fetch_chunks_404_is_no_chunks(self):
        self._seed("docs/empty")
        with mock.patch.object(self.registry, "_service_get",
                               return_value=None):
            result = self.registry.fetch_chunks("docs/empty")
        self.assertEqual(result, {"ok": True, "doc_id": "docs/empty",
                                  "total": 0, "chunks": []})

    def test_fetch_chunks_service_failure_is_reported(self):
        self._seed("docs/broken")
        with mock.patch.object(
                self.registry, "_service_get",
                side_effect=self.registry.KnowledgeServiceError("http_503")):
            result = self.registry.fetch_chunks("docs/broken")
        self.assertFalse(result["ok"])
        self.assertEqual(result["detail"], "http_503")
        self.assertEqual(result["chunks"], [])

    # -- deactivate and reindex --------------------------------------------

    def test_deactivate_deletes_chunks_first_then_supersedes(self):
        self._seed("docs/off")
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
        calls = []

        def service(path, payload, **kwargs):
            calls.append((path, payload))
            return {"deleted_rows": 3, "generation": "gen-2"}

        with mock.patch.object(self.registry, "_service_request",
                               side_effect=service):
            result = self.registry.deactivate_source("docs/off")
        self.assertEqual(calls, [(self.registry.DELETE_PATH,
                                  {"doc_id": "docs/off"})])
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "superseded")
        self.assertEqual(self._stored("NKD-00001").get("status"), "superseded")

    def test_deactivate_failure_marks_failed_and_kpi(self):
        self._seed("docs/off")
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
        with mock.patch.object(
                self.registry, "_service_request",
                side_effect=self.registry.KnowledgeServiceError("http_503")):
            result = self.registry.deactivate_source("docs/off")
        self.assertFalse(result["ok"])
        stored = self._stored("NKD-00001")
        self.assertEqual(stored.get("status"), "failed")
        self.assertEqual(stored.get("failure_reason"), "http_503")
        self.assertEqual(
            self.registry.dashboard_data()["kpis"]["failed_jobs"], 1)

    def test_reindex_refreshes_row_from_service(self):
        self._seed("docs/reindex", chunks=3, version=1)
        with mock.patch.object(
                self.registry, "_service_request",
                return_value={"generation": "gen-2", "rows": 4}), \
                mock.patch.object(
                    self.registry, "_service_get",
                    return_value={"total": 4}) as chunks_get:
            result = self.registry.request_reindex("docs/reindex")
        self.assertTrue(result["ok"])
        self.assertIn("generation=gen-2", result["detail"])
        self.assertIn("rows=4", result["detail"])
        chunks_get.assert_called_once_with(
            self.registry.CHUNKS_PATH, {"doc_id": "docs/reindex", "limit": 1})
        stored = self._stored("NKD-00001")
        self.assertEqual(stored.get("status"), "active")
        self.assertEqual(stored.get("version"), 2)
        self.assertEqual(stored.get("chunks"), 4)

    # -- bounded dashboard query -------------------------------------------

    def test_dashboard_query_is_bounded_and_site_filtered(self):
        for index in range(3):
            self._seed(f"docs/{index}", name=f"NKD-{index + 1:05d}",
                       chunks=index + 1)
        with mock.patch.object(self.frappe, "get_list",
                               wraps=self.frappe.get_list) as listing:
            data = self.registry.dashboard_data()
        self.assertEqual(listing.call_args.kwargs["limit"],
                         self.registry.MAX_DASHBOARD_QUERY_ROWS)
        self.assertEqual(listing.call_args.kwargs["filters"],
                         {"site": ["in", ["", "site1.example.invalid"]]})
        self.assertEqual(data["kpis"],
                         {"sources": 3, "chunks": 6, "failed_jobs": 0,
                          "company_sources": 0})

    # -- onboarding --------------------------------------------------------

    def test_validate_codebase_location_local(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        self.frappe.conf["nexmate_code_source_roots"] = [root]
        self.assertEqual(
            self.registry.validate_codebase_location("local", root),
            os.path.realpath(root))
        outside = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))
        link = os.path.join(root, "escape")
        os.symlink(outside, link)
        for bad in ("relative/path", os.path.join(root, "missing"),
                    link, 123, ""):
            with self.subTest(location=bad):
                with self.assertRaises(FakeValidationError):
                    self.registry.validate_codebase_location("local", bad)

    def test_validate_codebase_location_github(self):
        url = "https://github.com/org/repo"
        public = [(2, 1, 6, "", ("140.82.112.3", 443))]
        with mock.patch.object(self.registry.socket, "getaddrinfo",
                               return_value=public):
            self.assertEqual(
                self.registry.validate_codebase_location("github", url), url)
        for bad in ("http://github.com/org/repo",
                    "https://user:pass@github.com/org/repo",
                    "ftp://github.com/org/repo", "https://", "not a url"):
            with self.subTest(location=bad):
                with self.assertRaises(FakeValidationError):
                    self.registry.validate_codebase_location("github", bad)
        with self.assertRaises(FakeValidationError):
            self.registry.validate_codebase_location("dropbox", url)

    def test_onboarding_api_derives_site_from_the_session(self):
        root = self._code_tree(1)
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
        self.frappe.form_dict = {
            "cmd": "erpnext_ai_copilot.api.knowledge_index_codebase",
            "kind": "local", "location": root, "site": "other.example.invalid",
        }
        with self.assertRaises(FakeValidationError):
            self.api.knowledge_index_codebase("local", root)
        self.frappe.form_dict = {"cmd": "erpnext_ai_copilot.api.knowledge_index_codebase"}
        with mock.patch.object(
                self.registry, "enqueue_codebase_index",
                return_value={"ok": True, "job_id": "job-1"}) as enqueue:
            result = self.api.knowledge_index_codebase("local", root)
        self.assertEqual(result["job_id"], "job-1")
        enqueue.assert_called_once_with(
            "local", os.path.realpath(root), "site1.example.invalid",
            "operator@example.invalid")

    def test_onboarding_api_is_system_manager_only(self):
        root = self._code_tree(1)
        self.frappe.roles["operator@example.invalid"] = ["NexMate User"]
        with mock.patch.object(self.registry, "enqueue_codebase_index") as enqueue:
            with self.assertRaises(FakePermissionError):
                self.api.knowledge_index_codebase("local", root)
        enqueue.assert_not_called()

    def test_local_codebase_must_be_inside_a_configured_root(self):
        inside = self._code_tree(1)
        outside = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))
        self.frappe.conf["nexmate_code_source_roots"] = [inside]
        self.assertEqual(
            self.registry.validate_codebase_location("local", inside),
            os.path.realpath(inside))
        with self.assertRaises(FakeValidationError):
            self.registry.validate_codebase_location("local", outside)

    def test_github_host_must_be_allowlisted(self):
        public = [(2, 1, 6, "", ("140.82.112.3", 443))]
        self.frappe.conf["nexmate_code_github_hosts"] = ["github.com"]
        with mock.patch.object(self.registry.socket, "getaddrinfo",
                               return_value=public):
            self.registry.validate_codebase_location(
                "github", "https://github.com/org/repo")
        with self.assertRaises(FakeValidationError):
            self.registry.validate_codebase_location(
                "github", "https://evil.example/org/repo")

    def test_github_host_must_not_resolve_private(self):
        self.frappe.conf["nexmate_code_github_hosts"] = ["github.com"]
        for address in ("127.0.0.1", "10.1.2.3", "169.254.169.254",
                        "192.168.1.10", "::1", "fd00::1"):
            with self.subTest(address=address):
                resolved = [(2, 1, 6, "", (address, 443))]
                with mock.patch.object(self.registry.socket, "getaddrinfo",
                                       return_value=resolved):
                    with self.assertRaises(FakeValidationError):
                        self.registry.validate_codebase_location(
                            "github", "https://github.com/org/repo")

    def test_github_host_resolution_failure_is_refused(self):
        with mock.patch.object(self.registry.socket, "getaddrinfo",
                               side_effect=OSError("no dns")):
            with self.assertRaises(FakeValidationError):
                self.registry.validate_codebase_location(
                    "github", "https://github.com/org/repo")

    def test_enqueue_codebase_index_uses_the_long_queue(self):
        result = self.registry.enqueue_codebase_index(
            "local", "/tmp/source", "site1.example.invalid",
            requesting_user="operator@example.invalid")
        self.assertEqual(result["job_id"], "job-1")
        args, kwargs = self.frappe.enqueue.call_args
        self.assertEqual(
            args[0],
            "erpnext_ai_copilot.knowledge_registry.index_codebase_job")
        self.assertEqual(kwargs["queue"], "long")
        self.assertEqual(kwargs["kind"], "local")
        self.assertEqual(kwargs["location"], "/tmp/source")
        self.assertEqual(kwargs["site"], "site1.example.invalid")
        self.assertEqual(kwargs["requesting_user"],
                         "operator@example.invalid")

    def _code_tree(self, count, suffix=".py"):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        for index in range(count):
            path = os.path.join(root, f"mod_{index:02d}{suffix}")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(f"def f{index}():\n    return {index}\n")
        # Local onboarding only reads inside a configured source root.
        roots = list(self.frappe.conf.get("nexmate_code_source_roots") or [])
        roots.append(root)
        self.frappe.conf["nexmate_code_source_roots"] = roots
        return root

    def test_codebase_job_batches_publishes_progress_and_registers(self):
        root = self._code_tree(12)
        with mock.patch.object(
                self.registry, "_service_request",
                return_value={"generation": "gen-2", "rows": 12}) as ingest:
            result = self.registry.index_codebase_job(
                "local", root, "site1.example.invalid",
                requesting_user="operator@example.invalid")
        self.assertEqual(result["indexed"], 12)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(ingest.call_count, 2)
        payloads = [call.args[1]["documents"]
                    for call in ingest.call_args_list]
        self.assertEqual([len(items) for items in payloads], [10, 2])
        metadata = payloads[0][0]["metadata"]
        self.assertEqual(metadata["source_type"], "code")
        self.assertEqual(metadata["visibility"], "company")
        self.assertEqual(metadata["site"], "site1.example.invalid")
        self.assertEqual(metadata["audience"], "developer")
        self.assertEqual(metadata["erpnext_version"], "16")
        self.assertRegex(metadata["doc_id"], r"^repo:local:[^/]+-[0-9a-f]{8}/mod_00\.py$")
        self.assertEqual(metadata["document_id"], metadata["doc_id"])
        self.assertEqual(metadata["ref_doc_id"], metadata["doc_id"])
        self.assertEqual(metadata["section"], "")
        self.assertRegex(metadata["hash"], r"^[0-9a-f]{64}$")
        progress = [call.args[1] for call
                    in self.frappe.publish_realtime.call_args_list]
        self.assertEqual([(item["done"], item["total"]) for item in progress],
                         [(10, 12), (12, 12)])
        self.assertTrue(all(
            call.kwargs["user"] == "operator@example.invalid"
            for call in self.frappe.publish_realtime.call_args_list))
        rows = self.frappe.get_all(DOCTYPE, fields=["doc_id", "status"])
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(row["status"] == "active" for row in rows))
        self.assertEqual(
            self.registry.dashboard_data()["kpis"]["sources"], 12)

    def test_codebase_job_marks_batch_failures_and_continues(self):
        root = self._code_tree(12)
        with mock.patch.object(
                self.registry, "_service_request",
                side_effect=[
                    self.registry.KnowledgeServiceError("http_503"),
                    {"generation": "gen-2"}]) as ingest:
            result = self.registry.index_codebase_job(
                "local", root, "site1.example.invalid",
                requesting_user="operator@example.invalid")
        self.assertEqual(ingest.call_count, 2)
        self.assertEqual(result["failed"], 10)
        self.assertEqual(result["indexed"], 2)
        failed = self.frappe.get_all(
            DOCTYPE, filters={"status": "failed"}, fields=["doc_id"])
        self.assertEqual(len(failed), 10)
        self.assertEqual(
            self.registry.dashboard_data()["kpis"]["failed_jobs"], 10)

    def test_codebase_job_stops_after_bounded_consecutive_failures(self):
        root = self._code_tree(35)
        with mock.patch.object(
                self.registry, "_service_request",
                side_effect=self.registry.KnowledgeServiceError("http_503")
        ) as ingest:
            result = self.registry.index_codebase_job(
                "local", root, "site1.example.invalid")
        self.assertEqual(ingest.call_count,
                         self.registry.CODEBASE_MAX_CONSECUTIVE_FAILURES)
        self.assertEqual(result["failed"], 30)

    def test_codebase_job_refuses_without_a_site(self):
        root = self._code_tree(1)
        with mock.patch.object(self.registry, "_service_request") as ingest:
            result = self.registry.index_codebase_job("local", root, "")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "site_required")
        ingest.assert_not_called()

    def test_codebase_walk_skips_hidden_ignored_escaped_and_large(self):
        root = self._code_tree(1)
        os.makedirs(os.path.join(root, "node_modules"))
        with open(os.path.join(root, "node_modules", "x.py"), "w",
                  encoding="utf-8") as handle:
            handle.write("x = 1\n")
        os.makedirs(os.path.join(root, ".hidden"))
        with open(os.path.join(root, ".hidden", "y.py"), "w",
                  encoding="utf-8") as handle:
            handle.write("y = 1\n")
        with open(os.path.join(root, "notes.pdf"), "w",
                  encoding="utf-8") as handle:
            handle.write("pdf\n")
        with open(os.path.join(root, "big.py"), "w",
                  encoding="utf-8") as handle:
            handle.write("a" * (self.registry.CODEBASE_MAX_FILE_BYTES + 1))
        outside = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))
        with open(os.path.join(outside, "secret.py"), "w",
                  encoding="utf-8") as handle:
            handle.write("secret = 1\n")
        os.symlink(outside, os.path.join(root, "escape"))
        os.symlink(os.path.join(outside, "secret.py"),
                   os.path.join(root, "linked.py"))
        files = [rel for rel, _path, _stat
                 in self.registry._iter_codebase_files(root)]
        self.assertEqual(files, ["mod_00.py"])

    def test_github_job_clones_shallow_into_a_temporary_directory(self):
        url = "https://github.com/org/repo"

        def fake_run(command, **kwargs):
            os.makedirs(command[-1], exist_ok=True)
            return types.SimpleNamespace(returncode=0)

        with mock.patch.object(self.registry.subprocess, "run",
                               side_effect=fake_run) as run, \
                mock.patch.object(
                    self.registry.socket, "getaddrinfo",
                    return_value=[(2, 1, 6, "", ("140.82.112.3", 443))]), \
                mock.patch.object(
                    self.registry, "_index_codebase_directory",
                    return_value={"ok": True}) as index:
            result = self.registry.index_codebase_job(
                "github", url, "site1.example.invalid")
        self.assertTrue(result["ok"])
        command = run.call_args.args[0]
        self.assertEqual(command[:5], ["git", "clone", "--depth", "1",
                                       "--single-branch"])
        self.assertEqual(command[5], url)
        self.assertEqual(run.call_args.kwargs["timeout"],
                         self.registry.CODEBASE_CLONE_TIMEOUT)
        self.assertEqual(
            run.call_args.kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")
        target = command[-1]
        self.assertFalse(os.path.exists(target))  # TemporaryDirectory cleanup
        self.assertEqual(index.call_args.args[3], url)

    def test_github_job_clone_timeout_is_reported(self):
        with mock.patch.object(
                self.registry.subprocess, "run",
                side_effect=subprocess.TimeoutExpired("git", 300)), \
                mock.patch.object(
                    self.registry.socket, "getaddrinfo",
                    return_value=[(2, 1, 6, "", ("140.82.112.3", 443))]):
            result = self.registry.index_codebase_job(
                "github", "https://github.com/org/repo",
                "site1.example.invalid")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "clone_failed")


    def test_two_repos_with_the_same_relative_file_do_not_collide(self):
        first = self._code_tree(1)
        second = self._code_tree(1)
        with mock.patch.object(
                self.registry, "_service_request",
                return_value={"generation": "gen-2"}):
            self.registry.index_codebase_job(
                "local", first, "site1.example.invalid")
            self.registry.index_codebase_job(
                "local", second, "site1.example.invalid")
        rows = self.frappe.get_all(
            DOCTYPE, fields=["doc_id", "status", "site"])
        self.assertEqual(len(rows), 2)
        doc_ids = {row["doc_id"] for row in rows}
        self.assertEqual(len(doc_ids), 2)
        for doc_id in doc_ids:
            self.assertRegex(doc_id, r"^repo:local:[^/]+-[0-9a-f]{8}/mod_00\.py$")
            self.assertTrue(doc_id.endswith("/mod_00.py"))
        self.assertTrue(all(row["status"] == "active" for row in rows))
        self.assertTrue(all(
            row["site"] == "site1.example.invalid" for row in rows))

    def test_repository_keys_are_stable_and_distinct(self):
        first = self._code_tree(1)
        second = self._code_tree(1)
        self.assertEqual(
            self.registry.repository_key("local", first),
            self.registry.repository_key("local", first))
        self.assertNotEqual(
            self.registry.repository_key("local", first),
            self.registry.repository_key("local", second))
        self.assertEqual(
            self.registry.repository_key(
                "github", "https://github.com/org/repo.git"),
            "repo:github.com/org/repo")
        self.assertNotEqual(
            self.registry.repository_key(
                "github", "https://github.com/org/a"),
            self.registry.repository_key(
                "github", "https://github.com/org/b"))
        # A key too long for a doc_id is replaced by its own hash.
        long_key = self.registry.repository_key(
            "github", "https://github.com/org/" + "n" * 200)
        self.assertTrue(long_key.startswith("repo:hashed:"))
        self.assertLessEqual(len(long_key), self.registry.MAX_REPO_KEY_CHARS)

    def test_code_doc_ids_stay_within_the_registry_bound(self):
        key = "repo:github.com/org/repo"
        self.assertEqual(
            self.registry.code_doc_id(key, "a/b.py"), key + "/a/b.py")
        long_key = "repo:github.com/organization/" + "n" * 60
        rel = "d/" * 29 + "file.py"
        self.assertGreater(
            len(long_key) + 1 + len(rel), self.registry.MAX_DOC_ID_CHARS)
        bounded = self.registry.code_doc_id(long_key, rel)
        self.assertIsNotNone(bounded)
        self.assertLessEqual(len(bounded), self.registry.MAX_DOC_ID_CHARS)
        self.assertTrue(bounded.startswith("repo:hashed:"))
        self.assertIsNone(self.registry.code_doc_id(
            key, "x" * self.registry.MAX_DOC_ID_CHARS))

    # -- destructive action authority -------------------------------------

    def test_public_source_cannot_be_deleted_by_a_non_manager(self):
        self._seed("docs/public", site="")
        self.frappe.roles["operator@example.invalid"] = ["NexMate User"]
        for action in (self.registry.delete_source,
                       self.registry.deactivate_source):
            with self.subTest(action=action.__name__):
                with mock.patch.object(
                        self.registry, "_service_request") as service:
                    with self.assertRaises(FakePermissionError):
                        action("docs/public")
                service.assert_not_called()
        self.assertEqual(self._stored("NKD-00001").get("status"), "active")

    def test_another_sites_source_cannot_be_deleted_or_deactivated(self):
        self._seed("docs/other", site="other.example.invalid")
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
        for action in (self.registry.delete_source,
                       self.registry.deactivate_source):
            with self.subTest(action=action.__name__):
                with mock.patch.object(
                        self.registry, "_service_request") as service:
                    with self.assertRaises(FakePermissionError):
                        action("docs/other")
                service.assert_not_called()

    def test_system_manager_may_delete_a_public_source(self):
        self._seed("docs/public", site="")
        self.frappe.roles["operator@example.invalid"] = ["System Manager"]
        with mock.patch.object(
                self.registry, "_service_request",
                return_value={"deleted_rows": 2}):
            result = self.registry.delete_source("docs/public")
        self.assertTrue(result["ok"])
        self.assertEqual(self._stored("NKD-00001").get("status"), "deleted")

    def test_owning_site_may_delete_its_source(self):
        self._seed("docs/mine", site="site1.example.invalid")
        self.frappe.roles["operator@example.invalid"] = ["NexMate User"]
        with mock.patch.object(
                self.registry, "_service_request",
                return_value={"deleted_rows": 2}):
            result = self.registry.delete_source("docs/mine")
        self.assertTrue(result["ok"])

    def test_api_delete_denies_public_source_for_a_non_manager(self):
        self._seed("docs/public", site="")
        self.frappe.roles["operator@example.invalid"] = ["NexMate User"]
        with mock.patch.object(self.registry, "delete_source") as delete:
            with self.assertRaises(FakePermissionError):
                self.api.knowledge_delete("docs/public")
        delete.assert_not_called()


    # -- API wiring for the new methods ------------------------------------

    def test_api_sync_and_chunks_delegate(self):
        self.frappe.roles["operator@example.invalid"] = ["NexMate User"]
        with mock.patch.object(
                self.registry, "sync_registry_from_service",
                return_value={"ok": True}) as sync:
            self.assertEqual(self.api.knowledge_sync(), {"ok": True})
        sync.assert_called_once()
        with mock.patch.object(
                self.registry, "fetch_chunks",
                return_value={"ok": True}) as fetch:
            self.assertEqual(
                self.api.knowledge_chunks("docs/one", 10), {"ok": True})
        fetch.assert_called_once_with("docs/one", 10)

    def test_api_chunks_validates_limit(self):
        self.frappe.roles["operator@example.invalid"] = ["NexMate User"]
        for bad in (0, -1, self.registry.MAX_CHUNK_ROWS + 1, "abc"):
            with self.subTest(limit=bad):
                with self.assertRaises(FakeValidationError):
                    self.api.knowledge_chunks("docs/one", bad)


if __name__ == "__main__":
    unittest.main()
