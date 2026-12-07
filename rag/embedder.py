"""Qwen3 GPU embedder for the LanceDB RAG rebuild (rag-rebuild-v2).

One embedder serves the process; the ``SentenceTransformer`` model loads
lazily on first use so importing this module (tests, ``--help``) never touches
the GPU or the model cache. Documents embed with the model's plain document
prompt, queries with its configured ``query`` instruction, and every vector is
L2-normalized so cosine similarity and dot product agree.

CUDA is required: this rebuild runs on the GPU and never falls back to CPU.
The output dimension is ``config.EMBED_DIM`` (1024 native, or 512 truncated via
``truncate_dim``); the choice is recorded in the generation fingerprint so a
mismatched index fails loud instead of serving silently corrupted ranking.
"""

from __future__ import annotations

import threading
from typing import Iterable

import config
from rag import lancedb_store

# The Qwen3 model's configured 'query' prompt (verified 2026-12-07 against the
# model's config_sentence_transformers.json: prompts.query is this string).
QUERY_INSTRUCTION = config.QUERY_INSTRUCTION

_SUPPORTED_DIMS = (1024, 512)

_SINGLETON_LOCK = threading.Lock()
_EMBEDDER: "Qwen3Embedder | None" = None


def get_embedder() -> "Qwen3Embedder":
    """Process-wide embedder singleton (lazy; safe across threads)."""
    global _EMBEDDER
    with _SINGLETON_LOCK:
        if _EMBEDDER is None:
            _EMBEDDER = Qwen3Embedder()
        return _EMBEDDER


class Qwen3Embedder:
    """Lazy CUDA fp16 wrapper around ``Qwen/Qwen3-Embedding-0.6B``."""

    def __init__(self) -> None:
        self._model = None
        self._model_lock = threading.Lock()

    # -- model lifecycle ---------------------------------------------------
    def _load_model(self):
        """Build the SentenceTransformer exactly once (CUDA only)."""
        if config.EMBED_DIM not in _SUPPORTED_DIMS:
            raise ValueError(
                f"EMBED_DIM must be one of {_SUPPORTED_DIMS}, "
                f"got {config.EMBED_DIM!r}")
        import torch

        if not torch.cuda.is_available():
            raise RuntimeError(
                "Qwen3Embedder requires CUDA, but torch.cuda.is_available() "
                "is False; this rebuild never falls back to CPU")
        from sentence_transformers import SentenceTransformer

        kwargs = {
            "device": config.EMBED_DEVICE,
            "model_kwargs": {"torch_dtype": torch.float16},
        }
        if config.EMBED_DIM == 512:
            kwargs["truncate_dim"] = 512
        return SentenceTransformer(config.QWEN_EMBEDDING_MODEL, **kwargs)

    @property
    def model(self):
        with self._model_lock:
            if self._model is None:
                self._model = self._load_model()
            return self._model

    # -- encoding ----------------------------------------------------------
    def _encode(self, texts: Iterable[str], *, prompt: str | None = None,
                prompt_name: str | None = None) -> list[list[float]]:
        if isinstance(texts, str):
            raise TypeError("texts must be an iterable of strings, not a string")
        cleaned = [str(text) for text in texts]
        if not cleaned:
            return []
        vectors = self.model.encode(
            cleaned,
            prompt=prompt,
            prompt_name=prompt_name,
            batch_size=config.EMBED_BATCH_SIZE,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [[float(value) for value in vector] for vector in vectors]

    def encode_documents(self, texts: Iterable[str]) -> list[list[float]]:
        """Embed documents with the plain (empty) document prompt."""
        return self._encode(texts, prompt="")

    def encode_query(self, text: str) -> list[float]:
        """Embed one search query with the Qwen3 query instruction."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("encode_query requires a non-empty query string")
        return self._encode([text], prompt_name="query")[0]

    # -- identity ----------------------------------------------------------
    def fingerprint(self) -> dict:
        """Embedding fingerprint recorded in every generation manifest."""
        return lancedb_store.embedding_fingerprint(
            model_name=config.QWEN_EMBEDDING_MODEL,
            dimensions=config.EMBED_DIM,
            revision="unknown",
            query_instruction=QUERY_INSTRUCTION,
            normalize=True,
        )
