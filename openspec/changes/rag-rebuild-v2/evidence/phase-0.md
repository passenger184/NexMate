# Phase 0 evidence — setup and preflight

- Date: 2026-12-07
- Host: NexMate (WSL), user `nexmate`
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`
  (`git branch --show-current`), working tree clean except new untracked rebuild
  files.
- GPU: NVIDIA GeForce RTX 4050 Laptop GPU, 6141 MiB total (`nvidia-smi`),
  torch reports 5.0 GiB usable.

## Commands and results

### 0.1 CUDA venv and exact dependency lock

Command:

```bash
/home/nexmate/.venvs/erpnext-ai-cuda/bin/pip list --format=freeze | grep -iE "^(llama-index-core|...)=="
/home/nexmate/.venvs/erpnext-ai-cuda/bin/python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

Result: Python 3.12.3; `torch==2.11.0+cu128` with `torch.cuda.is_available()`
True; exact pins present: `llama-index-core==0.14.24`,
`llama-index-vector-stores-lancedb==0.7.1`,
`llama-index-embeddings-huggingface==0.7.0`, `lancedb==0.42.1`,
`pandas==3.0.5`, `sentence-transformers==6.0.0`, `litellm==1.98.0`,
`fastapi==0.141.1`, `uvicorn==0.55.0`, `requests==2.34.2`,
`python-dotenv==1.2.4`.

The install finished after being restarted once (the earlier wrapper was
interrupted; no two pip processes ever ran concurrently). Logs:
`/tmp/venv-install.log`, `/tmp/venv-install-requirements.log`.

### 0.2 Data inventory

Command: `cat data/generations/active.json; find data/raw_docs -type f | wc -l; du -sh data/chroma_db`

Result: active generation `gen-1-m4`; 1001 raw-doc files; Chroma rollback
store 645M (read-only from here on).

### 0.3 LanceDB API signature

```
LanceDBVectorStore.__init__(self, uri: Optional[str] = '/tmp/lancedb',
  table_name: Optional[str] = 'vectors', vector_column_name: str = 'vector',
  nprobes: int = 20, refine_factor: Optional[int] = None, text_key: str = 'text',
  doc_id_key: str = 'doc_id', connection: Optional[Any] = None,
  table: Optional[Any] = None, api_key: Optional[str] = None,
  region: Optional[str] = None, mode: str = 'overwrite',
  query_type: str = 'vector', reranker: Optional[Any] = None,
  overfetch_factor: int = 1, **kwargs: Any) -> None
```

### 0.4 Qwen3 embedding on CUDA

`Qwen/Qwen3-Embedding-0.6B` loaded with fp16 on `cuda:0`;
`Qwen3-Embedding-0.6B dim=1024 device=cuda:0` for one probe pass.

### 0.5 Qwen3 reranker on CUDA

`CrossEncoder("Qwen/Qwen3-Reranker-0.6B", device="cuda")` loaded fp16;
`Qwen3-Reranker-0.6B score=4.9922` on one (query, passage) pair.

Full preflight log: `/tmp/preflight.log`; runner:
`evaluation/preflight_smoke.py`; final line `PREFLIGHT PASSED`.

### 0.6 No local/Ollama generation in the rebuilt flow

Policy recorded: the rebuild uses only the allowlisted cloud models
(generation/judge DeepSeek V4.1 Flash, RAGAS judge GLM-5.3-Flash) through the
LiteLLM proxy; no Ollama or local generation model will be used. The legacy
checkout still contains Ollama code paths (`rag/providers.py`,
`rag/generator.py`); removing `OLLAMA_BASE_URL`/local generation from the
rebuilt flow is tracked in Phase 2/3 and will be re-verified by grep at phase
close.

## Exit

Preflight green (`PREFLIGHT PASSED`); environment evidence recorded here.
