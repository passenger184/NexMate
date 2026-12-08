"""Unit tests for Personal Conversation Knowledge (rag/personal_store.py).

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_personal_store -v

Every filesystem path is a temporary directory and vectors are fake 4-dim
floats: no GPU and no model download. The real pinned lancedb is used, so the
SQL prefilter, metadata indexes and TTL purge are exercised for real.
"""

import json
import tempfile
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import lancedb

import config
from rag import metadata, personal_store


FP = {
    "model": "fake/embedder", "revision": "rev-1", "dimensions": 4,
    "metric": "cosine", "query_instruction": "q", "normalize": True,
}


def make_row(doc_id="p-doc-1", text="personal payroll notes", **over):
    row = {
        "vector": [0.1, 0.2, 0.3, 0.4],
        "text": text,
        "doc_id": doc_id,
        "document_id": doc_id,
        "ref_doc_id": doc_id,
        "section": "(top)",
        "site": "",
        "source_type": "company_doc",
        "title": "Personal",
        "updated": "2026-12-08",
        "url_or_path": f"attachment://{doc_id}",
        "visibility": "personal",
        "audience": "both",
        "erpnext_version": "16",
        "hash": metadata.hash_text(text),
    }
    row.update(over)
    return row


class _PersonalTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name) / "data"
        self.lancedb_dir = root / "lancedb_db"
        self.sidecar_dir = root / "generations" / "lancedb" / "personal"
        for attribute, value in (
            ("LANCEDB_DIR", self.lancedb_dir),
            ("PERSONAL_SIDECAR_DIR", self.sidecar_dir),
            ("PERSONAL_TTL_HOURS", 24.0),
            ("PERSONAL_PURGE_MAX_TABLES", 64),
            ("PERSONAL_MAX_SESSION_ID_CHARS", 200),
            ("PERSONAL_MAX_ROWS_PER_WRITE", 1000),
        ):
            patcher = mock.patch.object(config, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self._warnings_ctx = warnings.catch_warnings()
        self._warnings_ctx.__enter__()
        self.addCleanup(self._warnings_ctx.__exit__, None, None, None)
        warnings.simplefilter("ignore")

    def write(self, session_id="ses-a", rows=None, **kwargs):
        rows = [make_row()] if rows is None else rows
        kwargs.setdefault("fingerprint", dict(FP))
        return personal_store.write_personal_rows(
            session_id, rows, **kwargs)

    def table(self, session_id="ses-a"):
        return lancedb.connect(str(self.lancedb_dir)).open_table(
            personal_store.session_table_name(session_id))

    def sidecar(self, session_id="ses-a") -> Path:
        return personal_store._sidecar_path(
            personal_store.session_table_name(session_id))

    def age_sidecar(self, session_id, hours=48):
        path = self.sidecar(session_id)
        record = json.loads(path.read_text(encoding="utf-8"))
        old = (datetime.now(timezone.utc)
               - timedelta(hours=hours)).isoformat(timespec="seconds")
        record["last_access_utc"] = old
        record["last_write_utc"] = old
        path.write_text(json.dumps(record), encoding="utf-8")


class SessionIdValidationTest(unittest.TestCase):
    def test_accepts_bounded_strings(self) -> None:
        for value in ("ses-abc", "a" * 200, "chat:42/thread 7", "ünïcode-✓"):
            with self.subTest(value=value):
                self.assertEqual(
                    personal_store.validate_session_id(value), value)

    def test_rejects_unbounded_or_malformed(self) -> None:
        with mock.patch.object(config, "PERSONAL_MAX_SESSION_ID_CHARS", 5):
            for value in (None, 42, b"ses", "", "   ", " lead", "trail ",
                          "abcdef", "a\x00b", "a\nb", "a\x7fb", "\ud800"):
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        personal_store.validate_session_id(value)


class TableNameTest(unittest.TestCase):
    def test_table_name_is_a_bounded_hash(self) -> None:
        name = personal_store.session_table_name("ses-a")
        self.assertTrue(name.startswith("personal__"))
        self.assertEqual(len(name), len("personal__") + 16)
        self.assertEqual(name, personal_store.session_table_name("ses-a"))
        self.assertNotEqual(name,
                            personal_store.session_table_name("ses-b"))
        self.assertNotIn("ses-a", name)

    def test_path_like_session_ids_never_reach_the_table_name(self) -> None:
        # Control chars are refused ...
        with self.assertRaises(ValueError):
            personal_store.session_table_name("../../etc/passwd\x00")
        # ... and a traversal-looking printable id is hashed, never
        # concatenated into the table name.
        name = personal_store.session_table_name("../../etc/passwd")
        self.assertNotIn("/", name)
        self.assertNotIn("..", name)

    def test_checked_table_name_rejects_foreign_names(self) -> None:
        for value in ("chunks__gen-1", "personal__short",
                      "personal__" + "A" * 16, "personal__" + "g" * 16,
                      "personal__../../x", "", None, 7):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    personal_store.checked_table_name(value)


class WriteTest(_PersonalTestBase):
    def test_write_creates_table_indexes_and_sidecar(self) -> None:
        result = self.write()
        self.assertTrue(result["created"])
        self.assertEqual(result["rows"], 1)
        self.assertTrue(personal_store.personal_table_exists("ses-a"))
        table = self.table()
        self.assertEqual(table.count_rows(), 1)
        indexed = {column for index in table.list_indices()
                   for column in index.columns}
        self.assertEqual(indexed,
                         {"site", "audience", "erpnext_version", "visibility"})
        self.assertTrue(self.sidecar().exists())

    def test_write_appends(self) -> None:
        self.write()
        result = self.write(rows=[make_row("p-doc-2", "second note")])
        self.assertFalse(result["created"])
        self.assertEqual(self.table().count_rows(), 2)

    def test_write_stamps_personal_scope(self) -> None:
        row = make_row()
        row.pop("visibility")
        self.write(rows=[row])
        stored = self.table().to_arrow().to_pylist()[0]
        self.assertEqual(stored["visibility"], "personal")
        self.assertEqual(stored["session_id"], "ses-a")

    def test_write_refuses_company_rows(self) -> None:
        with self.assertRaises(ValueError):
            self.write(rows=[make_row(visibility="company")])
        self.assertFalse(personal_store.personal_table_exists("ses-a"))

    def test_write_refuses_a_foreign_session_id(self) -> None:
        with self.assertRaises(ValueError):
            self.write(rows=[make_row(session_id="ses-b")])

    def test_write_refuses_invalid_rows(self) -> None:
        bad_rows = [
            make_row(vector=[0.1, 0.2]),            # wrong dimension
            make_row(vector=[0.1, 0.2, float("nan"), 0.4]),
            make_row(text="   "),
            make_row(hash=""),                       # metadata contract
            {key: value for key, value in make_row().items()
             if key != "vector"},
        ]
        for row in bad_rows:
            with self.subTest(row=row):
                with self.assertRaises(ValueError):
                    self.write(rows=[row])

    def test_write_refuses_empty_and_oversized_batches(self) -> None:
        with self.assertRaises(ValueError):
            self.write(rows=[])
        with mock.patch.object(config, "PERSONAL_MAX_ROWS_PER_WRITE", 1):
            with self.assertRaises(ValueError):
                self.write(rows=[make_row("a"), make_row("b")])

    def test_write_refuses_an_invalid_fingerprint(self) -> None:
        with self.assertRaises(ValueError):
            personal_store.write_personal_rows(
                "ses-a", [make_row()], fingerprint={"model": "x"})

    def test_write_refuses_an_incompatible_embedding_configuration(self) -> None:
        self.write()
        with self.assertRaises(ValueError):
            self.write(rows=[make_row("p-doc-2")],
                       fingerprint=dict(FP, model="other/model"))


class SearchTest(_PersonalTestBase):
    def test_search_returns_scored_rows(self) -> None:
        self.write()
        rows = personal_store.search_personal(
            "ses-a", [0.1, 0.2, 0.3, 0.4])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["doc_id"], "p-doc-1")
        self.assertEqual(rows[0]["session_id"], "ses-a")
        self.assertAlmostEqual(rows[0]["vector_score"], 1.0, places=5)

    def test_search_without_a_table_is_empty(self) -> None:
        self.assertEqual(
            personal_store.search_personal("ses-a", [0.1, 0.2, 0.3, 0.4]), [])

    def test_search_prefilters_the_session_even_inside_its_own_table(self) -> None:
        # A rogue row written straight into ses-a's table (bypassing the
        # writer) with ses-b's session id must never be returned.
        self.write()
        self.table().add([make_row("rogue", session_id="ses-b")])
        self.assertEqual(self.table().count_rows(), 2)
        rows = personal_store.search_personal(
            "ses-a", [0.1, 0.2, 0.3, 0.4])
        self.assertEqual([row["doc_id"] for row in rows], ["p-doc-1"])
        self.assertEqual(
            personal_store.search_personal("ses-b", [0.1, 0.2, 0.3, 0.4]), [])

    def test_search_bounds(self) -> None:
        self.write()
        self.assertEqual(
            personal_store.search_personal(
                "ses-a", [0.1, 0.2, 0.3, 0.4], top_k=0), [])
        with self.assertRaises(ValueError):
            personal_store.search_personal(
                "ses-a", [0.1, 0.2, 0.3, 0.4], top_k=-1)
        for vector in ([], [0.1, "x"], [0.1, float("inf")], "not-a-vector"):
            with self.subTest(vector=vector):
                with self.assertRaises(ValueError):
                    personal_store.search_personal("ses-a", vector)

    def test_search_refuses_a_query_of_the_wrong_dimension(self) -> None:
        self.write()
        with self.assertRaises(ValueError):
            personal_store.search_personal("ses-a", [0.1, 0.2, 0.3])

    def test_quoted_session_ids_are_escaped_in_the_filter(self) -> None:
        session = "ses-o'brien"
        self.write(session)
        rows = personal_store.search_personal(
            session, [0.1, 0.2, 0.3, 0.4])
        self.assertEqual([row["doc_id"] for row in rows], ["p-doc-1"])
        self.assertIn("''", personal_store.session_filter(session))


