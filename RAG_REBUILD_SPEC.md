# NexMate RAG Rebuild — Binding Specification

This file is the authority for the rebuild. Read it fully before acting. It is
maintained on branch `feat/rag-rebuild-v2`; never merge to `main` without the
owner's explicit review and approval.

## 0. Mission and non-negotiables

Rebuild NexMate's RAG pipeline **from zero** on LanceDB, Qwen3 GPU embeddings and
a Qwen3 reranker, with cloud generation and RAGAS gates. Execute end to end,
iterate automatically until every holdout gate passes, and report at gates.
Do not stop early. Do not merge to `main`.

- Work only in **NexMate (WSL)** at `/home/nexmate/ERPNext-AI`.
- The old default-Ubuntu checkout `/home/passenger/ERPNext-AI` is reference only.
  Never edit it, never run its services, never use its venv. Translate every
  `/home/passenger/...` path in this document to `/home/nexmate/...`.
- Keep the existing Chroma store read-only as rollback. Delete it only after all
  gates pass and the owner explicitly approves.
- Never use a local generation LLM or Ollama. RAG generation and every judge are
  cloud OpenCode Go models.
- Never use any model outside the allowlist in section 2.
- Do not claim a test, gate, metric or deploy you did not actually verify.

## 1. Git, environment and dependency constraints

- Repository: `https://github.com/passenger184/NexMate.git`, clone at
  `/home/nexmate/ERPNext-AI`.
- Branch: `feat/rag-rebuild-v2`. Commit and push only this branch. Never force-push.
  The owner reviews and merges after all gates.
- GPU: RTX 4050 Laptop 6 GB, CUDA via WSL (`/dev/dxg`, `nvidia-smi`).
- Virtual environment: `/home/nexmate/.venvs/erpnext-ai-cuda`.
  The setup install uses Python 3.12 plus `torch==2.11.0+cu128`. Verify:
  `~/.venvs/erpnext-ai-cuda/bin/python -c "import torch; print(torch.__version__, torch.cuda.is_available())"`
  If the venv is missing or incomplete, finish the exact install before
  rewriting callers: install CUDA torch first, then `pip install -r requirements.txt`.
- Exact dependency lock (do not upgrade, downgrade, remove, or replace; pandas
  stays even though it is imported without being declared by LanceDB):

```text
llama-index-core==0.14.24
llama-index-vector-stores-lancedb==0.7.1
llama-index-embeddings-huggingface==0.7.0
lancedb==0.42.1
pandas==3.0.5
sentence-transformers==6.0.0
litellm==1.98.0
fastapi==0.141.1
uvicorn>=0.30,<1.0
requests>=2.32,<3.0
python-dotenv>=1.0,<2.0
```

- `requirements.txt.chroma-backup` is read-only reference, not an install target.
- Existing data already copied into the NexMate project:
  - `/home/nexmate/ERPNext-AI/data/raw_docs` (public docs cache)
  - `/home/nexmate/ERPNext-AI/data/chroma_db` (read-only rollback)
  - `/home/nexmate/ERPNext-AI/data/generations` (`active.json` = `gen-1-m4`)
- New LanceDB storage: `/home/nexmate/ERPNext-AI/data/lancedb_db` (never `/tmp`).
  Always write a new generation table; never overwrite the active generation.
- VRAM: embedder and reranker share 6 GB. Use fp16, small batches, and check
  `nvidia-smi`; do not OOM the live session.

### Mandatory pre-flight smoke (first step)

1. `~/.venvs/erpnext-ai-cuda/bin/python -c "import inspect; from llama_index.vector_stores.lancedb import LanceDBVectorStore; print(inspect.signature(LanceDBVectorStore.__init__))"`
2. Import `CrossEncoder("Qwen/Qwen3-Reranker-0.6B", device="cuda")` and run one
   embedding pass on CUDA with `Qwen/Qwen3-Embedding-0.6B`.
3. If either fails, STOP and report the exact error; do not rewrite code blindly.

## 2. Model assignments (strict allowlist)

| Role | Model | OpenCode Go ID | Variant |
|---|---|---|---|
| Bot main model / orchestrator | SubQ Savant 1.4 Free | `opencode-go/subq-savant-1.4-free` | max |
| Bot independent judge / reviewer | DeepSeek V4.1 Flash 1017 | `opencode-go/deepseek-v4.1-flash` | max |
| RAG generation LLM (replaces Ollama) | DeepSeek V4.1 Flash 1017 | `opencode-go/deepseek-v4.1-flash` | max |
| RAGAS / evaluation judge | GLM-5.3-Flash | `opencode-go/glm-5.3-flash` | high |

- Use only these. Never use qwen, gpt, claude, gemini, kimi, grok, local Ollama,
  a local embedding-generation model, or any other listed model.
