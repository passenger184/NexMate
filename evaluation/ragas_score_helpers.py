"""RAGAS scoring half of the baseline harness.

Kept separate from ragas_eval.py so the two phases can run under different
interpreters: this module only needs ragas/langchain/datasets. The judge is
GLM-5.3-Flash through the owner-approved LiteLLM proxy and the embeddings are
the Qwen3 GPU embedder (``evaluation/ragas_glm.py``); the generation model is
never the judge and no local model or Ollama is involved.
"""

import asyncio
import sys


def _apply_py314_asyncio_shim() -> None:
    """On 3.14+, replace asyncio.wait_for with a plain await.

    ragas 0.2.x wraps each metric call in asyncio.wait_for(); 3.14's wait_for
    always enters asyncio.timeouts.timeout, raising "Timeout should be used
    inside a task" under nest_asyncio's loop. Per-call timeout enforcement is
    instead handled by ChatOpenAI's own request timeout.
    """
    if sys.version_info >= (3, 14):
        original = asyncio.wait_for

        async def _wait_for_direct(fut, timeout=None):  # noqa: ANN001, ANN201
            fut = asyncio.ensure_future(fut)
            try:
                return await fut
            except asyncio.CancelledError:
                if not fut.cancelled():
                    fut.cancel()
                raise

        asyncio.wait_for = _wait_for_direct  # noqa: A105
        _ = original  # kept for reference/debugging


_apply_py314_asyncio_shim()


def run_ragas(rows: list[dict]) -> dict:
    """Score rows {question, answer, contexts, ground_truth} with RAGAS."""
    from datasets import Dataset
    from ragas import evaluate
    from ragas.metrics import (answer_correctness, answer_relevancy,
                               context_precision, context_recall,
                               faithfulness)
    from ragas.run_config import RunConfig

    from evaluation.ragas_glm import judge_embeddings, judge_llm

    dataset = Dataset.from_list(rows)
    result = evaluate(
        dataset,
        metrics=[faithfulness, answer_relevancy, context_precision,
                 context_recall, answer_correctness],
        llm=judge_llm(),
        embeddings=judge_embeddings(),
        raise_exceptions=False,
        # The proxy judge is the bottleneck; a bounded pool keeps the
        # per-metric async calls from starving.
        run_config=RunConfig(max_workers=4, timeout=None),
    )
    return result.to_pandas().to_dict(orient="list")
