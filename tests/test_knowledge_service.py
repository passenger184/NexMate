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
from rag import lancedb_store, metadata, personal_store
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
            # The knowledge API must not depend on a process-wide site
            # setting; pin it to None so ambient leakage from another test
            # module can never influence these tests (B8/B1).
            ("NEXMATE_FRAPPE_SITE", None),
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

    def test_ingest_chunks_code_at_symbol_boundaries(self) -> None:
        self._publish_base()
        code = ("def add(a, b):\n    return a + b\n\n\n"
                "def sub(a, b):\n    return a - b\n")
        response = self._ingest([{
            "text": code,
            # A caller-provided symbol is file-level; the chunker's per-chunk
            # symbol must win. The doc_id is the code path, so its .py suffix
            # selects the Python symbol chunker.
            "metadata": make_meta("src/tools.py", source_type="code",
                                  symbol="file", lang="python"),
        }])
        self.assertEqual(response.status_code, 200, response.text)
        child = self._table(response.json()["generation"]).to_arrow().to_pylist()
        stored = [row for row in child if row["doc_id"] == "src/tools.py"]
        self.assertEqual(sorted(row["section"] for row in stored),
                         ["add", "sub"])
        self.assertEqual(sorted(row["symbol"] for row in stored),
                         ["add", "sub"])
        self.assertTrue(all(row["lang"] == "python" for row in stored))
        self.assertTrue(all(row["file"] == "src/tools.py" for row in stored))
        by_symbol = {row["symbol"]: row["text"] for row in stored}
        self.assertIn("return a + b", by_symbol["add"])
        self.assertIn("return a - b", by_symbol["sub"])

    def test_ingest_oversize_code_text_is_413(self) -> None:
        self._publish_base()
        with mock.patch.object(knowledge, "MAX_CODE_TEXT_BYTES", 10):
            response = self._ingest([{
                "text": "def add(a, b):\n    return a + b\n",
                "metadata": make_meta("doc-code", source_type="code"),
            }])
        self._assert_error(response, 413, "code_document_too_large")
        self.assertEqual(len(self._manifests()), 1)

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

    def test_ingest_company_doc_requires_a_site(self) -> None:
        self._publish_base()
        self._assert_error(
            self._ingest([{
                "text": _BODY,
                "metadata": make_meta("doc-company",
                                      source_type="company_doc", site=""),
            }]),
            422, "company_site_required")

    def test_ingest_code_requires_a_site(self) -> None:
        self._publish_base()
        self._assert_error(
            self._ingest([{
                "text": "def add(a, b):\n    return a + b\n",
                "metadata": make_meta("doc-code", source_type="code", site=""),
            }]),
            422, "company_site_required")

    def test_ingest_company_site_is_not_compared_to_a_process_global(self) -> None:
        # B8: the authenticated Frappe caller derives the site from the
        # session and stamps the row metadata; the query-time site filter
        # (Phase 4) enforces it. A process-wide config value is not an
        # authorization source, so a differing site is still accepted here.
        self._publish_base()
        with mock.patch.object(config, "NEXMATE_FRAPPE_SITE", "other-site"):
            response = self._ingest([{
                "text": _BODY,
                "metadata": make_meta("doc-company",
                                      source_type="company_doc",
                                      site="frontend"),
            }])
        self.assertEqual(response.status_code, 200, response.text)
        child = self._table(response.json()["generation"]).to_arrow().to_pylist()
        stored = [row for row in child if row["doc_id"] == "doc-company"]
        self.assertTrue(stored)
        self.assertTrue(all(row["site"] == "frontend" for row in stored))

    def test_ingest_public_docs_may_keep_an_empty_site(self) -> None:
        self._publish_base()
        response = self._ingest([{
            "text": _BODY, "metadata": make_meta("doc-public", site="")}])
        self.assertEqual(response.status_code, 200, response.text)

    def test_ingest_session_id_is_refused_in_company_rows(self) -> None:
        self._publish_base()
        self._assert_error(
            self._ingest([{
                "text": _BODY,
                "metadata": make_meta("doc-a", session_id="sess-1"),
            }]),
            422, "session_id_not_allowed")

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