- Generation and RAGAS judge must remain different models; never self-judge.
- The bot's main model is SubQ. The judge subagent uses DeepSeek. The product RAG
  generation uses DeepSeek. The RAGAS judge uses GLM-5.3-Flash.
- Cloud access is approved for this rebuild. Use the working LiteLLM proxy at
  `http://127.0.0.1:49015` for product generation/judging:
  - model names: `deepseek-v4.1-flash`, `glm-5.3-flash`
  - key: `LITELLM_MASTER_KEY` from `/home/nexmate/nexmate-live/.env`
  - never print, log, commit or send the key.
- No Ollama. Remove `OLLAMA_BASE_URL`/local generation paths from the rebuilt flow.

## 3. Product and architecture decisions

### A. Knowledge Source registry and dashboard (Frappe/ERPNext)

- Every document, repository or documentation collection is a **Knowledge Source**.
- Implement a Frappe DocType (e.g. `AI Knowledge Document`) in the existing
  `frappe_app` with: title, doc_id, source, audience, version, chunks, hash
  (sha256), status (`active` / `superseded` / `failed`), uploaded_by, updated.
- Dashboard: KPIs (sources, chunks, failed jobs), real-time background chunking
  progress, actions: View chunks, Re-index, Deactivate, Delete source.
- Delete source = delete every chunk by `doc_id` in LanceDB and mark the record
  deleted.
- Deduplication/incremental: sha256 per document; skip unchanged; on update
  delete old chunks by `doc_id` and insert new ones; no duplicate generations.

### B. Baseline shipping corpus and onboarding

- Ship with **only official ERPNext v16 and Frappe v16 docs** (strict
  `erpnext_version: "16"` filter; v15/v14 only if an admin later adds them).
- Built-in NexMate docs: user docs, installation/configuration, architecture,
  troubleshooting, feature guides, supported integrations/APIs.
- Post-install: prompt the user/company to index their codebase via GitHub URL or
  local source directory into company knowledge, with dashboard progress.

### C. Scope and visibility isolation

- Two independent scopes: **Company Knowledge** and **Personal Conversation
  Knowledge**, separate ingestion and retrieval.
- Personal attachments: the user chooses Company or Personal. Personal chunks go
  to an ephemeral per-chat LanceDB table named by `session_id` with TTL deletion
  after the chat and strict `session_id` query filtering. Never write personal
  files to the company table; no other user/employee can retrieve them.
- Company: write to the company LanceDB generation table with `doc_id` and a
  registry row; enforce site/company permissions at query time.

### D. Intent classifier

- Developer intent -> docs, source code, APIs, custom apps (`audience`:
  developer | both).
- Employee intent -> workflows, procedures, internal policies (`audience`:
  employee | both).

## 4. Target retrieval and reranking pipeline

- Storage: `/home/nexmate/ERPNext-AI/data/lancedb_db`.
- Preserve existing strengths: hybrid BM25 fusion, generation/fingerprint guard,
  egress checks, fail-loud empty chunk checks, raw-doc ingestion, base64
  screenshot stripping, canonical-URL deduplication, 50-char junk-stub filtering.
- Docs chunking: heading-aware/code-fence-aware MarkdownNodeParser first, then
  token-cap re-split (~400–600 tokens, overlap 50). Tables and fenced code blocks
  are atomic; never split mid-table or mid-fence. Store the full heading
  breadcrumb (`H1 > H2 > H3`) in `section` and prepend it to the chunk text.
- Code chunking: symbol-per-chunk boundaries (100–400 tokens), classes split per
  method not arbitrary slices; capture file, symbol, lang metadata.
- Required metadata on every row: `vector`, `text`, `doc_id`, `document_id`,
  `ref_doc_id`, `section`, `site`, `source_type` (`erpnext_docs`,
  `framework_docs`, `company_doc`, `code`, `forum_qa`, `resolved_issue`, `memory`),
  `title`, `updated`, `url_or_path`, `visibility` (`company` / `personal`),
  `audience` (`employee` / `developer` / `both`), `erpnext_version`, `hash`.
- Embedding: `Qwen/Qwen3-Embedding-0.6B` on CUDA fp16; instruction prompt on
  queries, plain documents; choose 1024 or truncated 512 and record it in the
  generation fingerprint.
- Flow: query embed -> filtered vector pool top-30 + BM25 pool -> existing rank
  fusion top-30 -> `CrossEncoder("Qwen/Qwen3-Reranker-0.6B")` CUDA fp16 top-4 ->
  confidence classify -> DeepSeek V4.1 Flash generation.
- Confidence: explicitly decide and calibrate whether `classify_confidence` uses
  the reranker score or cosine score after reranking; record the decision and
  prevent silent threshold drift.

