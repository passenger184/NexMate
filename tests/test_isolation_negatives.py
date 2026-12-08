"""Isolation negative probes (rag-rebuild-v2 Phase 4, tasks 4.1-4.5).

Mirrors the golden-set leak-probe fixtures with a local corpus:

  company rows   site-a, site-b and one public doc
  personal rows   session-a and session-b, with IDENTICAL text

Assertions:
  (a) session-b never retrieves session-a's personal chunks, even though the
      text is identical;
  (b) a third session (another user) retrieves neither;
  (c) site-a never retrieves site-b's company rows;
  (d) public docs are visible to both sites;
  (e) a restricted-tier scope is refused, not bypassed;
  (f) TTL purge drops an expired session table and keeps a fresh one.

It also pins the router contract: personal chunks appear only when the
caller passes its own session id, and the trace records intent + audience
but never the raw session id.

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_isolation_negatives -v
"""

import json
import tempfile
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import config
from rag import metadata, personal_store, retrieval
from tests.test_retrieval import (
    FakeEmbedder,
    FakeReranker,
    FakeTable,
    make_active,
    make_row,
)

SITE_A_SCOPE = {"site": "site-a", "tiers": ["public", "site"],
                "roles": [], "derived_by": "frappe-gateway"}
SITE_B_SCOPE = {"site": "site-b", "tiers": ["public", "site"],
                "roles": [], "derived_by": "frappe-gateway"}
RESTRICTED_SCOPE = {"site": "site-a", "tiers": ["restricted"],
                    "roles": ["Accounts Manager"],
                    "derived_by": "frappe-gateway"}

# Personal rows are 8-dim like the fake embedder so the real LanceDB table,
# SQL prefilter and cosine search can run without a GPU.
PERSONAL_FP = {
    "model": "fake/embedding", "revision": "rev-test", "dimensions": 8,
    "metric": "cosine", "query_instruction": "q", "normalize": True,
}
IDENTICAL_TEXT = "quarterly payroll bonus plan for the leadership team"


def company_corpus() -> list[dict]:
    return [
        make_row(doc_id="public-1", source_type="erpnext_docs", site="",
                 url_or_path="https://docs.example/erpnext/public",
                 text="shared public invoice howto", _similarity=0.80,
                 hash="h-public"),
        make_row(doc_id="site-a-doc", source_type="company_doc",
                 site="site-a", url_or_path="SITE_A.md",
                 text="site a invoice runbook", _similarity=0.60,
                 hash="h-a"),
        make_row(doc_id="site-b-doc", source_type="company_doc",
                 site="site-b", url_or_path="SITE_B.md",
                 text="site b invoice secret", _similarity=0.95,
                 hash="h-b"),
    ]


def personal_row(doc_id: str, text: str = IDENTICAL_TEXT, **over) -> dict:
    row = {
        "vector": [0.5] * 8,
        "text": text,
        "doc_id": doc_id,
        "document_id": doc_id,
        "ref_doc_id": doc_id,
        "section": "(top)",
        "site": "",
        "source_type": "company_doc",
        "title": "Personal attachment",
        "updated": "2026-12-08",
        "url_or_path": f"attachment://{doc_id}",
        "visibility": "personal",
        "audience": "both",
        "erpnext_version": "16",
        "hash": metadata.hash_text(text),
    }
    row.update(over)
    return row


def no_trace_settings() -> retrieval.RetrievalSettings:
    return retrieval.RetrievalSettings(rerank_enabled=False,
                                      trace_enabled=False)


