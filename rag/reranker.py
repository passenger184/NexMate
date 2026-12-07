"""Qwen3 GPU cross-encoder reranker for the RAG rebuild (rag-rebuild-v2).

The bi-encoder retrieval stage is cheap but coarse: it ranks a fused
candidate pool from vector and BM25 evidence. The reranker rescores the
fused top-N as (query, passage) pairs with ``Qwen/Qwen3-Reranker-0.6B`` so
the final context is ordered by a model that sees query and passage
together (RAG_REBUILD_SPEC.md §4).

The model loads lazily on first use (importing this module never touches the
GPU or the model cache), is fp16 on CUDA, and every pair is truncated to
``config.RERANK_MAX_LENGTH`` tokens. CUDA is required: this rebuild runs on
the GPU and never falls back to CPU.
"""

from __future__ import annotations

import threading
from typing import Iterable

import config
from rag.device import assert_cuda_device

_SINGLETON_LOCK = threading.Lock()
_RERANKER: "Qwen3Reranker | None" = None


def get_reranker() -> "Qwen3Reranker":
    """Process-wide reranker singleton (lazy; safe across threads)."""
    global _RERANKER
    with _SINGLETON_LOCK:
        if _RERANKER is None:
            _RERANKER = Qwen3Reranker()
        return _RERANKER


class Qwen3Reranker:
    """Lazy CUDA fp16 wrapper around ``Qwen/Qwen3-Reranker-0.6B``."""

    def __init__(self) -> None:
        self._model = None
        self._model_lock = threading.Lock()

    # -- model lifecycle ---------------------------------------------------
    def _load_model(self):
        """Build the CrossEncoder exactly once (CUDA only)."""
        # The CONFIGURED device must be CUDA, not merely "CUDA exists".
        assert_cuda_device(config.RERANK_DEVICE, "Qwen3Reranker")
        import torch

        if not torch.cuda.is_available():
            raise RuntimeError(
                "Qwen3Reranker requires CUDA, but torch.cuda.is_available() "
                "is False; this rebuild never falls back to CPU")
        from sentence_transformers import CrossEncoder

        return CrossEncoder(
            config.QWEN_RERANKER_MODEL,
            device=config.RERANK_DEVICE,
            max_length=config.RERANK_MAX_LENGTH,
            model_kwargs={"torch_dtype": torch.float16},
        )

    @property
    def model(self):
        with self._model_lock:
            if self._model is None:
                self._model = self._load_model()
            return self._model

    # -- scoring -----------------------------------------------------------
    def rerank(self, query: str, passages: Iterable[str]) -> list[float]:
        """Relevance score per passage, in the input order.

        One ``predict`` call with ``config.RERANK_BATCH_SIZE`` pairs per
        batch: the 6 GB GPU is shared with the embedder, so the batch stays
        small and the sequence length is capped by ``RERANK_MAX_LENGTH`` at
        model construction.
        """
        if not isinstance(query, str) or not query.strip():
            raise ValueError("rerank requires a non-empty query string")
        if isinstance(passages, str):
            raise TypeError(
                "passages must be an iterable of strings, not a string")
        cleaned = [str(passage) for passage in passages]
        if not cleaned:
            return []
        pairs = [(query, passage) for passage in cleaned]
        scores = self.model.predict(
            pairs,
            batch_size=config.RERANK_BATCH_SIZE,
            show_progress_bar=False,
        )
        return [float(score) for score in scores]
