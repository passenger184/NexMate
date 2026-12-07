"""Unit tests for ingestion.build_generation.

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_build_generation -v

Every filesystem path is a temporary directory and the embedder is faked
(deterministic 4-dim vectors), so no GPU or model download is needed. The
integration smoke at the bottom uses the real embedder and is skipped when
CUDA or the cached Qwen3 model is unavailable.
"""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from ingestion import build_generation as bg
from rag import lancedb_store, metadata


def _page(body: str, *, url: str | None = None, title: str = "Page",
          updated: str = "2026-01-02") -> str:
    lines = ["---", f'title: "{title}"', f'updated: "{updated}"']
    if url:
        lines.append(f'url: "{url}"')
    lines.append("---")
    lines.append("")
    return "\n".join(lines) + "\n" + body


_BODY = (
    "# Section\n\n"
    "A paragraph long enough to survive the fifty character junk-stub rule "
    "and produce at least one real chunk.\n\n"
    "## Details\n\n"
    "More prose that explains the workflow step by step for the reader.\n"
)


class _FakeEmbedder:
    """Deterministic embedder: no GPU, no model."""

    DIMS = 4

    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def encode_documents(self, texts):
        texts = list(texts)
        self.batches.append(texts)
        return [[0.1, 0.2, 0.3, 0.4] for _ in texts]

    def fingerprint(self):
        return lancedb_store.embedding_fingerprint(
            model_name="fake/embedder",
            dimensions=self.DIMS,
            revision="unknown",
            query_instruction=config.QUERY_INSTRUCTION,
            normalize=True,
        )