class DeleteTest(_PersonalTestBase):
    def test_delete_drops_table_and_sidecar(self) -> None:
        self.write()
        self.assertTrue(personal_store.delete_personal_session("ses-a"))
        self.assertFalse(personal_store.personal_table_exists("ses-a"))
        self.assertFalse(self.sidecar().exists())
        self.assertEqual(
            personal_store.search_personal("ses-a", [0.1, 0.2, 0.3, 0.4]), [])
        # Idempotent: a second delete reports nothing removed.
        self.assertFalse(personal_store.delete_personal_session("ses-a"))


class TtlPurgeTest(_PersonalTestBase):
    def test_expired_session_is_dropped_and_fresh_one_kept(self) -> None:
        self.write("ses-a")
        self.write("ses-b")
        self.age_sidecar("ses-a", hours=48)
        now = datetime.now(timezone.utc)
        purged = personal_store.purge_expired_personal(24, now=now)
        self.assertEqual(
            purged, [personal_store.session_table_name("ses-a")])
        self.assertFalse(personal_store.personal_table_exists("ses-a"))
        self.assertTrue(personal_store.personal_table_exists("ses-b"))

    def test_purge_is_bounded_and_makes_progress(self) -> None:
        self.write("ses-a")
        self.write("ses-b")
        self.age_sidecar("ses-a")
        self.age_sidecar("ses-b")
        with mock.patch.object(config, "PERSONAL_PURGE_MAX_TABLES", 1):
            first = personal_store.purge_expired_personal(24)
            second = personal_store.purge_expired_personal(24)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertFalse(personal_store.personal_table_exists("ses-a"))
        self.assertFalse(personal_store.personal_table_exists("ses-b"))

    def test_purge_runs_on_read_and_write(self) -> None:
        self.write("ses-a")
        self.age_sidecar("ses-a")
        # A read of another session purges the expired one first.
        personal_store.search_personal("ses-b", [0.1, 0.2, 0.3, 0.4])
        self.assertFalse(personal_store.personal_table_exists("ses-a"))
        self.write("ses-a")
        self.age_sidecar("ses-a")
        self.write("ses-b")
        self.assertFalse(personal_store.personal_table_exists("ses-a"))

    def test_corrupt_sidecar_fails_toward_deletion(self) -> None:
        self.write("ses-a")
        self.sidecar().write_text("{not json", encoding="utf-8")
        purged = personal_store.purge_expired_personal(24)
        self.assertEqual(
            purged, [personal_store.session_table_name("ses-a")])
        self.assertFalse(personal_store.personal_table_exists("ses-a"))

    def test_stray_files_are_ignored(self) -> None:
        self.write("ses-a")
        stray = self.sidecar_dir / "notes.json"
        stray.parent.mkdir(parents=True, exist_ok=True)
        stray.write_text("{}", encoding="utf-8")
        self.assertEqual(personal_store.purge_expired_personal(24), [])
        self.assertTrue(stray.exists())
        self.assertTrue(personal_store.personal_table_exists("ses-a"))

    def test_invalid_ttl_is_rejected(self) -> None:
        for value in (0, -1, float("nan")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    personal_store.purge_expired_personal(value)
        with self.assertRaises(ValueError):
            personal_store.ttl_hours(
                type("S", (), {"personal_ttl_hours": -5})())


if __name__ == "__main__":
    unittest.main()
