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

    def test_personal_row_with_session_id_is_accepted(self) -> None:
        manifest = self._write("gen-p", rows=[
            make_row(visibility="personal", site="", session_id="sess-1")])
        self.assertEqual(manifest["counts"], {"erpnext_docs": 1})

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
        self.assertEqual(lancedb_store.delete_by_doc_id(table, "doc-a"), 2)
        self.assertEqual(lancedb_store.count_by_doc_id(table, "doc-a"), 0)
        self.assertEqual(lancedb_store.count_by_doc_id(table, "doc-b"), 1)
        self.assertEqual(table.count_rows(), 1)

    def test_delete_quotes_doc_id(self) -> None:
        self._write("gen-1", rows=[make_row(doc_id="o'brien"),
                                   make_row(doc_id="doc-b")])
        table = self._table("gen-1")
        self.assertEqual(
            lancedb_store.delete_by_doc_id(table, "o'brien"), 1)
        self.assertEqual(lancedb_store.count_by_doc_id(table, "o'brien"), 0)
        self.assertEqual(table.count_rows(), 1)

    def test_delete_unknown_doc_is_noop(self) -> None:
        self._write("gen-1")
        self.assertEqual(
            lancedb_store.delete_by_doc_id(self._table("gen-1"), "nope"), 0)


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
