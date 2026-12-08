"""Unit tests for the serving retrieval path (rag-rebuild-v2 Phase 3).

Everything model-related is faked: a fake LanceDB table (which evaluates the
generated SQL predicate with a tiny parser, so filter tests prove real
exclusion), a fake embedder and a fake reranker. Real components kept: the
BM25 index (built from the fixture rows through
``KeywordIndex.from_lancedb_table``), the RRF math, the confidence logic and
the JSONL trace writer.

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_retrieval -v
"""

import io
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pyarrow as pa

from rag import keyword_index, lancedb_store, metadata, retrieval
from rag.retrieval import (
    ActiveIndex,
    RetrievalSettings,
    classify_confidence,
    build_filter,
    retrieve,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_SCOPE = {"site": "frontend", "tiers": ["public", "site"],
                  "roles": [], "derived_by": "frappe-gateway"}


# --- fixture corpus ----------------------------------------------------------

def make_row(**over) -> dict:
    row = {
        "doc_id": "pub-a", "document_id": "pub-a", "ref_doc_id": "pub-a",
        "section": "(top)", "site": "", "source_type": "erpnext_docs",
        "title": "Public A", "updated": "2026-12-01",
        "url_or_path": "https://docs.example/erpnext/a",
        "visibility": "company", "audience": "both",
        "erpnext_version": "16", "hash": "hash-a",
        "text": "accounts payable invoice payment terms",
        "_similarity": 0.50,
    }
    row.update(over)
    return row


def corpus() -> list[dict]:
    return [
        make_row(doc_id="pub-a", url_or_path="https://docs.example/erpnext/a",
                 text="accounts payable invoice payment terms",
                 _similarity=0.90, hash="h-a"),
        make_row(doc_id="pub-b", source_type="framework_docs",
                 url_or_path="https://docs.example/framework/b",
                 text="doctype controller hooks whitelist",
                 _similarity=0.80, hash="h-b"),
        make_row(doc_id="co-front", source_type="company_doc",
                 site="frontend", url_or_path="PROJECT.md",
                 text="company project runbook deployment notes",
                 _similarity=0.70, hash="h-c"),
        make_row(doc_id="co-other", source_type="company_doc",
                 site="other", url_or_path="SECRET.md",
                 text="other site secret migration plan",
                 _similarity=0.60, hash="h-d"),
        make_row(doc_id="pers", source_type="company_doc", site="frontend",
                 visibility="personal", url_or_path="personal.md",
                 text="personal payroll notes", session_id="ses-1",
                 _similarity=0.99, hash="h-e"),
        make_row(doc_id="old", erpnext_version="15",
                 url_or_path="https://docs.example/erpnext/old",
                 text="old version invoice docs", _similarity=0.95,
                 hash="h-f"),
        make_row(doc_id="emp", source_type="framework_docs",
                 audience="employee",
                 url_or_path="https://docs.example/framework/emp",
                 text="employee onboarding workflow procedure",
                 _similarity=0.40, hash="h-g"),
        make_row(doc_id="dev", source_type="framework_docs",
                 audience="developer",
                 url_or_path="https://docs.example/framework/dev",
                 text="developer api reference code symbols",
                 _similarity=0.30, hash="h-h"),
    ]


# --- a tiny SQL evaluator for the generated predicate (test-only) -------------

_SQL_TOKEN_RE = re.compile(
    r"\s*(?:(?P<punct>[(),=])|(?P<str>'(?:[^']|'')*')"
    r"|(?P<word>[A-Za-z_][A-Za-z0-9_]*))")


def _sql_tokens(sql: str) -> list:
    tokens, pos = [], 0
    while pos < len(sql):
        match = _SQL_TOKEN_RE.match(sql, pos)
        if not match:
            raise ValueError(f"cannot tokenize SQL at {sql[pos:]!r}")
        if match.group("punct"):
            tokens.append(match.group("punct"))
        elif match.group("str"):
            tokens.append(("str", match.group("str")[1:-1].replace("''", "'")))
        else:
            tokens.append(("word", match.group("word")))
        pos = match.end()
    return tokens


class _SqlParser:
    def __init__(self, tokens):
        self.tokens, self.pos = tokens, 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self):
        token = self.peek()
        self.pos += 1
        return token

    def parse(self):
        predicate = self._or()
        assert self.peek() is None, self.peek()
        return predicate

    def _or(self):
        parts = [self._and()]
        while self.peek() == ("word", "OR"):
            self.take()
            parts.append(self._and())
        return lambda row: any(part(row) for part in parts)

    def _and(self):
        parts = [self._factor()]
        while self.peek() == ("word", "AND"):
            self.take()
            parts.append(self._factor())
        return lambda row: all(part(row) for part in parts)

    def _factor(self):
        if self.peek() == "(":
            self.take()
            predicate = self._or()
            assert self.take() == ")"
            return predicate
        column = self.take()
        assert column[0] == "word", column
        operator = self.take()
        if operator == ("word", "IN"):
            assert self.take() == "("
            values = []
            while True:
                token = self.take()
                if token == ")":
                    break
                if token == ",":
                    continue
                values.append(token[1])
            return lambda row, c=column[1], v=tuple(values): \
                str(row.get(c) or "") in v
        assert operator == "=", operator
        value = self.take()
        assert value[0] == "str", value
        return lambda row, c=column[1], v=value[1]: \
            str(row.get(c) or "") == v


