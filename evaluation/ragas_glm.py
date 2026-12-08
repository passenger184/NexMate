"""GLM-5.3-Flash RAGAS judge and Qwen3 embedding factories (Phase 5).

The judge is the owner-approved LiteLLM proxy model (RAG_REBUILD_SPEC.md §2):
**GLM-5.3-Flash** judges, **DeepSeek V4.1 Flash** generates, and the two must
never be the same model (self-judging would make every gate meaningless).
There is no local model and no Ollama anywhere in this path.

The proxy key is ``LITELLM_MASTER_KEY`` from the environment at call time: it
is never a config value, never logged and never placed in a prompt.

Embeddings for the judge-side metrics are the same Qwen3 GPU embedder the
pipeline uses (``rag.embedder.get_embedder``), wrapped in the small langchain
``Embeddings`` adapter below: documents embed with the plain document prompt,
queries with the Qwen3 query instruction.

Usage:
    from evaluation.ragas_glm import judge_embeddings, judge_llm
    llm = judge_llm()          # egress-checked GLM-5.3-Flash wrapper
    embeddings = judge_embeddings()
"""

from __future__ import annotations

import os

from langchain_core.embeddings import Embeddings

import config
from rag import egress, model_allowlist


def proxy_api_key() -> str:
    """The LiteLLM proxy key from the environment (never logged)."""
    key = os.environ.get("LITELLM_MASTER_KEY")
    if not key:
        raise RuntimeError(
            "LITELLM_MASTER_KEY is not configured; the RAGAS judge requires "
            "the LiteLLM proxy key in the environment")
    return key


class Qwen3LangchainEmbeddings(Embeddings):
    """langchain ``Embeddings`` over the process-wide Qwen3 GPU embedder.

    ``embedder`` is injectable so tests can pass a fake and never touch the
    GPU; production leaves it None and the lazy singleton is used.
    """

    def __init__(self, embedder=None) -> None:
        self._embedder = embedder

    @property
    def embedder(self):
        if self._embedder is None:
            from rag.embedder import get_embedder
            self._embedder = get_embedder()
        return self._embedder

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.embedder.encode_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self.embedder.encode_query(text)


def judge_llm():
    """The RAGAS judge: GLM-5.3-Flash via the approved LiteLLM proxy.

    The transmission is checked against the deny-by-default egress table
    (``eval``/``litellm_proxy``/``evaluate``) and the model pair against the
    allowlist BEFORE any client is constructed.
    """
    egress.check("eval", config.EGRESS_REBUILD_CLOUD_PROVIDER, "evaluate")
    model_allowlist.assert_model_allowlist()

    from langchain_openai import ChatOpenAI
    from ragas.llms import LangchainLLMWrapper

    llm = ChatOpenAI(
        model=config.RAGAS_JUDGE_MODEL,
        base_url=config.GENERATION_BASE_URL + "/v1",
        api_key=proxy_api_key(),
        temperature=0,
        timeout=300,
    )
    return LangchainLLMWrapper(llm)


def judge_embeddings():
    """The RAGAS embeddings: Qwen3 GPU embedder behind the langchain shim."""
    from ragas.embeddings import LangchainEmbeddingsWrapper

    return LangchainEmbeddingsWrapper(Qwen3LangchainEmbeddings())
