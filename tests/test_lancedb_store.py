"""Unit tests for the LanceDB generation store and metadata contract.

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_lancedb_store -v

Every filesystem path is a temporary directory; the real data dir (and the
read-only Chroma generation pointer) is never touched. Vectors are fake
floats: no GPU and no model download are needed.
"""

import json
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import lancedb

import config
from rag import lancedb_store, metadata


FP = lancedb_store.embedding_fingerprint(
    "Qwen/Qwen3-Embedding-0.6B", 4, "rev-1", "query instruction", True)


def make_row(**over):
    row = {
        "vector": [0.1, 0.2, 0.3, 0.4],
        "text": "chunk text",
        "doc_id": "doc-1",
        "document_id": "document-1",
        "ref_doc_id": "ref-1",
        "section": "Stock > Setup",
        "site": "frontend",
        "source_type": "erpnext_docs",
        "title": "Stock",
        "updated": "2026-12-07",
        "url_or_path": "https://docs.frappe.io/erpnext/stock",
        "visibility": "company",
        "audience": "both",
        "erpnext_version": "16",
        "hash": metadata.hash_text("chunk text"),
    }
    row.update(over)
    return row


def counts_for(rows):
    counts = {}
    for row in rows:
        key = row["source_type"]
        counts[key] = counts.get(key, 0) + 1
    return counts