class SourcesEndpointTest(_KnowledgeTestBase):
    def test_aggregates_rows_per_doc_id(self) -> None:
        self._publish_base()
        response = self.client.get("/knowledge/sources")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["generation"], "gen-base")
        self.assertEqual(body["total"], 2)
        self.assertEqual([source["doc_id"] for source in body["sources"]],
                         ["doc-a", "doc-b"])
        by_id = {source["doc_id"]: source for source in body["sources"]}
        self.assertEqual(by_id["doc-a"]["chunks"], 2)
        self.assertEqual(by_id["doc-b"]["chunks"], 1)
        self.assertEqual(by_id["doc-a"]["source_type"], "erpnext_docs")
        self.assertEqual(by_id["doc-a"]["site"], "frontend")
        self.assertEqual(by_id["doc-a"]["visibility"], "company")
        self.assertEqual(by_id["doc-a"]["audience"], "both")
        self.assertEqual(by_id["doc-a"]["erpnext_version"], "16")
        self.assertEqual(by_id["doc-a"]["hash"],
                         metadata.hash_text("chunk text"))

    def test_pagination_and_bounds(self) -> None:
        self._publish_base()
        page = self.client.get(
            "/knowledge/sources?limit=1&offset=1").json()
        self.assertEqual(page["total"], 2)
        self.assertEqual([source["doc_id"] for source in page["sources"]],
                         ["doc-b"])
        for query in ("limit=0", "limit=501", "offset=-1"):
            with self.subTest(query=query):
                self._assert_error(
                    self.client.get(f"/knowledge/sources?{query}"),
                    422, "invalid_bounds")

    def test_without_active_generation_is_503(self) -> None:
        self._assert_error(self.client.get("/knowledge/sources"),
                           503, "no_active_generation")


class ChunksEndpointTest(_KnowledgeTestBase):
    def test_previews_are_truncated_to_400_chars(self) -> None:
        self._publish_base(rows=[
            make_row("doc-a", "x" * 500, section="S1"),
            make_row("doc-a", "short", section="S2"),
        ])
        response = self.client.get("/knowledge/chunks?doc_id=doc-a")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["doc_id"], "doc-a")
        self.assertEqual(body["total"], 2)
        by_section = {chunk["section"]: chunk for chunk in body["chunks"]}
        self.assertEqual(len(by_section["S1"]["preview"]), 400)
        self.assertEqual(by_section["S2"]["preview"], "short")
        self.assertEqual(by_section["S1"]["url_or_path"],
                         "https://docs.frappe.io/doc-a")

    def test_limit_and_bounds(self) -> None:
        self._publish_base()
        body = self.client.get(
            "/knowledge/chunks?doc_id=doc-a&limit=1").json()
        self.assertEqual(body["total"], 2)
        self.assertEqual(len(body["chunks"]), 1)
        for query in ("doc_id=doc-a&limit=0", "doc_id=doc-a&limit=101"):
            with self.subTest(query=query):
                self._assert_error(
                    self.client.get(f"/knowledge/chunks?{query}"),
                    422, "invalid_bounds")

    def test_unknown_doc_id_is_404(self) -> None:
        self._publish_base()
        self._assert_error(
            self.client.get("/knowledge/chunks?doc_id=nope"),
            404, "document_not_found")

    def test_blank_doc_id_is_422(self) -> None:
        self._publish_base()
        self._assert_error(
            self.client.get("/knowledge/chunks?doc_id=%20"),
            422, "invalid_doc_id")

    def test_without_active_generation_is_503(self) -> None:
        self._assert_error(
            self.client.get("/knowledge/chunks?doc_id=doc-a"),
            503, "no_active_generation")


