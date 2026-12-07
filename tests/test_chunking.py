"""Unit tests for ingestion.chunking (CPU only, no model download)."""

from __future__ import annotations

import unittest

from ingestion.chunking import chunk_code, chunk_markdown, count_tokens

LONG_PROSE = " ".join(
    f"Sentence {i} describes how warehouse stock moves between locations."
    for i in range(60)
)

TABLE = "| Name | Qty | Price |\n" + "".join(
    f"| item-{i} | {i} | {i * 3} |\n" for i in range(40)
)

FENCE = "`````python\n" + "".join(
    f"value_{i} = {i}\n" for i in range(60)
) + "```\nstill inside the five-backtick fence\n`````\n"


def _body(chunk: dict) -> str:
    """Chunk text without the breadcrumb prefix."""
    if chunk["section"] == "(top)":
        return chunk["text"]
    prefix = chunk["section"] + "\n\n"
    assert chunk["text"].startswith(prefix)
    return chunk["text"][len(prefix):]


def _shared_suffix_prefix(left: str, right: str) -> int:
    """Number of words at the end of ``left`` repeated at the start of ``right``."""
    left_words = left.split()
    right_words = right.split()
    shared = 0
    for size in range(1, min(len(left_words), len(right_words)) + 1):
        if left_words[-size:] == right_words[:size]:
            shared = size
    return shared


