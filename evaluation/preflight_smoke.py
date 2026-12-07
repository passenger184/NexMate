"""Mandatory pre-flight smoke for the RAG rebuild (RAG_REBUILD_SPEC.md §1).

Run with the CUDA venv BEFORE rewriting any caller:

    /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m evaluation.preflight_smoke

Checks, in order:
  1. torch imports and reports CUDA available; GPU name printed.
  2. LanceDBVectorStore.__init__ signature is printable/importable.
  3. Qwen/Qwen3-Embedding-0.6B produces one embedding pass on CUDA (fp16).
  4. Qwen/Qwen3-Reranker-0.6B loads as a CrossEncoder on CUDA and scores.

Any failure raises with the exact error and a non-zero exit; the rebuild must
not proceed on a red preflight.
"""

import inspect
import sys
import traceback


def check_torch() -> None:
    import torch
    print(f"torch {torch.__version__} cuda={torch.cuda.is_available()}")
    if not torch.cuda.is_available():
        raise RuntimeError("torch.cuda.is_available() is False")
    print(f"gpu {torch.cuda.get_device_name(0)}")
    free, total = torch.cuda.mem_get_info()
    print(f"vram free {free / 1024**3:.1f} GiB / total {total / 1024**3:.1f} GiB")


def check_lancedb_signature() -> None:
    from llama_index.vector_stores.lancedb import LanceDBVectorStore
    print("LanceDBVectorStore.__init__"
          f"{inspect.signature(LanceDBVectorStore.__init__)}")


def check_qwen_embedding() -> None:
    import torch
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("Qwen/Qwen3-Embedding-0.6B",
                                device="cuda", model_kwargs={"torch_dtype": torch.float16})
    vec = model.encode(["preflight embedding probe"], normalize_embeddings=True)[0]
    print(f"Qwen3-Embedding-0.6B dim={len(vec)} device={model.device}")
    del model
    torch.cuda.empty_cache()


def check_qwen_reranker() -> None:
    import torch
    from sentence_transformers import CrossEncoder
    model = CrossEncoder("Qwen/Qwen3-Reranker-0.6B", device="cuda",
                         model_kwargs={"torch_dtype": torch.float16})
    scores = model.predict([("what is a doctype", "A DocType is the core "
                             "building block of a Frappe application.")])
    print(f"Qwen3-Reranker-0.6B score={scores[0]:.4f}")
    del model
    torch.cuda.empty_cache()


def main() -> int:
    checks = [check_torch, check_lancedb_signature,
              check_qwen_embedding, check_qwen_reranker]
    for check in checks:
        try:
            check()
        except Exception:
            print(f"PREFLIGHT FAILED at {check.__name__}", file=sys.stderr)
            traceback.print_exc()
            return 1
    print("PREFLIGHT PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
