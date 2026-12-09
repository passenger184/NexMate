# Design — rag-rebuild-v2

Authority: `RAG_REBUILD_SPEC.md` is binding; this document records HOW the
rebuild meets it. Where the spec leaves a choice open (embedding dimension,
confidence signal, extraction tool), this design states the decision rule and
the sweep that must settle it on the dev split before it is frozen.

## Context

- Repository `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`,
  NexMate (WSL) host, RTX 4050 Laptop 6 GB.
- CUDA venv `/home/nexmate/.venvs/erpnext-ai-cuda` (Python 3.12,
  `torch==2.11.0+cu128`), exact dependency lock in `requirements.txt`.
- Existing data: `data/raw_docs` (public docs cache), `data/chroma_db`
  (read-only rollback), `data/generations` (`active.json` = `gen-1-m4`).
- Legacy reference checkout `/home/passenger/ERPNext-AI` is never edited or
  executed.

## Goals and success conditions

1. Serve ERPNext v16 / Frappe v16 knowledge from LanceDB with Qwen3 GPU
   embeddings and reranking.
2. Keep company and personal knowledge absolutely separated.
3. Reach every holdout gate in `RAG_REBUILD_SPEC.md` §6 on a frozen golden
   set, with independent judging.
4. Leave Chroma untouched as rollback; never merge to `main`.

## Decisions

### D1. LanceDB generations, not in-place mutation

`data/lancedb_db` holds one table per generation
(`chunks__<generation-id>`), plus a JSON pointer (`active.json`) under
`data/generations` describing the active LanceDB generation and its
fingerprint. Ingestion always writes a NEW generation table; it never
overwrites the active one. Publication verifies row counts, metadata
completeness and a probe query before the atomic pointer swap. The prior
generation is retained for one-step rollback.

Rationale: the current destructive shared rebuild can delete unrelated
corpora mid-run; generations make every publish reversible and auditable.

Verified API notes (lancedb 0.42.1, probe run 2026-12-07): `lancedb.connect(uri)`
returns a database; `db.create_table(name, data=..., mode="overwrite"|"create")`;
`table.create_scalar_index(column, *, replace=True, index_type="BTREE",
wait_timeout=None, name=None, exist_ok=False)` creates the metadata indexes;
`db.list_tables()` enumerates tables (`table_names()` is deprecated);
`db.open_table(name)` and `db.drop_table(name)` complete the lifecycle.
`LanceDBVectorStore.__init__` defaults to `mode='overwrite'`, so generation
tables are managed explicitly and the active table is never the target of an
overwrite-mode write.

### D2. Embedding model and dimension

`Qwen/Qwen3-Embedding-0.6B`, CUDA fp16, instruction prompt on queries and
plain text for documents. Candidate output dimension 1024 versus truncated 512
is a sweep variable; the chosen value is recorded in the generation
fingerprint (`model`, `revision`, `dimensions`, `metric`) so a mismatched
index fails loud instead of serving silently corrupted ranking.

### D3. Chunking contract

- Docs: `MarkdownNodeParser` heading split → token-cap re-split (target
  400–600 tokens, overlap 50). Tables and fenced code blocks are atomic; a
  split never cuts through them. `section` stores the full breadcrumb
  (`H1 > H2 > H3`) and the breadcrumb is prepended to the embedded text.
- Code: symbol per chunk (100–400 tokens), classes split per method with a
  `Class.method` symbol path, capturing file, symbol and language metadata.
- Junk stubs under 50 characters are dropped; base64 screenshot data-URIs are
  stripped before chunking; canonical-URL and sha256 dedupe happen before
  embedding.

### D4. Metadata schema (every row)

`vector`, `text`, `doc_id`, `document_id`, `ref_doc_id`, `section`, `site`,
`source_type` (`erpnext_docs` | `framework_docs` | `company_doc` | `code` |
`forum_qa` | `resolved_issue` | `memory`), `title`, `updated`, `url_or_path`,
`visibility` (`company` | `personal`), `audience` (`employee` | `developer` |
`both`), `erpnext_version`, `hash`, plus `session_id` for personal rows.

Rows missing required metadata are rejected at build time (fail loud), not
silently skipped.

### D5. Version policy

Baseline corpus is v16 only: paths under `/erpnext/v<digits>/` or
`/framework/v<digits>/` are excluded at load time and every row carries
`erpnext_version`; a strict `"16"` filter is applied at query time. Older
versions are admitted only if an administrator later ingests them.

### D6. Retrieval and reranking

```text
query -> Qwen3 query embedding
      -> ACL-filtered vector pool (top-30) ┐
      -> ACL-filtered BM25 pool         ──┤-> weighted RRF top-30
                                          -> Qwen3 reranker (top-4)
                                          -> confidence classify
                                          -> DeepSeek generation
```

Authorization predicates are applied INSIDE every pool query and to lexical
candidates BEFORE fusion; denied content never enters candidate lists. RRF
weights, pool sizes and reranker cut-offs are sweep variables. The confidence
signal is decided explicitly: reranker score after reranking, or the cosine
score, calibrated on should-answer vs should-refuse items; the choice and
thresholds are recorded in config and in the phase evidence so thresholds
cannot drift silently.

### D7. Scopes and isolation

- Company scope: rows with `visibility="company"` in the company generation
  table, filtered by `site` and role/permission scope at query time.