class MarkdownChunkingTests(unittest.TestCase):
    def test_long_table_stays_whole_in_one_chunk(self) -> None:
        doc = (
            "# Warehouse\n\n"
            "Intro paragraph that is comfortably longer than fifty characters.\n\n"
            "## Stock table\n\n"
            f"{TABLE}\n"
        )
        stats: dict = {}
        chunks = chunk_markdown(
            doc, {"doc_id": "d1"}, chunk_size_tokens=80, overlap_tokens=15,
            stats=stats,
        )
        occurrences = [c for c in chunks if TABLE.strip() in c["text"]]
        self.assertEqual(len(occurrences), 1, "table must appear whole exactly once")
        self.assertGreaterEqual(stats["oversize_atomic"], 1)
        # No chunk carries a fragment of the table without the whole table.
        for chunk in chunks:
            if "item-0" in chunk["text"]:
                self.assertIn(TABLE.strip(), chunk["text"])

    def test_long_fenced_block_stays_whole_in_one_chunk(self) -> None:
        doc = (
            "# Code\n\n"
            "Intro paragraph that is comfortably longer than fifty characters.\n\n"
            f"{FENCE}\n"
            "Trailing paragraph also longer than fifty characters for the stub rule.\n"
        )
        stats: dict = {}
        chunks = chunk_markdown(
            doc, {"doc_id": "d2"}, chunk_size_tokens=80, overlap_tokens=15,
            stats=stats,
        )
        occurrences = [c for c in chunks if FENCE.strip() in c["text"]]
        self.assertEqual(
            len(occurrences), 1,
            "five-backtick fence (with a ``` line inside) must stay whole",
        )
        self.assertGreaterEqual(stats["oversize_atomic"], 1)

    def test_breadcrumb_in_section_and_prefixing_text(self) -> None:
        doc = (
            "# Stock\n\n"
            "Stock intro text that is comfortably longer than fifty characters.\n\n"
            "## Setup\n\n"
            "Setup details that are comfortably longer than fifty characters.\n\n"
            "### Steps\n\n"
            "Step one: open the settings page and configure the warehouse defaults.\n"
        )
        chunks = chunk_markdown(
            doc, {"doc_id": "d3"}, chunk_size_tokens=500, overlap_tokens=50
        )
        steps = [c for c in chunks if c["section"] == "Stock > Setup > Steps"]
        self.assertEqual(len(steps), 1)
        self.assertTrue(steps[0]["text"].startswith("Stock > Setup > Steps\n\n"))
        # Every chunk keeps the base metadata.
        self.assertTrue(all(c["doc_id"] == "d3" for c in chunks))

    def test_top_level_section_is_top(self) -> None:
        chunks = chunk_markdown(
            LONG_PROSE, {"doc_id": "d4"}, chunk_size_tokens=500, overlap_tokens=50
        )
        self.assertTrue(chunks)
        self.assertTrue(all(c["section"] == "(top)" for c in chunks))

    def test_oversized_prose_section_split_with_overlap(self) -> None:
        chunks = chunk_markdown(
            LONG_PROSE, {"doc_id": "d5"}, chunk_size_tokens=60, overlap_tokens=12
        )
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(count_tokens(chunk["text"]), 60)
        shared = [
            _shared_suffix_prefix(_body(a), _body(b))
            for a, b in zip(chunks, chunks[1:])
        ]
        self.assertTrue(all(count > 0 for count in shared), shared)

    def test_overlap_never_duplicates_atomic_block(self) -> None:
        table = "| k | v |\n| --- | --- |\n" + "".join(
            f"| key-{i} | value-{i} |\n" for i in range(6)
        )
        doc = (
            # Prose long enough that the table lands mid-document.
            f"{LONG_PROSE}\n\n{table}\n\n{LONG_PROSE}\n"
        )
        chunks = chunk_markdown(
            doc, {"doc_id": "d6"}, chunk_size_tokens=100, overlap_tokens=30
        )
        total = sum(c["text"].count(table.strip()) for c in chunks)
        self.assertEqual(total, 1, "atomic table must never be duplicated by overlap")
        for chunk in chunks:
            self.assertLessEqual(chunk["text"].count(table.strip()), 1)

    def test_junk_stubs_dropped_and_counted(self) -> None:
        doc = (
            "# A\n\nshort\n\n"
            "# B\n\n"
            "Section B carries a real paragraph that is well over fifty characters.\n"
        )
        stats: dict = {}
        chunks = chunk_markdown(doc, {"doc_id": "d7"}, stats=stats)
        self.assertEqual(stats["dropped_stubs"], 1)
        self.assertTrue(chunks)
        self.assertTrue(all(c["section"] == "B" for c in chunks))

    def test_empty_input_raises(self) -> None:
        for text in ("", "   \n\t ", "---\ntitle: only front matter\n---\n"):
            with self.assertRaises(ValueError):
                chunk_markdown(text, {})

    def test_front_matter_and_base64_stripped(self) -> None:
        doc = (
            "---\ntitle: Hidden title\n---\n"
            "# Page\n\n"
            "![shot](data:image/png;base64,"
            + "iVBORw0KGgoAAAANSUhEUg" * 20
            + ")\n\n"
            "A paragraph that is comfortably longer than fifty characters of prose.\n"
        )
        chunks = chunk_markdown(doc, {"doc_id": "d8"})
        joined = "\n".join(c["text"] for c in chunks)
        self.assertNotIn("Hidden title", joined)
        self.assertNotIn("iVBORw0KGgo", joined)
        self.assertIn("[image]", joined)

    def test_balanced_sizes_on_mixed_corpus(self) -> None:
        small_table = "| a | b |\n| --- | --- |\n" + "".join(
            f"| row-{i} | value {i} |\n" for i in range(8)
        )
        small_fence = "```python\n" + "".join(
            f"x_{i} = {i}\n" for i in range(10)
        ) + "```\n"
        docs = [
            "# Guide\n\n" + LONG_PROSE,
            "# Reference\n\n" + LONG_PROSE + "\n\n## Table\n\n" + small_table
            + "\n\n" + LONG_PROSE,
            "# Examples\n\n" + LONG_PROSE + "\n\n" + small_fence + "\n"
            + LONG_PROSE,
        ]
        cap = 120
        chunks = []
        for index, doc in enumerate(docs):
            chunks.extend(
                chunk_markdown(
                    doc, {"doc_id": f"mix-{index}"},
                    chunk_size_tokens=cap, overlap_tokens=20,
                )
            )
        self.assertGreater(len(chunks), 6)
        sizes = sorted(count_tokens(c["text"]) for c in chunks)
        # No chunk over the cap: the corpus has no atomic block larger than it,
        # so this covers non-atomic chunks too.
        self.assertLessEqual(sizes[-1], cap)
        median = sizes[len(sizes) // 2]
        self.assertGreaterEqual(median, cap // 4, sizes)
        self.assertLessEqual(median, cap, sizes)


class CodeChunkingTests(unittest.TestCase):
    BIG_CLASS = (
        "class BigClass:\n"
        "    \"\"\"Docstring for the class.\"\"\"\n"
        "\n"
        "    def alpha(self):\n"
        "        a = 1\n"
        "        b = a + 1\n"
        "        return b\n"
        "\n"
        "    def beta(self):\n"
        "        c = 2\n"
        "        d = c * 2\n"
        "        return d\n"
        "\n"
        "    def gamma(self):\n"
        "        e = 3\n"
        "        return e - 1\n"
    )

    def test_big_class_splits_per_method(self) -> None:
        chunks = chunk_code(self.BIG_CLASS, "pkg/mod.py", max_tokens=80)
        symbols = [c["symbol"] for c in chunks]
        for method in ("alpha", "beta", "gamma"):
            self.assertIn(f"BigClass.{method}", symbols)
        for chunk in chunks:
            self.assertLessEqual(count_tokens(chunk["text"]), 80)
        # Each method body stays in one piece.
        for method in ("alpha", "beta", "gamma"):
            owner = [c for c in chunks if c["symbol"] == f"BigClass.{method}"]
            self.assertEqual(len(owner), 1)
            self.assertIn(f"def {method}", owner[0]["text"])

    def test_long_function_resplit_under_cap(self) -> None:
        source = "def long_function():\n" + "".join(
            f"    value_{i} = {i} * 2\n" for i in range(40)
        ) + "    return value_0\n"
        chunks = chunk_code(source, "mod.py", max_tokens=50)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(count_tokens(chunk["text"]), 50)
            self.assertEqual(chunk["symbol"], "long_function")
        # No line is lost or duplicated by the re-split.
        emitted = [
            line for chunk in chunks for line in chunk["text"].splitlines()
            if line.strip()
        ]
        expected = [line for line in source.splitlines() if line.strip()]
        self.assertEqual(emitted, expected)

    def test_non_python_file_still_chunks(self) -> None:
        source = "".join(f"const value{i} = {i};\n" for i in range(120))
        chunks = chunk_code(source, "web/app.js", max_tokens=60)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(count_tokens(chunk["text"]), 60)
            self.assertEqual(chunk["lang"], "javascript")
            self.assertEqual(chunk["symbol"], "(module)")
            self.assertEqual(chunk["file"], "web/app.js")
            self.assertEqual(chunk["section"], "(module)")
        emitted = [
            line for chunk in chunks for line in chunk["text"].splitlines()
            if line.strip()
        ]
        self.assertEqual(emitted, source.splitlines())

    def test_unparsable_python_falls_back(self) -> None:
        chunks = chunk_code("def broken(:\n    pass\n", "mod.py", max_tokens=50)
        self.assertTrue(chunks)
        self.assertTrue(all(c["symbol"] == "(module)" for c in chunks))
        self.assertTrue(all(c["lang"] == "python" for c in chunks))

    def test_chunk_metadata_captured(self) -> None:
        source = (
            "import os\n\n"
            "def helper(value):\n"
            "    \"\"\"Return the value doubled.\"\"\"\n"
            "    return value * 2\n"
        )
        chunks = chunk_code(source, "pkg/helpers.py", max_tokens=200)
        self.assertEqual(len(chunks), 1)
        chunk = chunks[0]
        self.assertEqual(
            set(chunk), {"text", "symbol", "file", "lang", "section"}
        )
        self.assertEqual(chunk["symbol"], "helper")
        self.assertEqual(chunk["section"], "helper")
        self.assertEqual(chunk["file"], "pkg/helpers.py")
        self.assertEqual(chunk["lang"], "python")
        # Module preamble is merged into the first real chunk.
        self.assertIn("import os", chunk["text"])
        self.assertIn("def helper", chunk["text"])

    def test_small_function_never_dropped(self) -> None:
        chunks = chunk_code("def tiny():\n    return 1\n", "mod.py")
        self.assertEqual([c["symbol"] for c in chunks], ["tiny"])

    def test_empty_code_raises(self) -> None:
        for text in ("", "  \n"):
            with self.assertRaises(ValueError):
                chunk_code(text, "mod.py")


if __name__ == "__main__":
    unittest.main()
