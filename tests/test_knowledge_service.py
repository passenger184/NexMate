"""Tests for the knowledge-registry inference API (service/knowledge.py).

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_knowledge_service -v

Every filesystem path is a temporary directory and the embedder is faked
(deterministic 4-dim vectors), so no GPU and no model download are needed.
The router is exercised on a bare FastAPI app: authentication itself is the
existing ServiceAuthMiddleware contract, covered by tests.test_service_auth.
"""

import json
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import lancedb
from fastapi import FastAPI
from fastapi.testclient import TestClient

import config
from rag import lancedb_store, metadata
from service import knowledge


FP = lancedb_store.embedding_fingerprint(
    "fake/embedder", 4, "unknown", config.QUERY_INSTRUCTION, True)

_BODY = (
    "# Stock\n\n"
    "This section explains the stock workflow in enough detail to survive "
    "the junk-stub rule and produce a real markdown chunk.\n\n"
    "## Reports\n\n"
    "Reports aggregate stock movements per warehouse and per item so the\n"
    "reader can reconcile a period without leaving the page.\n"
)


def make_meta(doc_id="doc-1", **over):
    meta = {
        "doc_id": doc_id,
        "document_id": doc_id,
        "ref_doc_id": doc_id,
        "section": "Stock > Setup",
        "site": "frontend",
        "source_type": "erpnext_docs",
        "title": "Stock",
        "updated": "2026-12-07",
        "url_or_path": f"https://docs.frappe.io/{doc_id}",
        "visibility": "company",
        "audience": "both",
        "erpnext_version": "16",
        "hash": metadata.hash_text("chunk text"),
    }
    meta.update(over)
    return meta


def make_row(doc_id="doc-1", text="chunk text", **over):
    row = {"vector": [0.1, 0.2, 0.3, 0.4], "text": text, **make_meta(doc_id)}
    row.update(over)
    return row


def counts_of(rows):
    counts = {}
    for row in rows:
        key = str(row["source_type"])
        counts[key] = counts.get(key, 0) + 1
    return counts


class _FakeEmbedder:
    """Deterministic embedder: no GPU, no model."""

    DIMS = 4

    def __init__(self, fingerprint=None):
        self._fingerprint = dict(FP) if fingerprint is None else fingerprint
        self.batches = []

    def encode_documents(self, texts):
        texts = list(texts)
        self.batches.append(texts)
        return [[0.5, 0.25, 0.125, 0.0625] for _ in texts]

    def fingerprint(self):
        return dict(self._fingerprint)


class _KnowledgeTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name) / "data"
        self.lancedb_dir = root / "lancedb_db"
        self.generations_dir = root / "generations" / "lancedb"
        for attribute, value in (
            ("LANCEDB_DIR", self.lancedb_dir),
            ("LANCEDB_GENERATIONS_DIR", self.generations_dir),
        ):
            patcher = mock.patch.object(config, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.embedder = _FakeEmbedder()
        patcher = mock.patch.object(
            knowledge, "get_embedder", lambda: self.embedder)
        patcher.start()
        self.addCleanup(patcher.stop)

        app = FastAPI()
        app.include_router(knowledge.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

        # The pinned lancedb deprecation warning for create_scalar_index is
        # expected; keep the test output readable.
        self._warnings_ctx = warnings.catch_warnings()
        self._warnings_ctx.__enter__()
        self.addCleanup(self._warnings_ctx.__exit__, None, None, None)
        warnings.simplefilter("ignore")

    # -- helpers -----------------------------------------------------------
    def _write(self, gen_id, rows, *, parent=None):
        return lancedb_store.write_generation(
            gen_id, rows, parent=parent, fingerprint=dict(FP),
            sources={"public": "rev1"}, counts=counts_of(rows))

    def _publish_base(self, rows=None):
        rows = rows if rows is not None else [
            make_row("doc-a", "a-first"),
            make_row("doc-a", "a-second", section="Stock > Reports"),
            make_row("doc-b", "b-first"),
        ]
        manifest = self._write("gen-base", rows)
        lancedb_store.publish_generation("gen-base", lambda: True)
        return manifest

    def _table(self, gen_id):
        return lancedb_store.open_generation_table(gen_id)

    def _manifests(self):
        return sorted(self.generations_dir.rglob("manifest.json"))

    def _assert_error(self, response, status, code):
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.json(), {"detail": code})


class StatusEndpointTest(_KnowledgeTestBase):
    def test_status_reports_the_active_generation(self) -> None:
        self._publish_base()
        response = self.client.get("/knowledge/status")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["generation"], "gen-base")
        self.assertEqual(body["rows"], 3)
        self.assertEqual(body["counts"], {"erpnext_docs": 3})
        self.assertEqual(body["fingerprint"]["model"], "fake/embedder")
        self.assertEqual(body["site_scope"], ["frontend"])

    def test_status_without_active_generation_is_503(self) -> None:
        self._assert_error(self.client.get("/knowledge/status"),
                           503, "no_active_generation")

    def test_status_unreadable_generation_is_503(self) -> None:
        self._write("gen-orphan", [make_row("doc-a", "a")])
        lancedb.connect(str(self.lancedb_dir)).drop_table("chunks__gen-orphan")
        (self.generations_dir / "active.json").write_text(
            json.dumps({"active": "gen-orphan"}), encoding="utf-8")
        self._assert_error(self.client.get("/knowledge/status"),
                           503, "generation_unavailable")