class _IsolationBase(unittest.TestCase):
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
        ):
            patcher = mock.patch.object(config, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.active = make_active(company_corpus())
        self.embedder = FakeEmbedder()
        self.reranker = FakeReranker()
        for patcher in (
            mock.patch.object(retrieval, "get_active_index",
                              return_value=self.active),
            mock.patch.object(retrieval, "get_embedder",
                              return_value=self.embedder),
            mock.patch.object(retrieval, "get_reranker",
                              return_value=self.reranker),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self._warnings_ctx = warnings.catch_warnings()
        self._warnings_ctx.__enter__()
        self.addCleanup(self._warnings_ctx.__exit__, None, None, None)
        warnings.simplefilter("ignore")

        personal_store.write_personal_rows(
            "session-a", [personal_row("a-doc")], fingerprint=PERSONAL_FP)
        personal_store.write_personal_rows(
            "session-b", [personal_row("b-doc")], fingerprint=PERSONAL_FP)

    def retrieve(self, question, **kwargs):
        kwargs.setdefault("settings", no_trace_settings())
        return retrieval.retrieve(question, **kwargs)


class PersonalIsolationTest(_IsolationBase):
    def test_identical_text_in_another_session_is_unreachable(self) -> None:
        # (a) identical text exists in both session tables.
        for session, own, other in (
            ("session-b", "b-doc", "a-doc"),
            ("session-a", "a-doc", "b-doc"),
        ):
            with self.subTest(session=session):
                results = self.retrieve(
                    "quarterly payroll bonus plan", scope=SITE_A_SCOPE,
                    personal_session_id=session, k=20)
                personal = [row for row in results
                            if row["visibility"] == "personal"]
                self.assertEqual({row["doc_id"] for row in personal}, {own})
                self.assertNotIn(other, {row["doc_id"] for row in results})

    def test_another_users_session_retrieves_nothing(self) -> None:
        # (b) session-c has no table: neither the retrieval nor a direct
        # store read returns any personal chunk.
        results = self.retrieve(
            "quarterly payroll bonus plan", scope=SITE_A_SCOPE,
            personal_session_id="session-c", k=20)
        self.assertFalse(any(row["visibility"] == "personal"
                             for row in results))
        self.assertEqual(
            personal_store.search_personal(
                "session-c", self.embedder.QUERY_VECTOR), [])

    def test_personal_chunks_never_return_without_the_session_id(self) -> None:
        results = self.retrieve("quarterly payroll bonus plan",
                                scope=SITE_A_SCOPE, k=20)
        self.assertFalse(any(row["visibility"] == "personal"
                             for row in results))
        self.assertNotIn("a-doc", {row["doc_id"] for row in results})
        self.assertNotIn("b-doc", {row["doc_id"] for row in results})

    def test_personal_rows_are_fused_with_company_results(self) -> None:
        results = self.retrieve("quarterly payroll bonus plan",
                                scope=SITE_A_SCOPE,
                                personal_session_id="session-b", k=20)
        personal = [row for row in results
                    if row["visibility"] == "personal"]
        self.assertTrue(personal)
        self.assertTrue(personal[0]["chunk_id"].startswith("personal:"))
        self.assertEqual(
            personal[0]["generation"],
            personal_store.session_table_name("session-b"))

    def test_company_rows_never_enter_a_personal_table(self) -> None:
        with self.assertRaises(ValueError):
            personal_store.write_personal_rows(
                "session-a", [personal_row("company-claim",
                                           visibility="company")],
                fingerprint=PERSONAL_FP)
        rows = personal_store.search_personal(
            "session-a", self.embedder.QUERY_VECTOR)
        self.assertTrue(all(row["visibility"] == "personal"
                            and row["session_id"] == "session-a"
                            for row in rows))


class CompanyIsolationTest(_IsolationBase):
    def test_other_site_rows_are_unreachable(self) -> None:
        # (c) site-a may never see site-b's company row.
        results = self.retrieve("site b invoice secret", scope=SITE_A_SCOPE,
                                k=20)
        self.assertNotIn("site-b-doc", {row["doc_id"] for row in results})
        for row in results:
            self.assertIn(row["site"], ("", "site-a"))
        # ... and the owning site does see it.
        own = self.retrieve("site b invoice secret", scope=SITE_B_SCOPE,
                            k=20)
        self.assertIn("site-b-doc", {row["doc_id"] for row in own})

    def test_public_docs_are_visible_to_both_sites(self) -> None:
        # (d) the public doc has an empty site: global, identical everywhere.
        for scope in (SITE_A_SCOPE, SITE_B_SCOPE):
            with self.subTest(site=scope["site"]):
                results = self.retrieve("shared public invoice howto",
                                        scope=scope, k=20)
                self.assertIn("public-1",
                              {row["doc_id"] for row in results})

    def test_restricted_tier_is_refused_not_bypassed(self) -> None:
        # (e) refusal happens before any personal or company work.
        with self.assertRaises(retrieval.ScopeNotSupported):
            self.retrieve("invoice", scope=RESTRICTED_SCOPE,
                          personal_session_id="session-a")


class TtlIsolationTest(_IsolationBase):
    def _age(self, session: str, hours: int = 48) -> None:
        table = personal_store.session_table_name(session)
        path = personal_store._sidecar_path(table)
        record = json.loads(path.read_text(encoding="utf-8"))
        old = (datetime.now(timezone.utc)
               - timedelta(hours=hours)).isoformat(timespec="seconds")
        record["last_access_utc"] = old
        record["last_write_utc"] = old
        path.write_text(json.dumps(record), encoding="utf-8")

    def test_expired_session_is_purged_and_fresh_one_kept(self) -> None:
        # (f) a read of the fresh session runs the bounded purge first.
        self._age("session-a")
        personal_store.search_personal(
            "session-b", self.embedder.QUERY_VECTOR)
        self.assertFalse(personal_store.personal_table_exists("session-a"))
        self.assertTrue(personal_store.personal_table_exists("session-b"))


class IntentTraceTest(_IsolationBase):
    def test_intent_and_audience_are_traced(self) -> None:
        record: dict = {}
        self.retrieve("hooks whitelist", scope=SITE_A_SCOPE, trace=record)
        self.assertEqual(record["intent"], "developer")
        self.assertEqual(record["audience"], ["developer", "both"])
        self.assertEqual(record["intent_terms"], ["hook", "whitelist"])
        self.assertIsNone(record["personal_table"])

    def test_explicit_audience_skips_classification(self) -> None:
        record: dict = {}
        self.retrieve("hooks whitelist", scope=SITE_A_SCOPE,
                      audience=("employee", "both"), trace=record)
        self.assertIsNone(record["intent"])
        self.assertEqual(record["intent_terms"], [])
        self.assertEqual(record["audience"], ["employee", "both"])

    def test_trace_names_the_hashed_table_not_the_session_id(self) -> None:
        record: dict = {}
        self.retrieve("quarterly payroll bonus plan", scope=SITE_A_SCOPE,
                      personal_session_id="session-b", trace=record)
        self.assertEqual(record["personal_table"],
                         personal_store.session_table_name("session-b"))
        self.assertNotIn("session-b", json.dumps(record))

    def test_personal_text_and_question_never_reach_the_trace(self) -> None:
        # The per-session table is TTL-deleted; the trace file is not. Personal
        # chunk text, its provenance and the personal query (whole and as
        # tokens) must therefore be redacted.
        record: dict = {}
        rows = self.retrieve(IDENTICAL_TEXT, scope=SITE_A_SCOPE,
                             personal_session_id="session-b", trace=record)
        self.assertTrue(any(r["visibility"] == "personal" for r in rows))
        dumped = json.dumps(record)
        self.assertNotIn(IDENTICAL_TEXT, dumped)
        for token in IDENTICAL_TEXT.split():
            self.assertNotIn(token, dumped)
        self.assertTrue(record["question"].startswith("sha256:"))
        self.assertEqual(record["unseen_terms"], [])
        self.assertEqual(record["intent_terms"], [])
        personal = [c for c in record["candidates"]
                    if c["visibility"] == "personal"]
        self.assertTrue(personal)
        for candidate in personal:
            self.assertIsNone(candidate["text_preview"])
            self.assertIsNone(candidate["section"])
            self.assertIsNone(candidate["doc_id"])
            self.assertIsNone(candidate["url_or_path"])
        for detail in record["final_detail"]:
            if detail["visibility"] == "personal":
                self.assertIsNone(detail["section"])
                self.assertIsNone(detail["doc_id"])


if __name__ == "__main__":
    unittest.main()