- Personal scope: rows with `visibility="personal"` in an ephemeral table per
  chat named by `session_id`, TTL-deleted after the chat; every personal query
  filters `session_id == <caller session>` so another conversation can never
  read them.
- Personal files are never written to the company table.

### D8. Generation and judging

- RAG generation: DeepSeek V4.1 Flash 1017 via the LiteLLM proxy
  (`http://127.0.0.1:49015`, model `deepseek-v4.1-flash`), key from
  `LITELLM_MASTER_KEY` in `/home/nexmate/nexmate-live/.env`, never logged.
- RAGAS judge: GLM-5.3 (`glm-5.3`) through the same proxy. The
  judge is a different model from the generator; self-judging is prohibited.
- The bot's own model is SubQ Savant 1.4 Free (`opencode-go/subq-savant-1.4-free`);
  the independent `rag-judge` subagent is Muse Ember 1.1 Free.
- Egress stays deny-by-default with explicit grants; secrets are excluded from
  every payload.

### D9. Registry and dashboard

Frappe DocType `NexMate Knowledge Document` (title, doc_id, source, audience,
version, chunks, hash, status `active|superseded|failed|deleted`, uploaded_by,
updated) plus a dashboard with KPIs (sources, chunks, failed jobs), live
chunking progress and actions (view chunks, re-index, deactivate, delete). The
DocType record is the registry of truth for `doc_id` → chunks; deleting a
source deletes every chunk by `doc_id` and marks the record deleted.
Incremental update: sha256 unchanged → skip; changed → delete old chunks by
`doc_id`, insert new ones, bump version.

### D10. Evaluation

`evaluation/golden_set.json` is frozen before tuning: 100–200 items with
`{question, ground_truth, gold_sources[], expected: "answer"|"refuse"|"refuse_only"}`,
split 70% dev / 30% holdout by a deterministic seed and stored split field.
Items cover end-user v16 how-tos, developer questions, company-specific
questions, should-refuse probes (fabricated features, out-of-scope,
unauthorized writes) and cross-site/visibility leak probes. Dev sweeps change
one variable per round, log to `data/sweep_<date>_<param>.json`, and inspect
the worst 10 failures. The holdout split is never used for tuning; it is run
once per candidate configuration at gates.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| 6 GB VRAM shared by embedder + reranker | fp16, small batches, sequential load phases, `nvidia-smi` checks |
| Qwen3 model download needs network | prefetch once during setup; cache under the HF cache |
| Torch CUDA install is large/slow | single background install with log; never a second concurrent pip |
| Judge model drift (GLM) | fixed model id + temperature 0 + prompt version recorded with results |
| Reranker latency | batched scoring, measured per-query latency in tracing |
| Silent threshold drift | thresholds live in config with the calibration record in evidence |
| Personal-data leak | session_id filter in every personal query + negative probes in the golden set |
| Rollback | Chroma read-only; LanceDB generations with active pointer |

## Model and data contracts

- Allowlist only: SubQ (bot), DeepSeek V4.1 Flash (generation), Muse Ember 1.1
  Free (independent judge), GLM-5.3 (RAGAS judge). No other model, no Ollama.
- The LiteLLM key is read from the environment file at call time; it is never
  printed, logged, committed or embedded in prompts.
- Private corpus data reaches a cloud model only through the approved
  generation/judge path for this rebuild, with egress checks.

## Open questions settled by sweeps (not by assumption)

1. Embedding dimension 1024 vs 512 (recorded in the fingerprint).
2. Confidence signal: reranker vs cosine, and its thresholds.
3. Chunk size/overlap within the specified grid.
4. Reranker cut-off 30→4 vs 50→5 vs 20→3.
5. Docling vs unstructured+pypdf for extraction, with Tesseract OCR for
   scanned PDFs.

Each resolution is recorded in the sweep log and the phase evidence before the
next phase starts.

## P3-3 owner decisions (binding, recorded 2026-12-08)

The owner's P3-3 decisions are binding and are not changed by this design:

- **U1** v1 is single-site; future shared inference with strict site isolation.
  Alignment: every row carries `site`, retrieval filters on it before fusion,
  public docs use `site=""`, and private knowledge stays per site. The
  isolation negatives in Phase 4 pin the mechanism.
- **U2** Option A: AI-owned rebuildable index with Frappe authorization and
  business control. Alignment: LanceDB generations are owned by the inference
  service, the Fraze registry authorizes and records what is indexed, and
  generation/validate/publish/rollback plus complete deletion already exist.
- **U4** HTTP+JSON, M2 service auth, versioned `/api/v1/`, signed short-lived
  user context, tools via Frappe, Frappe realtime, provider adapters, no
  message bus v1. Alignment: the service is HTTP+JSON behind the Frappe
  gateway with M2 key auth; the `/api/v1/` versioned surface is a Phase 6
  alignment task (not retrofitted mid-sweep).
- **U7** at-least-once idempotent execution with reconcile-before-retry,
  append-only audit with RBAC/redaction, default 1-year retention, RPO 15m /
  RTO 24h. Alignment: writes stay Frappe-owned and audited; retention and
  RPO/RTO are deployment concerns recorded in the Phase 6 handoff.
- **U8** v16-only first, Python 3.12, SemVer 0.x, Bench + Docker, bench migrate,
  tested backup/restore/rollback; no multi-version. Alignment: the baseline is
  v16-only (`erpnext_version = "16"` filter), the venv is Python 3.12, and
  packaging/release is Phase 6.

These decisions are architecture direction, not production, cloud or release
approval.