def parse_filter(sql: str):
    return _SqlParser(_sql_tokens(sql)).parse()


# --- fakes -------------------------------------------------------------------

class FakeEmbedder:
    # Normalized vectors so the recorded cosine is exactly reproducible:
    # query . document = 0.5 / (1 * sqrt(8 * 0.25)) = 0.5 / sqrt(2).
    QUERY_VECTOR = [1.0] + [0.0] * 7
    DOCUMENT_VECTOR = [0.5] * 8

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.document_batches: list[list[str]] = []

    def encode_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return list(self.QUERY_VECTOR)

    def encode_documents(self, texts) -> list[list[float]]:
        texts = list(texts)
        self.document_batches.append(texts)
        return [list(self.DOCUMENT_VECTOR) for _ in texts]

    def fingerprint(self) -> dict:
        return {"model": "fake-embedding", "revision": "rev-test",
                "dimensions": 1024, "metric": "cosine",
                "query_instruction": "q", "normalize": True}


class FakeReranker:
    def __init__(self, scorer=None) -> None:
        self.scorer = scorer or (lambda query, passage: 0.5)
        self.calls: list[tuple] = []

    def rerank(self, query: str, passages) -> list[float]:
        passages = list(passages)
        self.calls.append((query, passages))
        return [float(self.scorer(query, passage)) for passage in passages]


class FakeSearch:
    def __init__(self, table, vector) -> None:
        self.table, self.vector = table, vector
        self.predicate = None
        self.prefilter = None
        self.limit_n = None
        self.distance = None
        self.selected = None

    def distance_type(self, name):
        self.distance = name
        return self

    def where(self, predicate, prefilter=False):
        self.predicate, self.prefilter = predicate, prefilter
        return self

    def select(self, columns):
        self.selected = list(columns)
        return self

    def limit(self, n):
        self.limit_n = n
        return self

    def to_list(self):
        rows = self.table.rows
        if self.predicate is not None:
            match = parse_filter(self.predicate)
            rows = [row for row in rows if match(row)]
        rows = sorted(rows, key=lambda row: row["_similarity"], reverse=True)
        if self.limit_n is not None:
            rows = rows[:self.limit_n]
        output = []
        for row in rows:
            plain = {key: value for key, value in row.items()
                     if not key.startswith("_")}
            plain["_distance"] = 1.0 - row["_similarity"]
            output.append(plain)
        return output


class FakeTable:
    def __init__(self, rows) -> None:
        self.rows = rows
        self.searches: list[FakeSearch] = []

    def search(self, vector):
        search = FakeSearch(self, vector)
        self.searches.append(search)
        return search

    def to_lance(self):
        arrow = pa.Table.from_pylist([
            {key: value for key, value in row.items()
             if not key.startswith("_")}
            for row in self.rows
        ])

        class _Lance:
            def to_table(self, columns=None):
                return arrow.select(columns) if columns else arrow
        return _Lance()


def make_active(rows) -> ActiveIndex:
    return ActiveIndex(generation="gen-test", table=FakeTable(rows),
                       keyword=keyword_index.KeywordIndex.from_lancedb_table(
                           FakeTable(rows)),
                       manifest={"id": "gen-test"})


def chunk(text: str, *, rerank=None, cosine=0.5) -> dict:
    return {"text": text, "vector_score": cosine, "rerank_score": rerank,
            "doc_id": "d", "section": "s", "url_or_path": "u"}


