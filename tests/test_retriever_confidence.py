"""Confidence must read the same BM25 generation as the retrieved chunks."""

import unittest
from unittest import mock

from rag import retriever


class ConfidenceGenerationTest(unittest.TestCase):
    def test_uses_chunk_generation(self) -> None:
        index = mock.Mock()
        index.unseen_query_terms.return_value = []
        index.term_coverage.return_value = 0.5
        chunks = [{"score": 0.9, "text": "synthetic", "generation": "gen-7"}]
        with mock.patch.object(retriever, "get_keyword_index",
                               return_value=index) as get_index:
            self.assertEqual(
                retriever.classify_confidence(chunks, "synthetic"), "high")
        get_index.assert_called_once_with("gen-7")

    def test_explicit_generation_wins(self) -> None:
        index = mock.Mock()
        index.unseen_query_terms.return_value = []
        index.term_coverage.return_value = 0.5
        chunks = [{"score": 0.9, "text": "synthetic", "generation": "gen-1"}]
        with mock.patch.object(retriever, "get_keyword_index",
                               return_value=index) as get_index:
            retriever.classify_confidence(chunks, "synthetic",
                                          generation="gen-2")
        get_index.assert_called_once_with("gen-2")

    def test_empty_chunks_does_not_touch_index(self) -> None:
        with mock.patch.object(retriever, "get_keyword_index") as get_index:
            self.assertEqual(retriever.classify_confidence([], "x"), "no_match")
        get_index.assert_not_called()


if __name__ == "__main__":
    unittest.main()