class PersonalEndpointsTest(_KnowledgeTestBase):
    """Personal Conversation Knowledge: a separate scope, never the company."""

    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(
            config, "PERSONAL_SIDECAR_DIR",
            self.generations_dir / "personal")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _ingest(self, session_id="sess-a", documents=None, **metadata_over):
        if documents is None:
            meta = make_meta("doc-p", visibility="personal", site="")
            meta.update(metadata_over)
            documents = [{"text": _BODY, "metadata": meta}]
        return self.client.post("/knowledge/personal/ingest", json={
            "session_id": session_id, "documents": documents})

    def _personal_table(self, session_id="sess-a"):
        db = lancedb.connect(str(self.lancedb_dir))
        return db.open_table(personal_store.session_table_name(session_id))

    def test_personal_ingest_writes_only_the_session_table(self) -> None:
        # No company generation exists or is required: the scopes are
        # independent (design D7).
        self.assertIsNone(lancedb_store.active_generation())
        response = self._ingest()
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(
            body["table"], personal_store.session_table_name("sess-a"))
        self.assertGreaterEqual(body["rows"], 1)
        self.assertEqual(self._manifests(), [])
        self.assertIsNone(lancedb_store.active_generation())

        rows = self._personal_table().to_arrow().to_pylist()
        self.assertTrue(rows)
        self.assertTrue(all(row["visibility"] == "personal" for row in rows))
        self.assertTrue(all(row["session_id"] == "sess-a" for row in rows))

    def test_personal_ingest_leaves_the_company_generation_untouched(self) -> None:
        self._publish_base()
        active = lancedb_store.active_generation()
        pointer = (self.generations_dir / "active.json").read_bytes()
        company_arrow = self._table(active).to_arrow()

        response = self._ingest()
        self.assertEqual(response.status_code, 200, response.text)

        self.assertEqual(lancedb_store.active_generation(), active)
        self.assertEqual((self.generations_dir / "active.json").read_bytes(),
                         pointer)
        self.assertTrue(self._table(active).to_arrow().equals(company_arrow))
        # The company table has no personal column or row at all.
        self.assertNotIn("session_id", self._table(active).schema.names)
        self.assertEqual(len(self._manifests()), 1)

    def test_personal_ingest_refuses_company_metadata(self) -> None:
        self._assert_error(
            self._ingest(visibility="company"), 422,
            "personal_visibility_required")
        foreign = [{
            "text": _BODY,
            "metadata": make_meta("doc-p", visibility="personal", site="",
                                  session_id="sess-b"),
        }]
        self._assert_error(
            self._ingest(documents=foreign), 422, "session_id_mismatch")
        self.assertFalse(
            personal_store.personal_table_exists("sess-a"))

    def test_personal_ingest_stamps_personal_scope(self) -> None:
        meta = make_meta("doc-p", visibility="personal", site="")
        meta.pop("session_id", None)
        response = self._ingest(documents=[{"text": _BODY, "metadata": meta}])
        self.assertEqual(response.status_code, 200, response.text)
        rows = self._personal_table().to_arrow().to_pylist()
        self.assertTrue(all(row["session_id"] == "sess-a" for row in rows))

    def test_personal_delete_drops_the_table(self) -> None:
        self.assertEqual(self._ingest().status_code, 200)
        table = personal_store.session_table_name("sess-a")
        response = self.client.delete(f"/knowledge/personal/sess-a")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"table": table, "deleted": True})
        self.assertFalse(personal_store.personal_table_exists("sess-a"))
        again = self.client.delete("/knowledge/personal/sess-a")
        self.assertEqual(again.json(), {"table": table, "deleted": False})

    def test_invalid_session_ids_are_422(self) -> None:
        for session_id in ("   ", "a" * 201, "a\nb"):
            with self.subTest(session_id=session_id):
                response = self.client.post(
                    "/knowledge/personal/ingest",
                    json={"session_id": session_id, "documents": []})
                self.assertEqual(response.status_code, 422)
        self._assert_error(
            self.client.delete("/knowledge/personal/%20"),
            422, "invalid_session_id")

    def test_personal_ingest_bounds(self) -> None:
        self._assert_error(self._ingest(documents=[]), 422, "empty_documents")
        with mock.patch.object(knowledge, "MAX_REQUEST_TEXT_BYTES", 10):
            self._assert_error(self._ingest(), 413, "documents_too_large")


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
