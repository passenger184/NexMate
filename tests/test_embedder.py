"""Unit tests for rag.embedder: fingerprint, prompts, CUDA requirement.

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_embedder -v

No GPU and no model download: SentenceTransformer is mocked and fake vectors
are returned. `torch` itself is a lightweight import (the venv already has it).
"""

import unittest
from unittest import mock

import torch

import config
from rag import embedder


class _FakeModel:
    """Records every encode() call and returns deterministic vectors."""

    def __init__(self, dims: int = 4) -> None:
        self.calls: list[tuple[list[str], dict]] = []
        self.dims = dims

    def encode(self, inputs, **kwargs):
        self.calls.append((list(inputs), dict(kwargs)))
        return [[float(i + 1)] + [0.5] * (self.dims - 1)
                for i, _ in enumerate(inputs)]


def _embedder_with_fake() -> tuple[embedder.Qwen3Embedder, _FakeModel]:
    instance = embedder.Qwen3Embedder()
    fake = _FakeModel()
    instance._model = fake
    return instance, fake


class QueryInstructionTest(unittest.TestCase):
    def test_instruction_matches_the_model_query_prompt(self) -> None:
        self.assertEqual(
            embedder.QUERY_INSTRUCTION,
            "Instruct: Given a web search query, retrieve relevant passages "
            "that answer the query\nQuery:")
        self.assertEqual(embedder.QUERY_INSTRUCTION,
                         config.QUERY_INSTRUCTION)


class FingerprintTest(unittest.TestCase):
    def test_fingerprint_fields(self) -> None:
        fingerprint = embedder.Qwen3Embedder().fingerprint()
        self.assertEqual(fingerprint["model"], config.QWEN_EMBEDDING_MODEL)
        self.assertEqual(fingerprint["dimensions"], config.EMBED_DIM)
        self.assertEqual(fingerprint["revision"], "unknown")
        self.assertEqual(fingerprint["metric"], "cosine")
        self.assertEqual(fingerprint["query_instruction"],
                         embedder.QUERY_INSTRUCTION)
        self.assertTrue(fingerprint["normalize"])

    def test_fingerprint_is_a_copy(self) -> None:
        instance = embedder.Qwen3Embedder()
        first = instance.fingerprint()
        first["dimensions"] = 1
        self.assertEqual(instance.fingerprint()["dimensions"],
                         config.EMBED_DIM)


class PromptTest(unittest.TestCase):
    def test_documents_use_the_plain_document_prompt(self) -> None:
        instance, fake = _embedder_with_fake()
        vectors = instance.encode_documents(["alpha", "beta"])
        self.assertEqual(len(vectors), 2)
        inputs, kwargs = fake.calls[0]
        self.assertEqual(inputs, ["alpha", "beta"])
        self.assertEqual(kwargs["prompt"], "")
        self.assertIsNone(kwargs["prompt_name"])
        self.assertTrue(kwargs["normalize_embeddings"])
        self.assertEqual(kwargs["batch_size"], config.EMBED_BATCH_SIZE)
        self.assertFalse(kwargs["show_progress_bar"])

    def test_query_uses_the_query_prompt(self) -> None:
        instance, fake = _embedder_with_fake()
        vector = instance.encode_query("how do I create a DocType?")
        self.assertEqual(len(vector), 4)
        inputs, kwargs = fake.calls[0]
        self.assertEqual(inputs, ["how do I create a DocType?"])
        self.assertEqual(kwargs["prompt_name"], "query")
        self.assertIsNone(kwargs["prompt"])
        self.assertTrue(kwargs["normalize_embeddings"])

    def test_empty_documents_never_touch_the_model(self) -> None:
        instance, fake = _embedder_with_fake()
        self.assertEqual(instance.encode_documents([]), [])
        self.assertEqual(fake.calls, [])

    def test_encode_rejects_a_bare_string(self) -> None:
        instance, _fake = _embedder_with_fake()
        with self.assertRaises(TypeError):
            instance.encode_documents("one document, not a list")

    def test_empty_query_rejected(self) -> None:
        instance, fake = _embedder_with_fake()
        with self.assertRaises(ValueError):
            instance.encode_query("   ")
        self.assertEqual(fake.calls, [])


class CudaRequiredTest(unittest.TestCase):
    def test_cuda_unavailable_raises_and_never_falls_back(self) -> None:
        instance = embedder.Qwen3Embedder()
        with mock.patch("torch.cuda.is_available", return_value=False), \
                mock.patch("sentence_transformers.SentenceTransformer") as st:
            with self.assertRaises(RuntimeError) as ctx:
                instance.encode_documents(["alpha"])
        self.assertIn("CUDA", str(ctx.exception))
        st.assert_not_called()
        self.assertIsNone(instance._model)


class ModelConstructionTest(unittest.TestCase):
    def test_model_name_device_and_fp16(self) -> None:
        with mock.patch("torch.cuda.is_available", return_value=True), \
                mock.patch("sentence_transformers.SentenceTransformer") as st:
            st.return_value.encode.return_value = [[0.1, 0.2]]
            embedder.Qwen3Embedder().encode_documents(["alpha"])
        st.assert_called_once()
        args, kwargs = st.call_args
        self.assertEqual(args[0], config.QWEN_EMBEDDING_MODEL)
        self.assertEqual(kwargs["device"], config.EMBED_DEVICE)
        self.assertEqual(kwargs["model_kwargs"], {"torch_dtype": torch.float16})
        self.assertNotIn("truncate_dim", kwargs)

    def test_truncate_dim_passed_for_512(self) -> None:
        with mock.patch.object(config, "EMBED_DIM", 512), \
                mock.patch("torch.cuda.is_available", return_value=True), \
                mock.patch("sentence_transformers.SentenceTransformer") as st:
            st.return_value.encode.return_value = [[0.1, 0.2]]
            embedder.Qwen3Embedder().encode_documents(["alpha"])
        self.assertEqual(st.call_args.kwargs["truncate_dim"], 512)

    def test_unsupported_dimension_rejected(self) -> None:
        instance = embedder.Qwen3Embedder()
        with mock.patch.object(config, "EMBED_DIM", 768), \
                mock.patch("torch.cuda.is_available", return_value=True):
            with self.assertRaises(ValueError):
                instance.encode_documents(["alpha"])


class SingletonTest(unittest.TestCase):
    def test_get_embedder_returns_one_instance(self) -> None:
        self.assertIs(embedder.get_embedder(), embedder.get_embedder())


if __name__ == "__main__":
    unittest.main()
