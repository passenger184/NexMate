# Phase 3 evidence — retrieval, rerank, tracing

- Date: 2026-12-07
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`, HEAD `f885275`
- Venv: `/home/nexmate/.venvs/erpnext-ai-cuda` (Python 3.12.3, torch 2.11.0+cu128)
- Servers: none in this phase; GPU RTX 4050 Laptop.

## Delivered

- `rag/reranker.py`: `Qwen/Qwen3-Reranker-0.6B` CrossEncoder on CUDA fp16, batched,
  bounded input length, no CPU fallback.
- `rag/retrieval.py`: query embedding -> filtered LanceDB vector pool (30) +
  BM25 pool (30) -> weighted RRF -> Qwen3 rerank -> top-4 -> confidence.
  Scope predicates are applied inside the vector query (`prefilter=True`) and
  to lexical candidates before fusion; `scope=None` degrades to public-only.
  Personal rows are never served.
- `rag/tracing.py`: one bounded JSONL trace per query (candidates, vector/BM25/
  RRF/rerank scores, confidence, signal, latency).
- `rag/keyword_index.py`: `KeywordIndex.from_lancedb_table`, lazy chromadb.
- `rag/retriever.py`: legacy Chroma path kept for rollback with lazy imports.
- `service/main.py` and `orchestrator.py` now call `rag.retrieval`; response
  shape unchanged; `python -c "import service.main"` succeeds in the venv.
- `evaluation/compare_retrieval.py`: dev-split retrieval probe.

## Confidence decision (design D6)

Signal: **reranker score after reranking** (`confidence_signal="rerank"`).
Both the reranker score and the cosine similarity are always computed and
written to the trace, so the decision can be re-examined without re-running.
Thresholds are explicitly **uncalibrated placeholders**
(`confidence_calibrated=False`); Phase 5 calibrates them on the dev split
(should-answer vs should-refuse) and records the calibration here. The
reranker emits raw logits (observed ~0-8), not probabilities, and the cosine
scale is the Qwen3 embedding scale (legacy bge-small numbers were not carried
over). The legacy coverage/unseen-term veto is preserved.

## Verification (exact commands, HEAD ffc81f3)

```
python -m unittest tests.test_reranker tests.test_retrieval
  -> Ran 57 tests ... OK
python -m unittest tests.test_chunking tests.test_lancedb_store tests.test_embedder \
    tests.test_build_generation tests.test_knowledge_service tests.test_extraction
  -> Ran 169 tests ... OK
python -m unittest tests.test_generator tests.test_generation_wiring
  -> Ran 44 tests ... OK
PYTHON_DOTENV_DISABLED=1 python -m unittest discover -s frappe_app/erpnext_ai_copilot/tests
  -> Ran 109 tests ... OK (skipped=11)
PYTHON_DOTENV_DISABLED=1 python -m unittest discover -s tests
  -> Ran 1319 tests ... FAILED (errors=24), 0 failures
npx --yes @fission-ai/openspec@1.13.0 validate rag-rebuild-v2 --strict
  -> Change 'rag-rebuild-v2' is valid
```

The 24 root-suite errors are pre-existing and split by cause: 9 missing
`chromadb` imports from legacy modules, 14 `AttributeError: module 'tools'
has no attribute 'memory'` from `tests/test_edit.py`'s setUp (a pre-existing
test-code defect: it patches `tools.memory` while `tools/__init__.py` does not
import the submodule), and 1 FastAPI 0.141 `_IncludedRouter` route-inventory
mismatch. None is in a file touched by this phase. Log:
`/tmp/root-suite-phase3d.log`.

## Dev-split retrieval probe (real GPU run)

`python -m evaluation.compare_retrieval` over the dev answer items (99),
generation `lgen-20261207T140243Z-f10298a0`, scope site `frontend`; artifact
`data/retrieval_probe_2026-12-07.json`:

| configuration | hit@4 | hit@10 | MRR |
|---|---|---|---|
| vector only (no BM25, no rerank) | 0.848 | 0.929 | 0.751 |
| hybrid + Qwen3 rerank | 0.859 | 0.929 | 0.702 |

Honest reading: hybrid+rerank gains ~1 point of hit@4 and keeps hit@10, but
MRR drops 0.049 - the reranker's top-4 ordering is slightly worse for
first-relevant rank on this proxy. This is a Phase 5 tuning input (reranker
cut-off and fusion weights are explicit sweep variables), not a gate result.
The holdout split was not touched.

## Tracing

At HEAD `ffc81f3` one real query ("How do I create a Sales Invoice in
ERPNext?") produced `data/traces/retrieval-20261207.jsonl` with one bounded
line: 30 candidates, `final` chunk ids that join to `final_detail`
(doc_id/section/vector/BM25/RRF/rerank scores), 200-char previews,
`confidence=high`, `signal=rerank`, 0 fabricated zero vector scores, latency
21.3 s including the reranker's first-load. The earlier artifact predated the
M1/L3 fixes (17 fabricated `vector_score: 0.0` entries, no `final_detail`);
it is kept as `data/traces/retrieval-20261207.pre-fix.jsonl` for comparison.

## Metadata indexes (task 3.4)

Created in Phase 2 on every generation: BTREE indexes on `site`, `audience`,
`erpnext_version`, `visibility` (`rag/lancedb_store.create_metadata_indexes`),
verified on the active table by the Phase 2 judge.

## Generation wiring (DeepSeek V4.1 Flash via LiteLLM proxy)

- Rebuilt defaults: `GENERATION_PROVIDER=litellm_proxy`,
  `GENERATION_MODEL=deepseek-v4.1-flash`,
  `GENERATION_BASE_URL=http://127.0.0.1:49015`, `GENERATION_MAX_TOKENS=2048`
  (the model is a reasoning model, so the budget covers reasoning + answer),
  `RAGAS_JUDGE_MODEL=glm-5.3-flash`.
- The egress boundary keeps deny-by-default and adds an explicit,
  provider-scoped grant for `litellm_proxy` only, enabled by
  `EGRESS_REBUILD_CLOUD_APPROVED` (this owner-approved rebuild). Every other
  cloud provider stays denied, and `LITELLM_MASTER_KEY` is in the guarded
  secret list. The grant covers prompt/history/company_content for
  answer/retry/condense/nlu and eval for evaluate ONLY: live ERP results
  (`live_result`) and write-intent extraction remain refused pending explicit
  owner approval of that cloud disclosure (SECURITY.md), and the refusal is
  surfaced, not silent.
- Only `message.content` is ever the answer; `reasoning_content` is ignored
  and an empty content raises.
- Real proxy smoke (`evaluation/generation_smoke.py`):
  `model=deepseek-v4.1-flash answer_chars=175 latency_s=3.30`.
- Tests: `tests.test_generator` + `tests.test_generation_wiring` 30 OK;
  with reranker/retrieval 76 OK. Root suite at this HEAD: 1287 tests,
  0 failures, 24 pre-existing environment errors
  (`/tmp/root-suite-phase3b.log`).

## Independent review

Pending `rag-judge` review of Phase 3.