class DeleteEndpointTest(_KnowledgeTestBase):
    def test_delete_drops_the_document_in_a_new_generation(self) -> None:
        self._publish_base()
        parent_arrow = self._table("gen-base").to_arrow()
        parent_manifest = lancedb_store.read_manifest("gen-base")

        response = self.client.post(
            "/knowledge/delete", json={"doc_id": "doc-a"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertNotEqual(body["generation"], "gen-base")
        self.assertEqual(body["deleted_rows"], 2)
        self.assertEqual(lancedb_store.active_generation(), body["generation"])

        child = self._table(body["generation"])
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-a"), 0)
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-b"), 1)
        indexed = {column for index in child.list_indices()
                   for column in index.columns}
        self.assertEqual(indexed,
                         {"site", "audience", "erpnext_version", "visibility"})

        # The parent generation is unchanged (table and manifest).
        self.assertTrue(self._table("gen-base").to_arrow().equals(parent_arrow))
        self.assertEqual(lancedb_store.read_manifest("gen-base"),
                         parent_manifest)

    def test_delete_unknown_document_is_404(self) -> None:
        self._publish_base()
        self._assert_error(
            self.client.post("/knowledge/delete", json={"doc_id": "nope"}),
            404, "document_not_found")

    def test_delete_without_active_generation_is_409(self) -> None:
        self._assert_error(
            self.client.post("/knowledge/delete", json={"doc_id": "doc-a"}),
            409, "no_active_generation")

    def test_delete_last_document_is_refused(self) -> None:
        self._publish_base(rows=[make_row("only-doc", "only")])
        self._assert_error(
            self.client.post("/knowledge/delete", json={"doc_id": "only-doc"}),
            409, "cannot_delete_last_document")
        self.assertEqual(lancedb_store.active_generation(), "gen-base")

    def test_delete_blank_doc_id_is_422(self) -> None:
        self._publish_base()
        self._assert_error(
            self.client.post("/knowledge/delete", json={"doc_id": "   "}),
            422, "invalid_doc_id")

    def test_delete_with_mismatched_live_fingerprint_is_409(self) -> None:
        self._publish_base()
        self.embedder._fingerprint = dict(FP, model="other/model")
        self._assert_error(
            self.client.post("/knowledge/delete", json={"doc_id": "doc-a"}),
            409, "embedding_fingerprint_mismatch")
        self.assertEqual(lancedb_store.active_generation(), "gen-base")
        self.assertEqual(len(self._manifests()), 1)


class IngestEndpointTest(_KnowledgeTestBase):
    def _ingest(self, documents):
        return self.client.post("/knowledge/ingest",
                                json={"documents": documents})

    def test_ingest_replaces_a_document(self) -> None:
        self._publish_base()
        parent_rows = self._table("gen-base").to_arrow().to_pylist()

        response = self._ingest([{
            "text": _BODY, "metadata": make_meta("doc-a", section="Stock")}])
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(lancedb_store.active_generation(), body["generation"])

        child_rows = self._table(body["generation"]).to_arrow().to_pylist()
        replaced = [row for row in child_rows if row["doc_id"] == "doc-a"]
        self.assertTrue(replaced)
        self.assertNotIn("a-first", [row["text"] for row in replaced])
        self.assertTrue(any("stock workflow" in row["text"]
                            for row in replaced))
        self.assertEqual([row for row in child_rows if row["doc_id"] == "doc-b"],
                         [row for row in parent_rows if row["doc_id"] == "doc-b"])
        self.assertEqual(body["counts"], counts_of(child_rows))
        self.assertEqual(body["rows"], len(child_rows))

    def test_ingest_appends_a_new_document(self) -> None:
        self._publish_base()
        response = self._ingest([{
            "text": _BODY, "metadata": make_meta("doc-c")}])
        self.assertEqual(response.status_code, 200, response.text)
        child = self._table(response.json()["generation"])
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-c") > 0, True)
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-a"), 2)
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-b"), 1)

    def test_ingest_accepts_code_chunks_as_is(self) -> None:
        self._publish_base()
        code = "def add(a, b):\n    return a + b\n"
        response = self._ingest([{
            "text": code,
            "metadata": make_meta("doc-code", source_type="code",
                                  symbol="add", lang="python", section="add"),
        }])
        self.assertEqual(response.status_code, 200, response.text)
        child = self._table(response.json()["generation"]).to_arrow().to_pylist()
        stored = [row for row in child if row["doc_id"] == "doc-code"]
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["text"], code)
        self.assertEqual(stored[0]["symbol"], "add")
        self.assertEqual(stored[0]["lang"], "python")

    def test_ingest_refuses_personal_rows(self) -> None:
        self._publish_base()
        pointer = (self.generations_dir / "active.json").read_bytes()
        response = self._ingest([{
            "text": _BODY,
            "metadata": make_meta("doc-p", visibility="personal", site="",
                                  session_id="sess-1"),
        }])
        self._assert_error(response, 422, "personal_scope_not_supported")
        self.assertEqual((self.generations_dir / "active.json").read_bytes(),
                         pointer)
        self.assertEqual(len(self._manifests()), 1)

    def test_ingest_empty_payload_is_422(self) -> None:
        for payload in ({}, {"documents": []}):
            with self.subTest(payload=payload):
                self._assert_error(
                    self.client.post("/knowledge/ingest", json=payload),
                    422, "empty_documents")

    def test_ingest_document_cap_is_enforced(self) -> None:
        documents = [{"text": "x", "metadata": make_meta(f"doc-{index}")}
                     for index in range(
                         knowledge.MAX_DOCUMENTS_PER_REQUEST + 1)]
        response = self._ingest(documents)
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("Traceback", response.text)

    def test_ingest_request_size_cap_is_enforced(self) -> None:
        with mock.patch.object(knowledge, "MAX_REQUEST_TEXT_BYTES", 10):
            response = self._ingest([
                {"text": "0123456789", "metadata": make_meta("doc-a")},
                {"text": "0123456789", "metadata": make_meta("doc-b")},
            ])
        self._assert_error(response, 413, "documents_too_large")

    def test_ingest_without_active_generation_is_409(self) -> None:
        self._assert_error(
            self._ingest([{"text": _BODY, "metadata": make_meta("doc-a")}]),
            409, "no_active_generation")
        self.assertEqual(self.embedder.batches, [])

    def test_ingest_duplicate_doc_ids_is_422(self) -> None:
        self._publish_base()
        self._assert_error(
            self._ingest([
                {"text": _BODY, "metadata": make_meta("doc-a")},
                {"text": _BODY, "metadata": make_meta("doc-a")},
            ]),
            422, "duplicate_doc_id")

    def test_ingest_invalid_metadata_is_422(self) -> None:
        self._publish_base()
        meta = make_meta("doc-a")
        del meta["updated"]
        self._assert_error(
            self._ingest([{"text": _BODY, "metadata": meta}]),
            422, "invalid_metadata")

    def test_ingest_blank_text_is_422(self) -> None:
        self._publish_base()
        self._assert_error(
            self._ingest([{"text": "   ", "metadata": make_meta("doc-a")}]),
            422, "invalid_document")

    def test_ingest_document_without_chunks_is_422(self) -> None:
        self._publish_base()
        self._assert_error(
            self._ingest([{"text": "# H\n\ntiny", "metadata": make_meta("doc-a")}]),
            422, "document_produced_no_chunks")


class ReindexEndpointTest(_KnowledgeTestBase):
    def test_reindex_reembeds_stored_chunks(self) -> None:
        self._publish_base()
        before = lancedb_store.open_generation_table(
            lancedb_store.active_generation())
        stored = lancedb_store.rows_for_doc_id(before, "doc-a")
        self.assertTrue(stored)
        response = self.client.post("/knowledge/reindex", json={
            "doc_id": "doc-a"})
        self.assertEqual(response.status_code, 200, response.text)
        child = self._table(response.json()["generation"])
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-b"), 1)
        rows = [row for row in child.to_arrow().to_pylist()
                if row["doc_id"] == "doc-a"]
        self.assertTrue(rows)
        self.assertEqual([row["text"] for row in rows],
                         [row["text"] for row in stored])

    def test_reindex_unknown_doc_id_is_404(self) -> None:
        self._publish_base()
        self._assert_error(
            self.client.post("/knowledge/reindex", json={
                "doc_id": "missing-doc"}),
            404, "document_not_found")


class ParentGenerationTest(_KnowledgeTestBase):
    def test_parent_generation_unchanged_after_delete_and_ingest(self) -> None:
        self._publish_base()
        base_arrow = self._table("gen-base").to_arrow()
        base_manifest = lancedb_store.read_manifest("gen-base")

        deleted = self.client.post(
            "/knowledge/delete", json={"doc_id": "doc-a"})
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertTrue(self._table("gen-base").to_arrow().equals(base_arrow))
        self.assertEqual(lancedb_store.read_manifest("gen-base"),
                         base_manifest)

        active = lancedb_store.active_generation()
        active_arrow = self._table(active).to_arrow()
        ingested = self.client.post("/knowledge/ingest", json={
            "documents": [{"text": _BODY, "metadata": make_meta("doc-c")}]})
        self.assertEqual(ingested.status_code, 200, ingested.text)
        self.assertTrue(self._table(active).to_arrow().equals(active_arrow))


if __name__ == "__main__":
    unittest.main()