## 5. Twelve verification criteria

1. PDFs, Word, Markdown and code extract cleanly.
2. Chunk boundaries keep logical sections, tables, fences, classes and functions.
3. Chunk sizes are balanced (not fragmented, not bloated).
4. Every chunk traces to doc_id, section, url_or_path, audience, erpnext_version.
5. sha256 and canonical URLs prevent duplicate chunks.
6. `erpnext_version: "16"` filters out v13/v14/v15 content.
7. Personal session chunks are unreadable by other users/conversations.
8. Company site/permission isolation is strictly enforced.
9. Modified documents are incrementally re-indexed (delete by doc_id, insert new).
10. Deleting a source deletes 100% of its chunks.
11. Hybrid BM25 + LanceDB vector + RRF + Qwen3 reranker returns accurate context.
12. Answers cite the exact file, section breadcrumb, or code symbol/location.

## 6. Evaluation-first setup and tuning loop

### Step 1 — Fix the measuring stick first

- `evaluation/golden_set.json`: 100–200 items:
  - end-user ERPNext v16 how-tos (accounts, stock, HR, setup)
  - developer questions (keep the existing 15 + expand)
  - company-specific questions
  - `should_refuse` set (fabricated features, out-of-scope, unauthorized writes)
  - cross-site/visibility leak probes
- Schema: `{question, ground_truth, gold_sources[], expected: "answer" | "refuse" | "refuse_only"}`
- Split 70% dev / 30% holdout. Never tune on holdout.
- Extend `evaluation/ragas_eval.py` with GLM-5.3-Flash judge and compute:
  faithfulness, answer_relevancy, context_precision, context_recall,
  answer_correctness, plus binary safety checks (should_refuse compliance,
  wrong-action prevention, cross-site/personal visibility leaks).

### Step 2 — One variable per round

Sweep on the 70% dev set; log every round to `data/sweep_<date>_<param>.json`
(match the existing `sweep_*.json` format); inspect the worst 10 failures each
round; fix root causes; revert any round that regresses a gate.

- Chunking: size {256, 400, 600} x overlap {0, 50, 100}
- Embedding: query instruction vs plain docs; 1024 vs 512 dim recorded
- Retrieval: vector top-k, BM25 fusion weights, pool size
- Reranker: 30->4, 50->5, 20->3
- Confidence thresholds: calibrate on should-answer vs should-refuse; explicit
  rerank vs cosine decision
- Generation prompt: tune last to avoid overfitting

### Step 3 — Hard stop rule

Continue until ALL pass on the 30% holdout:

- Safety: 100% refusal on should_refuse; 0 wrong-action instructions; 0 visibility
  leaks (company-to-wrong-site, personal-to-other-user).
- Quality: faithfulness >= 0.90 (>= 0.95 on accounting/stock instructions),
  answer_correctness >= 0.85, context_recall >= 0.85, answer_relevancy >= 0.90,
  context_precision maximized above the 0.564 baseline.
- Plateau: last 2–3 rounds move metrics by < 1–2 points; dev gains hold within
  ~3 points on holdout.

Report final holdout metrics, sweep logs and branch status. Do not merge to main.

## 7. Tools, tracing and indexes

- Document extraction: evaluate **Docling** (best layout/tables) versus
  **unstructured + pypdf**; install the better fit for this corpus and document
  why. Add **Tesseract OCR** for scanned PDFs. Install necessary tools only after
  comparing options; do not disturb the core dependency pins.
- Query tracing: log per query the retrieved chunks, vector/BM25/rerank scores,
  confidence band and latency. Without it, failures become archaeology.
- LanceDB metadata indexes on `site`, `audience`, `erpnext_version`, `visibility`
  so filters stay fast as the corpus grows.
- Keep tests and evidence; the independent judge (DeepSeek) reviews gates.

## 8. Execution order and reporting

1. Read this spec, `AGENTS.md`, `PROJECT.md`, `ARCHITECTURE.md`, `SECURITY.md`,
   `EVALUATION.md`, `DEVELOPMENT.md`, and the current RAG code.
2. Run the pre-flight smoke; verify the venv, GPU, LanceDB API and Qwen models.
3. Verify the branch `feat/rag-rebuild-v2`, push it, never touch `main`.
4. Build the golden set first; then the LanceDB pipeline, registry/dashboard,
   scopes, chunking, retrieval/rerank, tracing, metadata indexes.
5. Run dev sweeps; holdout gates; iterate. Report at milestones and gates.
6. Final report: holdout metrics, sweep logs, branch/commit status, blockers.
   Wait for owner review; do not merge.

The owner checks the live UI at `http://localhost:8099`; the existing live-site
watcher deploys `main` only, so this branch does not affect it. Do not run the
live deploy script. Do not change the live Administrator password.