class _DirTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.raw = root / "raw_docs"
        self.repo = root / "repo"
        self.raw.mkdir()
        self.repo.mkdir()
        self.lancedb_dir = root / "lancedb_db"
        self.lancedb_generations = root / "generations" / "lancedb"
        for attribute, value in (
            ("RAW_DOCS_DIR", self.raw),
            ("ROOT_DIR", self.repo),
            ("LANCEDB_DIR", self.lancedb_dir),
            ("LANCEDB_GENERATIONS_DIR", self.lancedb_generations),
        ):
            patcher = mock.patch.object(config, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_raw(self, rel: str, text: str) -> Path:
        path = self.raw / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_repo(self, rel: str, text: str) -> Path:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class _FakeEmbedderTestBase(_DirTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.embedder = _FakeEmbedder()
        patcher = mock.patch.object(bg, "get_embedder",
                                    lambda: self.embedder)
        patcher.start()
        self.addCleanup(patcher.stop)


class MarkdownSourceLoadingTest(_FakeEmbedderTestBase):
    def test_versioned_subtrees_excluded_for_every_space(self) -> None:
        for space in ("erpnext", "framework", "hr"):
            self.write_raw(f"{space}/current.md", _page(
                _BODY, url=f"https://docs.frappe.io/{space}/current"))
            self.write_raw(f"{space}/v13/old.md", _page(
                _BODY, url=f"https://docs.frappe.io/{space}/v13/old"))
            self.write_raw(f"{space}/v15/old.md", _page(
                _BODY, url=f"https://docs.frappe.io/{space}/v15/old"))

        sources = bg.load_markdown_sources(self.raw, site="")

        self.assertEqual(len(sources), 3)
        for source in sources:
            self.assertNotIn("/v13/", source.doc_id)
            self.assertNotIn("/v15/", source.doc_id)

    def test_duplicate_canonical_urls_collapse(self) -> None:
        canonical = "https://docs.frappe.io/erpnext/stock"
        self.write_raw("erpnext/stock.md",
                       _page(_BODY, url=canonical, title="Stock"))
        self.write_raw("erpnext/stock-alias.md",
                       _page(_BODY, url=canonical + "/", title="Alias"))
        self.write_raw("erpnext/stock-second-alias.md",
                       _page(_BODY, url=canonical, title="Alias 2"))

        sources = bg.load_markdown_sources(self.raw, site="")

        self.assertEqual([s.doc_id for s in sources], [canonical])

    def test_public_metadata_contract(self) -> None:
        self.write_raw("erpnext/stock.md", _page(
            _BODY, url="https://docs.frappe.io/erpnext/stock", title="Stock"))

        source = bg.load_markdown_sources(self.raw, site="")[0]

        self.assertEqual(source.metadata["doc_id"],
                         "https://docs.frappe.io/erpnext/stock")
        self.assertEqual(source.metadata["document_id"], source.doc_id)
        self.assertEqual(source.metadata["ref_doc_id"], source.doc_id)
        self.assertEqual(source.metadata["site"], "")
        self.assertEqual(source.metadata["visibility"], "company")
        self.assertEqual(source.metadata["audience"], "both")
        self.assertEqual(source.metadata["erpnext_version"], "16")
        self.assertEqual(source.metadata["title"], "Stock")
        self.assertEqual(source.metadata["updated"], "2026-01-02")
        self.assertEqual(source.metadata["url_or_path"], source.doc_id)
        self.assertEqual(source.metadata["hash"],
                         metadata.hash_text(source.text))

    def test_canonical_url_derived_from_path_without_front_matter(self) -> None:
        self.write_raw("framework/hooks.md", _BODY)

        source = bg.load_markdown_sources(self.raw, site="")[0]

        self.assertEqual(source.doc_id,
                         "https://docs.frappe.io/framework/hooks")

    def test_source_type_mapping(self) -> None:
        self.write_raw("erpnext/stock.md", _page(
            _BODY, url="https://docs.frappe.io/erpnext/stock"))
        self.write_raw("framework/hooks.md", _page(
            _BODY, url="https://docs.frappe.io/framework/hooks"))
        self.write_raw("hr/appraisal.md", _page(
            _BODY, url="https://docs.frappe.io/hr/appraisal"))

        by_url = {s.doc_id: s.metadata["source_type"]
                  for s in bg.load_markdown_sources(self.raw, site="")}

        self.assertEqual(by_url["https://docs.frappe.io/erpnext/stock"],
                         "erpnext_docs")
        self.assertEqual(by_url["https://docs.frappe.io/framework/hooks"],
                         "framework_docs")
        # Frappe HR is an ERPNext-product manual.
        self.assertEqual(by_url["https://docs.frappe.io/hr/appraisal"],
                         "erpnext_docs")

    def test_missing_raw_dir_fails_loud(self) -> None:
        with self.assertRaises(RuntimeError):
            bg.load_markdown_sources(self.raw / "nope", site="")


class RepoDocsLoadingTest(_FakeEmbedderTestBase):
    def test_repo_docs_get_site_and_company_visibility(self) -> None:
        self.write_repo("PROJECT.md", "# Project\n")
        self.write_repo("docs/guide.md", "# Guide\n")
        self.write_repo("progress/log.md", "# Log\n")
        self.write_repo("other/ignored.md", "# Ignored\n")

        sources = bg.load_repo_docs(self.repo, site="frontend")

        self.assertEqual([s.doc_id for s in sources],
                         ["PROJECT.md", "docs/guide.md", "progress/log.md"])
        for source in sources:
            self.assertEqual(source.metadata["site"], "frontend")
            self.assertEqual(source.metadata["visibility"], "company")
            self.assertEqual(source.metadata["source_type"], "company_doc")
            self.assertEqual(source.metadata["audience"], "both")
            self.assertEqual(source.metadata["erpnext_version"], "16")
            self.assertEqual(source.metadata["url_or_path"], source.doc_id)
            self.assertEqual(source.metadata["hash"],
                             metadata.hash_text(source.text))

    def test_site_is_required(self) -> None:
        with self.assertRaises(ValueError):
            bg.load_repo_docs(self.repo, site="")
        with self.assertRaises(ValueError):
            bg.load_repo_docs(self.repo, site="   ")


class BuildRowsTest(_FakeEmbedderTestBase):
    def _sources(self):
        self.write_raw("erpnext/stock.md", _page(
            _BODY, url="https://docs.frappe.io/erpnext/stock", title="Stock"))
        self.write_repo("PROJECT.md", "# Project\n\n" + _BODY)
        return (bg.load_markdown_sources(self.raw, site="")
                + bg.load_repo_docs(self.repo, site="frontend"))

    def test_every_row_validates_and_traces_to_its_source(self) -> None:
        sources = self._sources()

        rows = bg.build_rows(sources, embedder=self.embedder)

        self.assertTrue(rows)
        by_doc = {source.doc_id: source for source in sources}
        for row in rows:
            metadata.validate_row(row)  # raises on any missing field
            self.assertEqual(row["ref_doc_id"], row["doc_id"])
            self.assertEqual(row["document_id"], row["doc_id"])
            self.assertIn(row["doc_id"], by_doc)
            self.assertTrue(row["section"])
            self.assertEqual(len(row["vector"]), _FakeEmbedder.DIMS)
            # The hash is the SOURCE document's sha256, not the chunk's.
            self.assertEqual(row["hash"],
                             metadata.hash_text(by_doc[row["doc_id"]].text))

    def test_company_rows_keep_the_site(self) -> None:
        rows = bg.build_rows(self._sources(), embedder=self.embedder)
        company = [r for r in rows if r["source_type"] == "company_doc"]
        public = [r for r in rows if r["source_type"] == "erpnext_docs"]
        self.assertTrue(company and public)
        self.assertTrue(all(r["site"] == "frontend" for r in company))
        self.assertTrue(all(r["site"] == "" for r in public))

    def test_document_without_content_is_reported_and_skipped(self) -> None:
        self.write_raw("erpnext/empty.md",
                       "---\ntitle: Empty\n---\n\n")
        self.write_raw("erpnext/stock.md", _page(
            _BODY, url="https://docs.frappe.io/erpnext/stock", title="Stock"))
        sources = bg.load_markdown_sources(self.raw, site="")
        skipped: list = []
        rows = bg.build_rows(sources, embedder=self.embedder, skipped=skipped)
        self.assertTrue(rows)
        self.assertEqual(len(skipped), 1)
        self.assertIn("erpnext/empty", skipped[0][0])
        self.assertIn("no content", skipped[0][1].lower())

    def test_corpus_of_only_empty_documents_fails_loud(self) -> None:
        self.write_raw("erpnext/empty.md",
                       "---\ntitle: Empty\n---\n\n")
        sources = bg.load_markdown_sources(self.raw, site="")
        with self.assertRaises(RuntimeError) as ctx:
            bg.build_rows(sources, embedder=self.embedder)
        self.assertIn("no chunks", str(ctx.exception).lower())

    def test_no_sources_fails_loud(self) -> None:
        with self.assertRaises(RuntimeError):
            bg.build_rows([], embedder=self.embedder)


class BuildGenerationTest(_FakeEmbedderTestBase):
    def _corpus(self) -> None:
        self.write_raw("erpnext/stock.md", _page(
            _BODY, url="https://docs.frappe.io/erpnext/stock", title="Stock"))
        self.write_raw("framework/hooks.md", _page(
            _BODY, url="https://docs.frappe.io/framework/hooks", title="Hooks"))
        self.write_repo("PROJECT.md", "# Project\n\n" + _BODY)

    def test_writes_a_generation_without_publishing(self) -> None:
        self._corpus()

        manifest = bg.build_generation(site="frontend", gen_id="gen-1")

        self.assertEqual(manifest["id"], "gen-1")
        self.assertEqual(manifest["table"], "chunks__gen-1")
        self.assertIsNone(manifest["parent"])
        self.assertIsNone(lancedb_store.active_generation())
        self.assertEqual(set(manifest["counts"]),
                         {"erpnext_docs", "framework_docs", "company_doc"})
        table = lancedb_store.open_generation_table("gen-1")
        self.assertEqual(table.count_rows(), manifest["rows"])
        self.assertEqual(sum(manifest["counts"].values()), manifest["rows"])
        indexes = {column for index in table.list_indices()
                   for column in index.columns}
        self.assertEqual(indexes, {"site", "audience",
                                   "erpnext_version", "visibility"})
        stored = table.to_arrow().to_pylist()
        self.assertEqual({row["doc_id"] for row in stored},
                         {"https://docs.frappe.io/erpnext/stock",
                          "https://docs.frappe.io/framework/hooks",
                          "PROJECT.md"})

    def test_publish_moves_the_active_pointer(self) -> None:
        self._corpus()

        bg.build_generation(site="frontend", gen_id="gen-1", publish=True)

        self.assertEqual(lancedb_store.active_generation(), "gen-1")

    def test_next_generation_names_the_active_as_parent(self) -> None:
        self._corpus()
        bg.build_generation(site="frontend", gen_id="gen-1", publish=True)

        manifest = bg.build_generation(site="frontend", gen_id="gen-2")

        self.assertEqual(manifest["parent"], "gen-1")
        self.assertEqual(lancedb_store.active_generation(), "gen-1")

    def test_existing_generation_id_is_never_overwritten(self) -> None:
        self._corpus()
        first = bg.build_generation(site="frontend", gen_id="gen-1")

        with self.assertRaises(RuntimeError):
            bg.build_generation(site="frontend", gen_id="gen-1")

        self.assertEqual(lancedb_store.read_manifest("gen-1"), first)
        self.assertEqual(
            lancedb_store.open_generation_table("gen-1").count_rows(),
            first["rows"])

    def test_limit_caps_source_documents(self) -> None:
        self._corpus()

        manifest = bg.build_generation(site="frontend", limit=1,
                                       gen_id="gen-limit")

        table = lancedb_store.open_generation_table("gen-limit")
        doc_ids = {row["doc_id"] for row in table.to_arrow().to_pylist()}
        self.assertEqual(doc_ids, {"https://docs.frappe.io/erpnext/stock"})
        self.assertEqual(list(manifest["counts"]), ["erpnext_docs"])

    def test_empty_corpus_fails_loud(self) -> None:
        with self.assertRaises(RuntimeError):
            bg.build_generation(site="frontend")

    def test_site_is_required(self) -> None:
        self._corpus()
        with self.assertRaises(ValueError):
            bg.build_generation(site="")

    def test_cli_builds_without_publishing(self) -> None:
        self._corpus()

        self.assertEqual(
            bg.main(["--site", "frontend", "--gen-id", "gen-cli"]), 0)

        self.assertIsNone(lancedb_store.active_generation())
        self.assertTrue(lancedb_store.manifest_path("gen-cli").exists())


class ChunkStatsTest(_FakeEmbedderTestBase):
    def test_build_rows_reports_oversize_atomics_and_token_distribution(
            self) -> None:
        fence = "\n".join(f"print('line {index}')" for index in range(200))
        self.write_raw("erpnext/big.md", _page(
            f"# Big\n\n```python\n{fence}\n```\n",
            url="https://docs.frappe.io/erpnext/big"))
        sources = bg.load_markdown_sources(self.raw, site="")

        stats: dict = {}
        rows = bg.build_rows(sources, embedder=self.embedder, stats=stats)

        self.assertTrue(rows)
        self.assertEqual(stats["chunks"], len(rows))
        self.assertGreaterEqual(stats["oversize_atomic"], 1)
        tokens = stats["tokens"]
        self.assertEqual(
            tokens["max"], max(bg.count_tokens(row["text"]) for row in rows))
        self.assertLessEqual(tokens["min"], tokens["median"])
        self.assertLessEqual(tokens["median"], tokens["p95"])
        self.assertLessEqual(tokens["p95"], tokens["max"])

    def test_build_generation_prints_and_persists_the_distribution(self) -> None:
        self.write_raw("erpnext/stock.md", _page(
            _BODY, url="https://docs.frappe.io/erpnext/stock", title="Stock"))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            manifest = bg.build_generation(site="frontend", gen_id="gen-stats")

        printed = out.getvalue()
        self.assertIn("Chunk stats:", printed)
        self.assertIn("oversize_atomic=", printed)
        self.assertIn("dropped_stubs=", printed)
        stats = manifest["chunk_stats"]
        self.assertEqual(stats["chunks"], manifest["rows"])
        self.assertEqual(set(stats["tokens"]),
                         {"min", "median", "p95", "max"})
        self.assertEqual(
            lancedb_store.read_manifest("gen-stats")["chunk_stats"], stats)


def _cuda_and_model_available() -> bool:
    try:
        import torch
    except Exception:  # pragma: no cover - torch is a hard dependency
        return False
    if not torch.cuda.is_available():
        return False
    hub = (Path.home() / ".cache" / "huggingface" / "hub"
           / "models--Qwen--Qwen3-Embedding-0.6B")
    return hub.exists()


@unittest.skipUnless(_cuda_and_model_available(),
                     "CUDA or the cached Qwen3 embedding model is unavailable")
class IntegrationSmokeTest(_DirTestBase):
    """Real embedder, tiny corpus: verifies the 1024-dim generation path."""

    def test_limit_3_real_embedder_publish_false(self) -> None:
        for index in range(3):
            self.write_raw(f"erpnext/page-{index}.md", _page(
                _BODY,
                url=f"https://docs.frappe.io/erpnext/page-{index}",
                title=f"Page {index}"))

        self.assertEqual(bg.main(["--site", "smoke", "--limit", "3",
                                  "--gen-id", "gen-smoke"]), 0)

        self.assertIsNone(lancedb_store.active_generation())
        manifest = lancedb_store.read_manifest("gen-smoke")
        self.assertEqual(manifest["embedding_fingerprint"]["dimensions"], 1024)
        table = lancedb_store.open_generation_table("gen-smoke")
        self.assertEqual(table.schema.field("vector").type.list_size, 1024)
        self.assertGreater(table.count_rows(), 0)


if __name__ == "__main__":
    unittest.main()
