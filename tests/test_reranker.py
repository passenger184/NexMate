"""Unit tests for the Qwen3 reranker wrapper (rag-rebuild-v2 Phase 3).

The CrossEncoder is mocked: these tests pin the wrapper's contract - pair
order, CUDA/fp16 construction, batch size, bounded pair length, and the
no-CPU-fallback rule - not the model's scores.

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_reranker -v
"""

import unittest
from unittest import mock

import torch

import config
from rag import reranker


class _FakeCrossEncoder:
    instances: list["_FakeCrossEncoder"] = []

    def __init__(self, *args, **kwargs):
        self.init_args = args
        self.init_kwargs = kwargs
        self.predict_calls: list[tuple] = []
        self.scores: list[float] = []
        _FakeCrossEncoder.instances.append(self)

    def predict(self, pairs, **kwargs):
        self.predict_calls.append((list(pairs), kwargs))
        if self.scores:
            return self.scores[:len(pairs)]
        return [float(len(pairs) - i) for i in range(len(pairs))]


class RerankerTest(unittest.TestCase):
    def setUp(self) -> None:
        reranker._RERANKER = None
        _FakeCrossEncoder.instances = []
        self.cuda = mock.patch("torch.cuda.is_available", return_value=True)
        self.cuda.start()
        self.addCleanup(self.cuda.stop)
        self.cross = mock.patch(
            "sentence_transformers.CrossEncoder", _FakeCrossEncoder)
        self.cross.start()
        self.addCleanup(self.cross.stop)
        self.addCleanup(setattr, reranker, "_RERANKER", None)

    def _instance(self) -> _FakeCrossEncoder:
        return _FakeCrossEncoder.instances[-1]

    def test_constructor_is_cuda_fp16_with_bounded_length(self) -> None:
        reranker.Qwen3Reranker().rerank("q", ["a"])
        model = self._instance()
        self.assertEqual(model.init_args, (config.QWEN_RERANKER_MODEL,))
        self.assertEqual(model.init_kwargs["device"], "cuda")
        self.assertEqual(model.init_kwargs["max_length"],
                         config.RERANK_MAX_LENGTH)
        self.assertIs(model.init_kwargs["model_kwargs"]["torch_dtype"],
                      torch.float16)

    def test_pairs_preserve_query_then_passage_order(self) -> None:
        engine = reranker.Qwen3Reranker()
        engine.rerank("how do hooks work", ["first passage", "second passage"])
        pairs, _ = self._instance().predict_calls[0]
        self.assertEqual(pairs, [
            ("how do hooks work", "first passage"),
            ("how do hooks work", "second passage"),
        ])

    def test_batched_scoring_uses_configured_batch_size(self) -> None:
        engine = reranker.Qwen3Reranker()
        passages = [f"passage {i}" for i in range(9)]
        scores = engine.rerank("q", passages)
        self.assertEqual(len(scores), 9)
        self.assertTrue(all(isinstance(score, float) for score in scores))
        calls = self._instance().predict_calls
        self.assertEqual(len(calls), 1)
        pairs, kwargs = calls[0]
        self.assertEqual(len(pairs), 9)
        self.assertEqual(kwargs["batch_size"], config.RERANK_BATCH_SIZE)
        self.assertFalse(kwargs["show_progress_bar"])

    def test_scores_are_floats_in_input_order(self) -> None:
        model_scores = [0.25, 0.75, 0.5]
        engine = reranker.Qwen3Reranker()
        with mock.patch.object(_FakeCrossEncoder, "predict",
                               side_effect=lambda pairs, **kw: model_scores):
            scores = engine.rerank("q", ["a", "b", "c"])
        self.assertEqual(scores, [0.25, 0.75, 0.5])

    def test_empty_passages_returns_empty_without_loading_model(self) -> None:
        self.assertEqual(reranker.Qwen3Reranker().rerank("q", []), [])
        self.assertEqual(_FakeCrossEncoder.instances, [])

    def test_no_cpu_fallback_without_cuda(self) -> None:
        with mock.patch("torch.cuda.is_available", return_value=False):
            with self.assertRaises(RuntimeError) as ctx:
                reranker.Qwen3Reranker().rerank("q", ["a"])
        self.assertIn("CUDA", str(ctx.exception))
        self.assertEqual(_FakeCrossEncoder.instances, [])

    def test_non_cuda_configured_device_raises(self) -> None:
        # CUDA being available is not enough: the CONFIGURED device must be
        # CUDA too, or the wrapper would silently run on CPU.
        with mock.patch.object(config, "RERANK_DEVICE", "cpu"):
            with self.assertRaises(RuntimeError) as ctx:
                reranker.Qwen3Reranker().rerank("q", ["a"])
        self.assertIn("CUDA", str(ctx.exception))
        self.assertEqual(_FakeCrossEncoder.instances, [])

    def test_rejects_bad_inputs(self) -> None:
        engine = reranker.Qwen3Reranker()
        with self.assertRaises(ValueError):
            engine.rerank("", ["a"])
        with self.assertRaises(TypeError):
            engine.rerank("q", "a single string")
        self.assertEqual(_FakeCrossEncoder.instances, [])

    def test_get_reranker_is_a_singleton(self) -> None:
        self.assertIs(reranker.get_reranker(), reranker.get_reranker())


if __name__ == "__main__":
    unittest.main()
