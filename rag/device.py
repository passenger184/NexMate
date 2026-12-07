"""CUDA-only device policy for the rebuilt model wrappers.

The rebuild runs Qwen3 embeddings and reranking on the GPU
(RAG_REBUILD_SPEC.md §1/§4) and never falls back to CPU. Checking
``torch.cuda.is_available()`` alone is not enough: a host can have a GPU while
the configured device is still ``"cpu"`` (for example a stale environment
override), which would silently run the model on CPU. Both wrappers assert
the CONFIGURED device here before touching the model cache.
"""

from __future__ import annotations


def assert_cuda_device(device: object, owner: str) -> None:
    """Fail loud unless ``device`` names a CUDA device (``cuda``/``cuda:N``)."""
    name = str(device or "")
    if not name.startswith("cuda"):
        raise RuntimeError(
            f"{owner} requires a CUDA device, but {name or device!r} is "
            "configured; this rebuild never falls back to CPU")