class _StoreTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name) / "data"
        self.lancedb_dir = root / "lancedb_db"
        self.generations_dir = root / "generations"
        self.lancedb_generations = self.generations_dir / "lancedb"
        for attribute, value in (
            ("LANCEDB_DIR", self.lancedb_dir),
            ("LANCEDB_GENERATIONS_DIR", self.lancedb_generations),
            ("GENERATIONS_DIR", self.generations_dir),
        ):
            patcher = mock.patch.object(config, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _write(self, gen_id="gen-1", rows=None, *, parent=None,
               fingerprint=None, counts=None):
        rows = [make_row()] if rows is None else rows
        return lancedb_store.write_generation(
            gen_id, rows, parent=parent,
            fingerprint=dict(FP) if fingerprint is None else fingerprint,
            sources={"public": "rev1"},
            counts=counts_for(rows) if counts is None else counts)

    def _table(self, gen_id):
        return lancedb_store.open_generation_table(gen_id)


class GenerationLifecycleTest(_StoreTestBase):
    def test_create_publish_and_read_back(self) -> None:
        manifest = self._write("gen-1")
        self.assertEqual(manifest["id"], "gen-1")
        self.assertEqual(manifest["table"], "chunks__gen-1")
        self.assertEqual(manifest["rows"], 1)
        self.assertEqual(manifest["counts"], {"erpnext_docs": 1})
        self.assertIsNone(lancedb_store.active_generation())

        lancedb_store.publish_generation("gen-1", lambda: True)
        self.assertEqual(lancedb_store.active_generation(), "gen-1")
        self.assertEqual(lancedb_store.read_manifest("gen-1"), manifest)

        table = self._table("gen-1")
        self.assertEqual(table.count_rows(), 1)
        stored = table.to_arrow().to_pylist()[0]
        self.assertEqual(stored["doc_id"], "doc-1")
        self.assertEqual(stored["text"], "chunk text")
        self.assertEqual(stored["section"], "Stock > Setup")
        self.assertAlmostEqual(stored["vector"][0], 0.1, places=5)

    def test_pointer_swap_between_generations(self) -> None:
        self._write("gen-1")
        self._write("gen-2", parent="gen-1")
        lancedb_store.publish_generation("gen-1", lambda: True)
        lancedb_store.publish_generation("gen-2", lambda: True)
        self.assertEqual(lancedb_store.active_generation(), "gen-2")
        self.assertEqual(
            json.loads((self.lancedb_generations / "active.json").read_text()),
            {"active": "gen-2"})

    def test_failed_verification_leaves_active_untouched(self) -> None:
        self._write("gen-1")
        self._write("gen-2", parent="gen-1")
        lancedb_store.publish_generation("gen-1", lambda: True)
        with self.assertRaises(RuntimeError):
            lancedb_store.publish_generation("gen-2", lambda: False)
        self.assertEqual(lancedb_store.active_generation(), "gen-1")

    def test_raising_verification_leaves_active_untouched(self) -> None:
        self._write("gen-1")
        self._write("gen-2", parent="gen-1")
        lancedb_store.publish_generation("gen-1", lambda: True)

        def boom():
            raise RuntimeError("probe query failed")

        with self.assertRaises(RuntimeError):
            lancedb_store.publish_generation("gen-2", boom)
        self.assertEqual(lancedb_store.active_generation(), "gen-1")

    def test_rollback_to_parent(self) -> None:
        self._write("gen-1")
        self._write("gen-2", parent="gen-1")
        lancedb_store.publish_generation("gen-1", lambda: True)
        lancedb_store.publish_generation("gen-2", lambda: True)
        rolled = lancedb_store.rollback_generation()
        self.assertEqual(rolled["id"], "gen-1")
        self.assertEqual(lancedb_store.active_generation(), "gen-1")

    def test_rollback_without_parent_fails(self) -> None:
        self._write("gen-1")
        lancedb_store.publish_generation("gen-1", lambda: True)
        with self.assertRaises(RuntimeError):
            lancedb_store.rollback_generation()

    def test_revoked_generation_refused(self) -> None:
        self._write("gen-1")
        self.assertFalse(lancedb_store.is_revoked("gen-1"))
        lancedb_store.revoke_generation("gen-1", reason="acl leak")
        self.assertTrue(lancedb_store.is_revoked("gen-1"))
        with self.assertRaises(RuntimeError):
            lancedb_store.publish_generation("gen-1", lambda: True)
        self.assertIsNone(lancedb_store.active_generation())

    def test_rollback_to_revoked_parent_refused(self) -> None:
        self._write("gen-1")
        self._write("gen-2", parent="gen-1")
        lancedb_store.publish_generation("gen-2", lambda: True)
        lancedb_store.revoke_generation("gen-1")
        with self.assertRaises(RuntimeError):
            lancedb_store.rollback_generation()
        self.assertEqual(lancedb_store.active_generation(), "gen-2")

    def test_unknown_generation_fails_loud(self) -> None:
        with self.assertRaises(RuntimeError):
            lancedb_store.read_manifest("gen-nope")
        with self.assertRaises(RuntimeError):
            lancedb_store.publish_generation("gen-nope", lambda: True)


class WriteSafetyTest(_StoreTestBase):
    def test_existing_generation_id_refuses_overwrite(self) -> None:
        self._write("gen-1")
        with self.assertRaises(RuntimeError):
            self._write("gen-1", rows=[make_row(doc_id="doc-2")])
        self.assertEqual(self._table("gen-1").count_rows(), 1)

    def test_orphan_table_refuses_overwrite(self) -> None:
        db = lancedb.connect(str(self.lancedb_dir))
        db.create_table("chunks__gen-1", data=[make_row()], mode="create")
        with self.assertRaises(RuntimeError):
            self._write("gen-1")
        self.assertFalse(lancedb_store.manifest_path("gen-1").exists())

    def test_invalid_metadata_row_fails_build(self) -> None:
        bad = make_row()
        del bad["doc_id"]
        with self.assertRaises(ValueError) as ctx:
            self._write("gen-bad", rows=[make_row(), bad])
        self.assertIn("doc_id", str(ctx.exception))
        self.assertFalse(lancedb_store.manifest_path("gen-bad").exists())
        # Validation happens before any table is created.
        self.assertFalse(self.lancedb_dir.exists())

    def test_invalid_enum_fails_build(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            self._write("gen-bad", rows=[make_row(audience="visitor")])
        self.assertIn("audience", str(ctx.exception))

    def test_personal_row_requires_session_id(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            self._write("gen-bad", rows=[
                make_row(visibility="personal", site="", session_id=None)])
        self.assertIn("session_id", str(ctx.exception))

    def test_personal_row_is_rejected_on_the_company_path(self) -> None:
        # Company generations are company-only: personal knowledge lives in
        # an ephemeral per-session table (RAG_REBUILD_SPEC.md §3C).
        with self.assertRaises(ValueError) as ctx:
            self._write("gen-p", rows=[
                make_row(visibility="personal", site="", session_id="sess-1")])
        self.assertIn("personal", str(ctx.exception))
        self.assertFalse(lancedb_store.manifest_path("gen-p").exists())

    def test_empty_rows_fails(self) -> None:
        with self.assertRaises(ValueError):
            self._write("gen-empty", rows=[])

    def test_vector_dimension_mismatch_fails(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            self._write("gen-bad", rows=[make_row(vector=[0.1, 0.2, 0.3])])
        self.assertIn("dimensions", str(ctx.exception))

    def test_counts_mismatch_fails(self) -> None:
        with self.assertRaises(ValueError):
            self._write("gen-bad", counts={"erpnext_docs": 2})

    def test_invalid_generation_id_fails(self) -> None:
        with self.assertRaises(ValueError):
            self._write("../escape")

    def test_extra_metadata_is_merged_into_the_manifest(self) -> None:
        manifest = lancedb_store.write_generation(
            "gen-1", [make_row()], parent=None, fingerprint=dict(FP),
            sources={"public": "rev1"}, counts={"erpnext_docs": 1},
            extra={"chunk_stats": {"chunks": 1, "p95": 42}})
        self.assertEqual(manifest["chunk_stats"], {"chunks": 1, "p95": 42})
        self.assertEqual(
            lancedb_store.read_manifest("gen-1")["chunk_stats"],
            {"chunks": 1, "p95": 42})

    def test_extra_cannot_override_manifest_fields(self) -> None:
        with self.assertRaises(ValueError):
            lancedb_store.write_generation(
                "gen-1", [make_row()], parent=None, fingerprint=dict(FP),
                sources={"public": "rev1"}, counts={"erpnext_docs": 1},
                extra={"rows": 99})
        self.assertFalse(lancedb_store.manifest_path("gen-1").exists())

    def test_non_mapping_extra_fails(self) -> None:
        with self.assertRaises(ValueError):
            lancedb_store.write_generation(
                "gen-1", [make_row()], parent=None, fingerprint=dict(FP),
                sources={"public": "rev1"}, counts={"erpnext_docs": 1},
                extra=["not", "a", "mapping"])

    def test_manifest_write_failure_drops_the_table(self) -> None:
        with mock.patch.object(lancedb_store, "_write_json_atomic",
                               side_effect=ValueError("boom")):
            with self.assertRaises(ValueError):
                self._write("gen-1")
        db = lancedb.connect(str(self.lancedb_dir))
        self.assertNotIn("chunks__gen-1", db.list_tables().tables)

    def test_unserializable_extra_drops_the_table(self) -> None:
        with self.assertRaises(TypeError):
            lancedb_store.write_generation(
                "gen-1", [make_row()], parent=None, fingerprint=dict(FP),
                sources={"public": "rev1"}, counts={"erpnext_docs": 1},
                extra={"bad": {1, 2}})  # a set is not JSON serializable
        db = lancedb.connect(str(self.lancedb_dir))
        self.assertNotIn("chunks__gen-1", db.list_tables().tables)
        self.assertFalse(lancedb_store.manifest_path("gen-1").exists())


class FingerprintGuardTest(_StoreTestBase):
    def test_matching_fingerprint_verifies(self) -> None:
        self._write("gen-1")
        self.assertTrue(
            lancedb_store.verify_generation("gen-1", dict(FP)))

    def test_dimension_mismatch_refuses(self) -> None:
        self._write("gen-1")
        with self.assertRaises(RuntimeError) as ctx:
            lancedb_store.verify_generation(
                "gen-1", dict(FP, dimensions=8))
        self.assertIn("gen-1", str(ctx.exception))
        self.assertIn("fingerprint", str(ctx.exception))

    def test_model_mismatch_refuses(self) -> None:
        self._write("gen-1")
        with self.assertRaises(RuntimeError):
            lancedb_store.verify_generation(
                "gen-1", dict(FP, model="other/model"))

    def test_query_instruction_or_normalization_mismatch_refuses(self) -> None:
        self._write("gen-1")
        with self.assertRaises(RuntimeError):
            lancedb_store.verify_generation(
                "gen-1", dict(FP, query_instruction="different"))
        with self.assertRaises(RuntimeError):
            lancedb_store.verify_generation(
                "gen-1", dict(FP, normalize=False))

    def test_count_mismatch_refuses(self) -> None:
        self._write("gen-1")
        manifest = lancedb_store.read_manifest("gen-1")
        manifest["counts"] = {"erpnext_docs": 99}
        lancedb_store._write_json_atomic(
            lancedb_store.manifest_path("gen-1"), manifest)
        with self.assertRaises(RuntimeError) as ctx:
            lancedb_store.verify_generation("gen-1", dict(FP))
        self.assertIn("count", str(ctx.exception))

    def test_failed_verify_blocks_publish(self) -> None:
        self._write("gen-1")
        with self.assertRaises(RuntimeError):
            lancedb_store.publish_generation(
                "gen-1",
                lambda: lancedb_store.verify_generation(
                    "gen-1", dict(FP, dimensions=8)))
        self.assertIsNone(lancedb_store.active_generation())


class SourceDeletionTest(_StoreTestBase):
    def test_delete_removes_all_rows_of_one_doc_only(self) -> None:
        rows = [make_row(doc_id="doc-a"), make_row(doc_id="doc-a"),
                make_row(doc_id="doc-b")]
        self._write("gen-1", rows=rows)
        table = self._table("gen-1")
        self.assertEqual(lancedb_store.count_by_doc_id(table, "doc-a"), 2)
        self.assertEqual(lancedb_store._delete_by_doc_id(table, "doc-a"), 2)
        self.assertEqual(lancedb_store.count_by_doc_id(table, "doc-a"), 0)
        self.assertEqual(lancedb_store.count_by_doc_id(table, "doc-b"), 1)
        self.assertEqual(table.count_rows(), 1)

    def test_delete_quotes_doc_id(self) -> None:
        self._write("gen-1", rows=[make_row(doc_id="o'brien"),
                                   make_row(doc_id="doc-b")])
        table = self._table("gen-1")
        self.assertEqual(
            lancedb_store._delete_by_doc_id(table, "o'brien"), 1)
        self.assertEqual(lancedb_store.count_by_doc_id(table, "o'brien"), 0)
        self.assertEqual(table.count_rows(), 1)

    def test_delete_unknown_doc_is_noop(self) -> None:
        self._write("gen-1")
        self.assertEqual(
            lancedb_store._delete_by_doc_id(self._table("gen-1"), "nope"), 0)


class CloneGenerationTest(_StoreTestBase):
    """clone_generation: new table, parent never mutated, fail-loud guards."""

    def _parent(self):
        rows = [
            make_row(doc_id="doc-a", text="a-first"),
            make_row(doc_id="doc-a", text="a-second",
                     source_type="company_doc", site="frontend"),
            make_row(doc_id="doc-b", text="b-first"),
            make_row(doc_id="doc-b", text="b-second"),
        ]
        return self._write("gen-parent", rows=rows)

    def test_drop_removes_every_row_of_the_doc(self) -> None:
        self._parent()
        manifest = lancedb_store.clone_generation(
            "gen-parent", "gen-child", drop_doc_ids=["doc-a"])
        child = self._table("gen-child")
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-a"), 0)
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-b"), 2)
        self.assertEqual(manifest["rows"], 2)
        self.assertEqual(manifest["counts"], {"erpnext_docs": 2})

    def test_other_rows_kept_byte_for_byte(self) -> None:
        self._parent()
        parent_arrow = self._table("gen-parent").to_arrow()
        lancedb_store.clone_generation(
            "gen-parent", "gen-child", drop_doc_ids=["doc-a"])
        child = self._table("gen-child")
        self.assertEqual(child.schema, parent_arrow.schema)
        parent_rows = parent_arrow.to_pylist()
        self.assertEqual(child.to_arrow().to_pylist(),
                         [row for row in parent_rows if row["doc_id"] == "doc-b"])

    def test_parent_never_mutated(self) -> None:
        self._parent()
        before_arrow = self._table("gen-parent").to_arrow()
        before_manifest = lancedb_store.read_manifest("gen-parent")
        lancedb_store.clone_generation(
            "gen-parent", "gen-child", drop_doc_ids=["doc-b"],
            replace_rows=[make_row(doc_id="doc-b", text="replaced")])
        self.assertTrue(self._table("gen-parent").to_arrow().equals(before_arrow))
        self.assertEqual(lancedb_store.read_manifest("gen-parent"),
                         before_manifest)

    def test_refuses_unknown_parent(self) -> None:
        with self.assertRaises(RuntimeError):
            lancedb_store.clone_generation("gen-nope", "gen-child")
        self.assertFalse(lancedb_store.manifest_path("gen-child").exists())

    def test_refuses_revoked_parent(self) -> None:
        self._parent()
        lancedb_store.revoke_generation("gen-parent", reason="acl leak")
        with self.assertRaises(RuntimeError):
            lancedb_store.clone_generation("gen-parent", "gen-child")
        self.assertFalse(lancedb_store.manifest_path("gen-child").exists())

    def test_refuses_existing_new_id(self) -> None:
        self._parent()
        self._write("gen-other", rows=[make_row(doc_id="doc-z")])
        with self.assertRaises(RuntimeError):
            lancedb_store.clone_generation("gen-parent", "gen-other")
        # The existing generation is untouched.
        self.assertEqual(self._table("gen-other").count_rows(), 1)

    def test_refuses_orphan_table(self) -> None:
        self._parent()
        db = lancedb.connect(str(self.lancedb_dir))
        db.create_table("chunks__gen-orphan", data=[make_row()], mode="create")
        with self.assertRaises(RuntimeError):
            lancedb_store.clone_generation("gen-parent", "gen-orphan")
        self.assertFalse(lancedb_store.manifest_path("gen-orphan").exists())

    def test_replace_rows_with_colliding_doc_id_fails(self) -> None:
        self._parent()
        with self.assertRaises(RuntimeError) as ctx:
            lancedb_store.clone_generation(
                "gen-parent", "gen-child", drop_doc_ids=["doc-a"],
                replace_rows=[make_row(doc_id="doc-b", text="new b")])
        self.assertIn("doc-b", str(ctx.exception))
        self.assertFalse(lancedb_store.manifest_path("gen-child").exists())

    def test_replace_rows_after_drop_inserts_new_chunks(self) -> None:
        self._parent()
        manifest = lancedb_store.clone_generation(
            "gen-parent", "gen-child", drop_doc_ids=["doc-a"],
            replace_rows=[make_row(doc_id="doc-a", text="a-replacement")])
        child = self._table("gen-child")
        self.assertEqual(lancedb_store.count_by_doc_id(child, "doc-a"), 1)
        stored = [row for row in child.to_arrow().to_pylist()
                  if row["doc_id"] == "doc-a"]
        self.assertEqual([row["text"] for row in stored], ["a-replacement"])
        self.assertEqual(manifest["counts"], {"erpnext_docs": 3})

    def test_counts_recomputed_and_lineage_recorded(self) -> None:
        parent_manifest = self._parent()
        manifest = lancedb_store.clone_generation(
            "gen-parent", "gen-child", drop_doc_ids=["doc-b"])
        self.assertEqual(manifest["parent"], "gen-parent")
        self.assertEqual(manifest["embedding_fingerprint"],
                         parent_manifest["embedding_fingerprint"])
        self.assertEqual(manifest["sources"], parent_manifest["sources"])
        self.assertEqual(manifest["counts"],
                         {"erpnext_docs": 1, "company_doc": 1})
        self.assertEqual(manifest["rows"], 2)
        self.assertEqual(manifest["table"], "chunks__gen-child")
        self.assertEqual(lancedb_store.read_manifest("gen-child"), manifest)

    def test_unknown_drop_doc_is_a_noop(self) -> None:
        self._parent()
        manifest = lancedb_store.clone_generation(
            "gen-parent", "gen-child", drop_doc_ids=["no-such-doc"])
        self.assertEqual(manifest["rows"], 4)

    def test_invalid_replace_row_fails(self) -> None:
        self._parent()
        bad = make_row(doc_id="doc-c")
        del bad["section"]
        with self.assertRaises(ValueError):
            lancedb_store.clone_generation(
                "gen-parent", "gen-child", replace_rows=[bad])
        self.assertFalse(lancedb_store.manifest_path("gen-child").exists())

    def test_personal_replacement_row_refused(self) -> None:
        self._parent()
        with self.assertRaises(ValueError) as ctx:
            lancedb_store.clone_generation(
                "gen-parent", "gen-child",
                replace_rows=[make_row(doc_id="doc-c", visibility="personal",
                                       site="", session_id="sess-1")])
        self.assertIn("personal", str(ctx.exception))
        self.assertFalse(lancedb_store.manifest_path("gen-child").exists())

    def test_empty_result_refused(self) -> None:
        self._write("gen-small", rows=[make_row(doc_id="only-doc")])
        with self.assertRaises(RuntimeError):
            lancedb_store.clone_generation(
                "gen-small", "gen-child", drop_doc_ids=["only-doc"])
        self.assertFalse(lancedb_store.manifest_path("gen-child").exists())

    def test_extra_replacement_columns_are_preserved(self) -> None:
        self._parent()
        replacement = make_row(doc_id="doc-c", source_type="code")
        replacement.update({"symbol": "Class.method", "lang": "python"})
        lancedb_store.clone_generation(
            "gen-parent", "gen-child", drop_doc_ids=["doc-c"],
            replace_rows=[replacement])
        child = self._table("gen-child").to_arrow().to_pylist()
        stored = [row for row in child if row["doc_id"] == "doc-c"][0]
        self.assertEqual(stored["symbol"], "Class.method")
        self.assertEqual(stored["lang"], "python")
        # Surviving rows null-fill the new column instead of losing it.
        other = [row for row in child if row["doc_id"] != "doc-c"][0]
        self.assertIsNone(other["symbol"])


class MetadataIndexTest(_StoreTestBase):
    def test_indexes_exist_after_creation(self) -> None:
        self._write("gen-1")
        table = self._table("gen-1")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            created = lancedb_store.create_metadata_indexes(table)
        self.assertEqual(created, ["site", "audience",
                                   "erpnext_version", "visibility"])
        indexed = {column
                   for index in table.list_indices()
                   for column in index.columns}
        self.assertEqual(indexed, {"site", "audience",
                                   "erpnext_version", "visibility"})


class PointerLocationTest(_StoreTestBase):
    def test_pointer_is_under_lancedb_and_chroma_pointer_unchanged(self) -> None:
        chroma_pointer = self.generations_dir / "active.json"
        chroma_pointer.parent.mkdir(parents=True, exist_ok=True)
        chroma_pointer.write_text(json.dumps({"active": "gen-1-m4"}),
                                  encoding="utf-8")
        before = chroma_pointer.read_bytes()

        self._write("gen-1")
        lancedb_store.publish_generation("gen-1", lambda: True)

        self.assertEqual(
            lancedb_store.manifest_path("gen-1"),
            self.lancedb_generations / "gen-1" / "manifest.json")
        self.assertTrue(
            (self.lancedb_generations / "active.json").exists())
        self.assertEqual(lancedb_store.active_generation(), "gen-1")
        self.assertEqual(chroma_pointer.read_bytes(), before)


class VectorDimensionVerificationTest(_StoreTestBase):
    def test_unknown_vector_dimension_refused(self) -> None:
        # A variable-length list has no fixed dimension: verification must
        # fail instead of silently skipping the check.
        import pyarrow as pa

        db = lancedb.connect(str(self.lancedb_dir))
        schema = pa.schema([
            pa.field("vector", pa.list_(pa.float32())),
            pa.field("source_type", pa.string()),
        ])
        db.create_table("chunks__gen-1", schema=schema, data=[
            {"vector": [0.1, 0.2], "source_type": "erpnext_docs"}])
        lancedb_store._write_json_atomic(
            lancedb_store.manifest_path("gen-1"),
            {"id": "gen-1", "table": "chunks__gen-1", "rows": 1,
             "counts": {"erpnext_docs": 1},
             "embedding_fingerprint": dict(FP)})

        with self.assertRaises(RuntimeError) as ctx:
            lancedb_store.verify_generation("gen-1", dict(FP))
        self.assertIn("dimension", str(ctx.exception).lower())


class MetadataContractTest(unittest.TestCase):
    def test_hash_text_is_sha256(self) -> None:
        self.assertEqual(
            metadata.hash_text("abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_canonical_url_normalizes(self) -> None:
        cases = {
            "HTTPS://Docs.Frappe.io:443/erpnext/stock/#frag":
                "https://docs.frappe.io/erpnext/stock",
            "http://example.com:80/a/": "http://example.com/a",
            "https://example.com/": "https://example.com",
            "https://example.com/a/?x=1#f": "https://example.com/a?x=1",
            "/home/nexmate/ERPNext-AI/docs/": "/home/nexmate/ERPNext-AI/docs",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(metadata.canonical_url(raw), expected)

    def test_public_docs_may_have_empty_site(self) -> None:
        metadata.validate_row(make_row(source_type="framework_docs", site=""))
        metadata.validate_row(make_row(source_type="erpnext_docs", site=""))

    def test_company_doc_requires_site(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            metadata.validate_row(make_row(source_type="company_doc", site=""))
        self.assertIn("site", str(ctx.exception))

    def test_missing_field_names_itself(self) -> None:
        bad = make_row()
        del bad["hash"]
        with self.assertRaises(ValueError) as ctx:
            metadata.validate_row(bad)
        self.assertIn("hash", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