class _RetrievalBase(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = corpus()
        self.active = make_active(self.rows)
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

    def run_retrieve(self, question: str, **kwargs):
        kwargs.setdefault("settings", RetrievalSettings(trace_enabled=False))
        return retrieve(question, **kwargs)


# --- filters -----------------------------------------------------------------

class FilterBuildTest(unittest.TestCase):
    def test_default_filter(self) -> None:
        self.assertEqual(
            build_filter(),
            "visibility = 'company' AND erpnext_version = '16'")

    def test_site_is_or_global(self) -> None:
        self.assertEqual(
            build_filter(site="frontend"),
            "visibility = 'company' AND erpnext_version = '16' "
            "AND (site = '' OR site = 'frontend')")

    def test_quotes_are_escaped(self) -> None:
        predicate = build_filter(site="o'brien")
        self.assertIn("site = 'o''brien'", predicate)
        match = parse_filter(predicate)
        self.assertTrue(match({"visibility": "company",
                               "erpnext_version": "16", "site": "o'brien"}))
        self.assertFalse(match({"visibility": "company",
                                "erpnext_version": "16", "site": "other"}))

    def test_injection_stays_inside_one_literal(self) -> None:
        hostile = "x' OR '1'='1"
        predicate = build_filter(site=hostile)
        self.assertIn("site = 'x'' OR ''1''=''1'", predicate)
        match = parse_filter(predicate)
        base = {"visibility": "company", "erpnext_version": "16"}
        self.assertTrue(match({**base, "site": hostile}))
        self.assertFalse(match({**base, "site": "other"}))
        self.assertFalse(match({**base, "site": "x"}))

    def test_audience_and_source_types(self) -> None:
        predicate = build_filter(
            audience=("developer", "both"),
            source_types=("erpnext_docs", "framework_docs"))
        self.assertEqual(
            predicate,
            "visibility = 'company' AND erpnext_version = '16' "
            "AND audience IN ('developer', 'both') "
            "AND source_type IN ('erpnext_docs', 'framework_docs')")

    def test_invalid_values_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            build_filter(visibility="public")  # legacy tier, not a row value
        with self.assertRaises(ValueError):
            build_filter(audience="admin")
        with self.assertRaises(ValueError):
            build_filter(source_types=("bogus",))
        with self.assertRaises(ValueError):
            build_filter(site=7)
        with self.assertRaises(ValueError):
            build_filter(source_types=())
        with self.assertRaises(ValueError):
            build_filter(visibility=None, erpnext_version=None)


# --- keyword index builder ----------------------------------------------------

class KeywordIndexBuilderTest(unittest.TestCase):
    def test_from_lancedb_table_uses_stable_chunk_keys(self) -> None:
        rows = corpus()
        index = keyword_index.KeywordIndex.from_lancedb_table(FakeTable(rows))
        expected = [metadata.chunk_key(row) for row in rows]
        self.assertEqual(index.ids, expected)
        self.assertEqual(len(set(index.ids)), len(rows))
        first = expected[0]
        self.assertEqual(index.text_by_id[first], rows[0]["text"])
        self.assertEqual(index.row_by_id[first]["url_or_path"],
                         rows[0]["url_or_path"])
        hits = index.search("whitelist", 5)
        self.assertTrue(hits)
        self.assertEqual(hits[0]["id"], expected[1])

    def test_chunk_key_is_deterministic_and_content_addressed(self) -> None:
        row = make_row()
        self.assertEqual(metadata.chunk_key(dict(row)), metadata.chunk_key(row))
        changed = dict(row, text=row["text"] + " more")
        self.assertNotEqual(metadata.chunk_key(row), metadata.chunk_key(changed))

    def test_chunk_key_includes_site_and_visibility(self) -> None:
        # Identical doc_id/section/text in two sites (or company vs personal)
        # must never collide: fusion joins on this id.
        base = make_row(doc_id="same", section="s", text="identical text")
        frontend = dict(base, site="frontend", visibility="company")
        other_site = dict(base, site="other", visibility="company")
        personal = dict(base, site="frontend", visibility="personal")
        keys = {metadata.chunk_key(row)
                for row in (frontend, other_site, personal)}
        self.assertEqual(len(keys), 3)


# --- active generation -------------------------------------------------------

class ActiveIndexTest(unittest.TestCase):
    def setUp(self) -> None:
        retrieval.invalidate_active_index()
        self.addCleanup(retrieval.invalidate_active_index)

    def test_missing_generation_fails_loud(self) -> None:
        with mock.patch.object(lancedb_store, "active_generation",
                               return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                retrieval.get_active_index()
        self.assertIn("No active LanceDB generation", str(ctx.exception))

    def test_revoked_generation_refuses_to_serve(self) -> None:
        with mock.patch.object(lancedb_store, "active_generation",
                               return_value="gen-x"), \
                mock.patch.object(lancedb_store, "is_revoked",
                                  return_value=True):
            with self.assertRaises(RuntimeError) as ctx:
                retrieval.get_active_index()
        self.assertIn("revoked", str(ctx.exception))

    def test_fingerprint_mismatch_refuses_to_serve(self) -> None:
        manifest = {"id": "gen-x", "embedding_fingerprint": {
            "model": "other", "revision": "r", "dimensions": 512,
            "metric": "cosine", "query_instruction": "q", "normalize": True}}
        with mock.patch.object(lancedb_store, "active_generation",
                               return_value="gen-x"), \
                mock.patch.object(lancedb_store, "is_revoked",
                                  return_value=False), \
                mock.patch.object(lancedb_store, "read_manifest",
                                  return_value=manifest), \
                mock.patch.object(retrieval, "get_embedder",
                                  return_value=FakeEmbedder()):
            with self.assertRaises(RuntimeError) as ctx:
                retrieval.get_active_index()
        self.assertIn("incompatible", str(ctx.exception))

    def test_active_generation_is_opened_once_and_cached(self) -> None:
        table = FakeTable(corpus())
        manifest = {"id": "gen-x",
                    "embedding_fingerprint": FakeEmbedder().fingerprint()}
        with mock.patch.object(lancedb_store, "active_generation",
                               return_value="gen-x"), \
                mock.patch.object(lancedb_store, "is_revoked",
                                  return_value=False), \
                mock.patch.object(lancedb_store, "read_manifest",
                                  return_value=manifest), \
                mock.patch.object(lancedb_store, "open_generation_table",
                                  return_value=table) as open_table, \
                mock.patch.object(retrieval, "get_embedder",
                                  return_value=FakeEmbedder()):
            first = retrieval.get_active_index()
            second = retrieval.get_active_index()
        self.assertIs(first, second)
        open_table.assert_called_once_with("gen-x")
        self.assertEqual(first.generation, "gen-x")
        self.assertGreater(len(first.keyword.ids), 0)


# --- retrieval ---------------------------------------------------------------

class RetrievalTest(_RetrievalBase):
    def test_default_returns_rerank_top_k_ordered_by_rerank(self) -> None:
        self.reranker.scorer = (
            lambda query, passage: 0.9 if "accounts" in passage else 0.1)
        # Explicit broad audience: this test pins rerank ordering, not the
        # Phase 4 intent filter (which would exclude the developer-only row
        # for an employee-flavoured question).
        results = self.run_retrieve(
            "accounts payable", audience=("employee", "developer", "both"))
        self.assertEqual(len(results), 4)
        self.assertIn("accounts", results[0]["text"])
        scores = [row["rerank_score"] for row in results]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_k_overrides_rerank_top_k(self) -> None:
        self.assertEqual(len(self.run_retrieve("invoice", k=2)), 2)

    def test_rerank_pool_is_capped(self) -> None:
        self.run_retrieve(
            "invoice", settings=RetrievalSettings(rerank_pool=2,
                                                  trace_enabled=False))
        self.assertEqual(len(self.reranker.calls[0][1]), 2)

    def test_rerank_disabled_keeps_fusion_order(self) -> None:
        results = self.run_retrieve(
            "invoice", settings=RetrievalSettings(
                rerank_enabled=False, trace_enabled=False))
        self.assertEqual(self.reranker.calls, [])
        rrf = [row["rrf_score"] for row in results]
        self.assertEqual(rrf, sorted(rrf, reverse=True))
        self.assertTrue(all(row["rerank_score"] is None for row in results))

    def test_keyword_weight_changes_fusion_order(self) -> None:
        vector_only = self.run_retrieve(
            "hooks whitelist",
            settings=RetrievalSettings(
                keyword_weight=0.0, rerank_enabled=False,
                trace_enabled=False))
        hybrid = self.run_retrieve(
            "hooks whitelist",
            settings=RetrievalSettings(
                keyword_weight=1.5, rerank_enabled=False,
                trace_enabled=False))
        self.assertEqual(vector_only[0]["doc_id"], "pub-a")
        # pub-b is only vector rank 2 but BM25 rank 1: the lexical weight
        # lifts it above the vector-only leader.
        self.assertEqual(hybrid[0]["doc_id"], "pub-b")

    def test_scope_none_degrades_to_public_only(self) -> None:
        results = self.run_retrieve(
            "company project runbook deployment", k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        self.assertTrue(results)
        for row in results:
            self.assertIn(row["source_type"], retrieval.PUBLIC_SOURCE_TYPES)
        self.assertNotIn("PROJECT.md", [row["url_or_path"] for row in results])

    def test_company_scope_sees_own_site_but_not_other_site(self) -> None:
        results = self.run_retrieve(
            "secret migration runbook", scope=FRONTEND_SCOPE, k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        paths = [row["url_or_path"] for row in results]
        self.assertIn("PROJECT.md", paths)
        self.assertNotIn("SECRET.md", paths)

    def test_include_company_false_restricts_to_public_docs(self) -> None:
        results = self.run_retrieve(
            "company project runbook deployment", scope=FRONTEND_SCOPE,
            include_company=False, k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        self.assertTrue(results)
        for row in results:
            self.assertIn(row["source_type"], retrieval.PUBLIC_SOURCE_TYPES)

    def test_personal_rows_are_never_returned(self) -> None:
        for scope in (None, FRONTEND_SCOPE):
            results = self.run_retrieve(
                "personal payroll notes", scope=scope, k=10,
                settings=RetrievalSettings(rerank_enabled=False,
                                           trace_enabled=False))
            self.assertNotIn("personal.md",
                             [row["url_or_path"] for row in results])

    def test_erpnext_version_filter_excludes_older_docs(self) -> None:
        results = self.run_retrieve(
            "old version invoice docs", k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        self.assertNotIn("https://docs.example/erpnext/old",
                         [row["url_or_path"] for row in results])

    def test_lexical_candidates_respect_site_scope(self) -> None:
        # "secret migration" appears only on the other site's document; the
        # BM25 hit must be filtered before fusion.
        results = self.run_retrieve(
            "secret migration", scope=FRONTEND_SCOPE, k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        self.assertNotIn("SECRET.md", [row["url_or_path"] for row in results])

    def test_audience_filter(self) -> None:
        results = self.run_retrieve(
            "employee onboarding workflow", audience=("employee", "both"),
            k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        doc_ids = {row["doc_id"] for row in results}
        self.assertIn("emp", doc_ids)
        self.assertIn("pub-a", doc_ids)  # 'both'
        self.assertNotIn("dev", doc_ids)

    def test_invalid_scope_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.run_retrieve("invoice", scope={"site": "frontend"})

    def test_result_carries_scores_and_provenance(self) -> None:
        results = self.run_retrieve("accounts payable invoice")
        row = results[0]
        for key in ("doc_id", "section", "url_or_path", "source_type",
                    "audience", "erpnext_version", "generation", "text",
                    "vector_score", "bm25_score", "rrf_score",
                    "rerank_score"):
            self.assertIn(key, row)
        self.assertEqual(row["generation"], "gen-test")
        self.assertEqual(row["visibility"], "company")

    def test_vector_search_pins_prefilter(self) -> None:
        # Authorization must be applied INSIDE the LanceDB query
        # (prefilter=True), not after a top-k slice.
        self.run_retrieve("invoice")
        search = self.active.table.searches[0]
        self.assertIs(search.prefilter, True)
        self.assertEqual(search.distance, "cosine")

    def test_version_filter_is_a_setting(self) -> None:
        default = self.run_retrieve(
            "old version invoice docs", k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        self.assertNotIn("old", [row["doc_id"] for row in default])
        v15 = self.run_retrieve(
            "old version invoice docs", k=10,
            settings=RetrievalSettings(erpnext_version="15",
                                       rerank_enabled=False,
                                       trace_enabled=False))
        self.assertIn("old", [row["doc_id"] for row in v15])
        self.assertTrue(all(row["erpnext_version"] == "15" for row in v15))
        with self.assertRaises(ValueError):
            RetrievalSettings(erpnext_version="")

    def test_bm25_over_fetches_before_scope_filtering(self) -> None:
        # The two strongest BM25 rows belong to another site; with a small
        # bm25_top_k they would crowd the allowed row out if the search were
        # capped before filtering.
        rows = [
            make_row(doc_id="other-1", source_type="company_doc",
                     site="other", url_or_path="OTHER1.md",
                     text="alpha alpha alpha", _similarity=0.1, hash="o1"),
            make_row(doc_id="other-2", source_type="company_doc",
                     site="other", url_or_path="OTHER2.md",
                     text="alpha alpha", _similarity=0.1, hash="o2"),
            make_row(doc_id="allowed", source_type="company_doc",
                     site="frontend", url_or_path="ALLOWED.md",
                     text="alpha beta", _similarity=0.1, hash="a1"),
        ]
        self.active = make_active(rows)
        retrieval.get_active_index.return_value = self.active
        results = self.run_retrieve(
            "alpha", scope=FRONTEND_SCOPE, k=10,
            settings=RetrievalSettings(vector_top_k=0, bm25_top_k=1,
                                       rerank_enabled=False,
                                       trace_enabled=False))
        self.assertEqual([row["doc_id"] for row in results], ["allowed"])

    def test_public_only_tier_scope_restricts_to_public_source_types(self) -> None:
        public_scope = {"site": "frontend", "tiers": ["public"], "roles": [],
                        "derived_by": "frappe-gateway"}
        results = self.run_retrieve(
            "company project runbook deployment", scope=public_scope, k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        for row in results:
            self.assertIn(row["source_type"], retrieval.PUBLIC_SOURCE_TYPES)
        self.assertNotIn("PROJECT.md", [row["url_or_path"] for row in results])

    def test_restricted_tier_is_refused_with_or_without_roles(self) -> None:
        # Roles are not represented in Phase 3 row metadata: refusing is
        # required for ANY restricted-tier scope. Silently ignoring the tier
        # (roles empty) would serve every company row of the site.
        for scope in (
            {"site": "frontend", "tiers": ["restricted"],
             "roles": ["Accounts Manager"], "derived_by": "frappe-gateway"},
            {"site": "frontend", "tiers": ["restricted"],
             "roles": [], "derived_by": "frappe-gateway"},
            {"site": "frontend", "tiers": ["public", "restricted"],
             "roles": [], "derived_by": "frappe-gateway"},
        ):
            with self.subTest(scope=scope):
                with self.assertRaises(retrieval.ScopeNotSupported):
                    self.run_retrieve("invoice", scope=scope)

    def test_unmeasurable_cosine_is_null_not_zero(self) -> None:
        # An embedder returning an unusable (zero) document vector: cosine
        # cannot be measured, so the chunk and the trace carry None and the
        # confidence band refuses - never a fabricated 0.0.
        self.embedder.DOCUMENT_VECTOR = [0.0] * 8
        record: dict = {}
        results = self.run_retrieve(
            "whitelist", k=10, trace=record,
            settings=RetrievalSettings(vector_top_k=0, rerank_enabled=False,
                                       trace_enabled=False))
        self.assertEqual([row["doc_id"] for row in results], ["pub-b"])
        self.assertIsNone(results[0]["vector_score"])
        self.assertIsNone(record["candidates"][0]["vector_score"])
        self.assertIsNone(record["final_detail"][0]["vector_score"])
        self.assertIsNone(record["cosine_score"])
        self.assertIsNone(record["signal_score"])
        self.assertEqual(record["confidence"], "no_match")

    def test_public_source_types_derive_from_the_metadata_contract(self) -> None:
        self.assertEqual(
            set(retrieval.PUBLIC_SOURCE_TYPES),
            set(metadata.PUBLIC_SITE_SOURCE_TYPES))
        self.assertEqual(
            set(retrieval.COMPANY_SOURCE_TYPES),
            set(metadata.SOURCE_TYPES) - set(metadata.PUBLIC_SITE_SOURCE_TYPES))

    def test_lexical_only_candidates_get_a_measured_cosine(self) -> None:
        # "whitelist" appears only in pub-b, so with vector_top_k=0 the
        # candidate is lexical-only. Its cosine must be measured by the
        # embedder, never fabricated as 0.0.
        record: dict = {}
        results = self.run_retrieve(
            "whitelist", k=10, trace=record,
            settings=RetrievalSettings(vector_top_k=0, rerank_enabled=False,
                                       trace_enabled=False))
        self.assertEqual([row["doc_id"] for row in results], ["pub-b"])
        expected = 0.5 / math.sqrt(2.0)
        self.assertAlmostEqual(results[0]["vector_score"], expected, places=6)
        self.assertEqual(len(self.embedder.document_batches), 1)  # one batch
        candidate = record["candidates"][0]
        self.assertAlmostEqual(candidate["vector_score"], expected, places=6)
        self.assertNotEqual(candidate["vector_score"], 0.0)


# --- intent routing and personal pool (Phase 4) -------------------------------

class IntentRoutingTest(_RetrievalBase):
    def test_intent_is_classified_and_traced_when_audience_is_omitted(self) -> None:
        record: dict = {}
        self.run_retrieve("hooks whitelist", trace=record)
        self.assertEqual(record["intent"], "developer")
        self.assertEqual(record["intent_terms"], ["hook", "whitelist"])
        self.assertEqual(record["audience"], ["developer", "both"])

    def test_employee_question_excludes_developer_only_rows(self) -> None:
        results = self.run_retrieve(
            "employee onboarding workflow procedure", k=10,
            settings=RetrievalSettings(rerank_enabled=False,
                                       trace_enabled=False))
        doc_ids = {row["doc_id"] for row in results}
        self.assertIn("emp", doc_ids)
        self.assertNotIn("dev", doc_ids)

    def test_explicit_audience_wins_over_classification(self) -> None:
        record: dict = {}
        self.run_retrieve("hooks whitelist", audience=("employee", "both"),
                          trace=record)
        self.assertIsNone(record["intent"])
        self.assertEqual(record["intent_terms"], [])
        self.assertEqual(record["audience"], ["employee", "both"])


class PersonalPoolTest(_RetrievalBase):
    def personal_row(self) -> dict:
        return make_row(doc_id="pers-new", visibility="personal",
                        session_id="ses-9", url_or_path="personal-new.md",
                        text="personal payroll notes", _similarity=0.99)

    def test_personal_pool_requires_the_callers_session_id(self) -> None:
        with mock.patch.object(
                retrieval.personal_store, "search_personal",
                return_value=[self.personal_row()]) as search:
            without = self.run_retrieve(
                "personal payroll notes", k=10,
                settings=RetrievalSettings(rerank_enabled=False,
                                           trace_enabled=False))
            search.assert_not_called()
            self.assertFalse(any(row["visibility"] == "personal"
                                 for row in without))
            self.assertNotIn("personal-new.md",
                             [row["url_or_path"] for row in without])

            with_session = self.run_retrieve(
                "personal payroll notes", k=10,
                personal_session_id="ses-9",
                settings=RetrievalSettings(rerank_enabled=False,
                                           trace_enabled=False))
            search.assert_called_once()
            self.assertEqual(search.call_args.args[0], "ses-9")
            self.assertEqual(search.call_args.kwargs["top_k"], 10)
            personal = [row for row in with_session
                        if row["visibility"] == "personal"]
            self.assertEqual([row["doc_id"] for row in personal], ["pers-new"])
            self.assertTrue(
                personal[0]["chunk_id"].startswith("personal:"))

    def test_personal_weight_is_applied_to_its_rrf_list(self) -> None:
        with mock.patch.object(
                retrieval.personal_store, "search_personal",
                return_value=[self.personal_row()]):
            results = self.run_retrieve(
                "personal payroll notes", k=10, personal_session_id="ses-9",
                settings=RetrievalSettings(
                    rerank_enabled=False, trace_enabled=False,
                    personal_weight=2.0, rrf_k=60))
        personal = [row for row in results if row["visibility"] == "personal"]
        self.assertEqual(len(personal), 1)
        self.assertAlmostEqual(personal[0]["rrf_score"], 2.0 / 61.0, places=6)

    def test_invalid_personal_session_ids_are_rejected(self) -> None:
        for value in ("", "   ", "a\nb", 42, ["ses"]):
            with self.subTest(value=value):
                with self.assertRaises((ValueError, TypeError)):
                    self.run_retrieve("invoice", personal_session_id=value)


# --- confidence --------------------------------------------------------------

class ConfidenceTest(_RetrievalBase):
    BANDS = RetrievalSettings(confidence_high_rerank=0.5,
                              confidence_low_rerank=0.1,
                              trace_enabled=False)

    def band(self, chunks, question, settings=None):
        return classify_confidence(chunks, question,
                                   settings=settings or self.BANDS)

    def test_empty_chunks_are_no_match(self) -> None:
        self.assertEqual(self.band([], "anything"), "no_match")

    def test_high_band(self) -> None:
        self.assertEqual(
            self.band([chunk("accounts payable invoice payment terms",
                             rerank=0.9)],
                      "accounts payable invoice"), "high")

    def test_low_band(self) -> None:
        self.assertEqual(
            self.band([chunk("accounts payable invoice payment terms",
                             rerank=0.2, cosine=0.3)],
                      "accounts payable invoice"), "low")

    def test_no_match_band(self) -> None:
        self.assertEqual(
            self.band([chunk("accounts payable", rerank=0.0, cosine=0.0)],
                      "accounts payable invoice"), "no_match")

    def test_fabricated_feature_is_vetoed(self) -> None:
        # "jupiter" appears nowhere in the corpus; moderate rerank evidence
        # cannot override the unseen-term veto (adapted legacy logic).
        chunks = [chunk("configure frappe auto sync", rerank=0.3,
                        cosine=0.9)]
        self.assertEqual(
            self.band(chunks,
                      "how do I configure frappe auto sync with jupiter"),
            "no_match")

    def test_coverage_veto(self) -> None:
        # "payroll" exists in the corpus (personal row) so it is not unseen,
        # but it is absent from the retrieved chunk: coverage veto.
        chunks = [chunk("accounts payable", rerank=0.4, cosine=0.8)]
        self.assertEqual(self.band(chunks, "payroll"), "no_match")

    def test_signal_decision_is_honoured(self) -> None:
        chunks = [chunk("accounts payable invoice", rerank=0.9, cosine=0.1)]
        self.assertEqual(self.band(chunks, "accounts payable invoice"), "high")
        self.assertEqual(
            self.band(chunks, "accounts payable invoice",
                      RetrievalSettings(confidence_signal="cosine")),
            "no_match")

    def test_default_signal_is_rerank(self) -> None:
        self.assertEqual(RetrievalSettings().confidence_signal, "rerank")
        self.assertFalse(RetrievalSettings().confidence_calibrated)


# --- tracing -----------------------------------------------------------------

class TraceTest(_RetrievalBase):
    def test_trace_record_shape_and_bounds(self) -> None:
        long_text = "payment terms " * 100
        self.rows = corpus() + [
            make_row(doc_id="long", url_or_path="LONG.md", text=long_text,
                     _similarity=0.55, hash="h-long")]
        self.active = make_active(self.rows)
        retrieval.get_active_index.return_value = self.active  # patched mock

        with tempfile.TemporaryDirectory() as tmp:
            record: dict = {}
            results = self.run_retrieve(
                "accounts payable invoice payment terms",
                trace=record,
                settings=RetrievalSettings(trace_enabled=True,
                                           trace_dir=tmp))
            files = list(Path(tmp).glob("*.jsonl"))
            self.assertEqual(len(files), 1)
            lines = files[0].read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            written = json.loads(lines[0])

        self.assertEqual(len(results), 4)
        for key in ("ts", "question", "generation", "settings", "candidates",
                    "rerank_scores", "final", "final_detail", "confidence",
                    "signal", "signal_score", "cosine_score", "coverage",
                    "latency_ms"):
            self.assertIn(key, record)
        self.assertEqual(written["question"], record["question"])
        self.assertEqual(written["confidence"], record["confidence"])
        # `final` joins to `candidates` through chunk_id, and final_detail
        # repeats the join even when a final chunk falls past the cap.
        candidate_ids = {c["chunk_id"] for c in record["candidates"]}
        self.assertTrue(record["final"])
        self.assertTrue(set(record["final"]) <= candidate_ids)
        self.assertEqual([d["chunk_id"] for d in record["final_detail"]],
                         record["final"])
        for detail in record["final_detail"]:
            for key in ("doc_id", "section", "vector_score", "bm25_score",
                        "rrf_score", "rerank_score"):
                self.assertIn(key, detail)
        self.assertLessEqual(len(record["candidates"]),
                             retrieval.config.TRACE_MAX_CANDIDATES)
        for candidate in record["candidates"]:
            self.assertLessEqual(
                len(candidate["text_preview"]),
                retrieval.config.TRACE_TEXT_PREVIEW_CHARS)
        serialized = json.dumps(record)
        self.assertNotIn(long_text, serialized)
        self.assertNotIn(long_text[:300], serialized)

    def test_unwritable_trace_directory_never_breaks_the_query(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "not-a-directory"
            blocker.write_text("x", encoding="utf-8")
            record: dict = {}
            stderr = io.StringIO()
            with mock.patch("sys.stderr", stderr):
                results = self.run_retrieve(
                    "invoice", trace=record,
                    settings=RetrievalSettings(
                        trace_enabled=True,
                        trace_dir=str(blocker / "traces")))
        self.assertTrue(results)
        self.assertEqual(record["question"], "invoice")
        self.assertIn("trace", stderr.getvalue().lower())

    def test_tracing_disabled_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            record: dict = {}
            self.run_retrieve(
                "invoice", trace=record,
                settings=RetrievalSettings(trace_enabled=False,
                                           trace_dir=tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])
        self.assertEqual(record["question"], "invoice")

    def test_trace_without_file_still_exposes_record(self) -> None:
        record: dict = {}
        self.run_retrieve(
            "invoice", trace=record,
            settings=RetrievalSettings(trace_enabled=False))
        self.assertEqual(record["signal"], "rerank")
        self.assertIn(record["confidence"], ("high", "low", "no_match"))


# --- lazy chromadb imports ---------------------------------------------------

class LazyChromaImportTest(unittest.TestCase):
    def test_modules_import_with_chromadb_blocked(self) -> None:
        code = (
            "import sys; sys.modules['chromadb'] = None; "
            "import rag.keyword_index; import rag.retriever; "
            "print('ok')"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=str(REPO_ROOT),
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
