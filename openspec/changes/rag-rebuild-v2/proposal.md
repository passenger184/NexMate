## Why

The current RAG stack (Chroma + `BAAI/bge-small-en-v1.5` + a local generation
model) was built for the public-docs phase: one collection for every corpus,
no version filter, no per-chunk knowledge registry, no reranker, no tracing and
no measured holdout gates. It cannot ship the ERPNext v16 product knowledge the
company needs, cannot prove company/personal isolation, and its evaluation
(self-judged by the generation model, 15 questions, no refusal or leak probes)
is not a trustworthy measuring stick.

`RAG_REBUILD_SPEC.md` (binding, branch `feat/rag-rebuild-v2`) requires a
from-zero rebuild on LanceDB with Qwen3 GPU embeddings and a Qwen3 reranker,
cloud generation and an independent RAGAS judge, evaluated on a frozen golden
set with dev/holdout separation and hard safety/quality gates.

## What Changes

- **Storage:** replace Chroma as the serving store with versioned LanceDB
  generations at `data/lancedb_db`; every rebuild writes a new generation table,
  and the active pointer moves only after verification. The existing Chroma
  store stays read-only as rollback until the owner approves deletion.
- **Embeddings / reranking:** `Qwen/Qwen3-Embedding-0.6B` on CUDA fp16
  (instruction prompt on queries, plain documents) and
  `Qwen/Qwen3-Reranker-0.6B` cross-encoder reranking on CUDA fp16.
- **Generation / judging:** RAG generation via DeepSeek V4.1 Flash
  (`opencode-go/deepseek-v4.1-flash`) through the LiteLLM proxy; RAGAS judging
  via GLM-5.3-Flash (`opencode-go/glm-5.3-flash`). Ollama and every local
  generation path are removed from the rebuilt flow.
- **Corpus:** ship only official ERPNext v16 / Frappe v16 docs with a strict
  `erpnext_version: "16"` filter; add built-in NexMate product docs and a
  post-install onboarding prompt to index company code/docs.
- **Chunking:** heading- and code-fence-aware Markdown chunking with a full
  `H1 > H2 > H3` breadcrumb in `section`, atomic tables/fences, and
  symbol-per-chunk code splitting (classes split per method).
- **Metadata contract:** every row carries `doc_id`, `document_id`,
  `ref_doc_id`, `section`, `site`, `source_type`, `title`, `updated`,
  `url_or_path`, `visibility`, `audience`, `erpnext_version`, `hash`.
- **Knowledge Source registry:** a `NexMate Knowledge Document` DocType plus a
  dashboard (KPIs, live chunking progress, view chunks, re-index, deactivate,
  delete) with sha256/canonical-URL dedupe and delete-by-`doc_id` updates.
- **Scopes and isolation:** separate company knowledge and personal
  conversation knowledge; personal chunks live in an ephemeral per-session
  table with TTL deletion and strict `session_id` filtering; company retrieval
  enforces site/company permissions before candidate selection.
- **Retrieval:** hybrid BM25 + LanceDB vector pools, weighted RRF, Qwen3
  reranking, an explicitly calibrated confidence decision (reranker vs cosine),
  per-query tracing and LanceDB metadata indexes on
  `site`, `audience`, `erpnext_version`, `visibility`.
- **Evaluation:** freeze `evaluation/golden_set.json` (100–200 items, exact
  schema, 70/30 dev/holdout) before tuning; extend RAGAS with the GLM judge and
  binary safety checks; log every one-variable sweep; iterate until every
  holdout gate in `RAG_REBUILD_SPEC.md` passes.

## Non-goals

- No merge to `main`; the owner reviews and merges after the gates.
- No deletion or mutation of the Chroma rollback store.
- No production deployment, no live Administrator credential change.
- No model outside the allowlist (no qwen/gpt/claude/gemini/kimi/grok/Mistral,
  no Ollama, no local generation model).

## Impact

`rag/` (retriever, generator, providers, generations, keyword index),
`ingestion/` (chunking, doc loading, project ingestion), `config.py`,
`service/main.py` callers, `evaluation/`, `frappe_app/erpnext_ai_copilot/`
(registry DocType + dashboard), `tests/`, plus OpenSpec specs and evidence
files. Chroma-backed code paths remain present as rollback reference until the
owner approves their removal; the rebuilt flow writes only LanceDB
generations.
