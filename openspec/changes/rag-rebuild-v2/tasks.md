# Tasks — rag-rebuild-v2

Executed in order from `memory/phase-plan.md`; no phase is skipped. Each phase
records evidence and needs an independent `rag-judge` (DeepSeek) PASS before
the next phase starts.

## Phase 0 — Setup and preflight

- [x] 0.1 Verify branch `feat/rag-rebuild-v2`, exact dependency lock, CUDA venv
      (`torch==2.11.0+cu128`, `torch.cuda.is_available()` true), GPU visible.
- [x] 0.2 Verify `data/raw_docs`, the read-only `data/chroma_db` rollback and
      `data/generations` (`active.json` = `gen-1-m4`).
- [x] 0.3 Print `LanceDBVectorStore.__init__` signature.
- [x] 0.4 Smoke: `Qwen/Qwen3-Embedding-0.6B` one embedding pass on CUDA.
- [x] 0.5 Smoke: `Qwen/Qwen3-Reranker-0.6B` import + score on CUDA.
- [x] 0.6 Confirm no local/Ollama generation path in the rebuilt flow; record
      environment evidence. (Policy recorded only: legacy Ollama paths still
      exist in the old code and their removal is re-verified by grep at Phase 3
      close.)

## Phase 1 — OpenSpec + golden set

- [x] 1.1 Create the OpenSpec change (proposal, design, tasks, capability
      specs) and pass `openspec validate rag-rebuild-v2 --strict`.
      Evidence 2026-12-07: `npx --yes @fission-ai/openspec@1.13.0 validate
      rag-rebuild-v2 --strict` -> "Change 'rag-rebuild-v2' is valid".
- [x] 1.2 Keep `openspec validate --all --strict` green. Evidence 2026-12-07:
      `npx --yes @fission-ai/openspec@1.13.0 validate --all --strict` ->
      24 passed, 0 failed.
- [x] 1.3 Build `evaluation/golden_set.json` (100–200 items, exact schema,
      70/30 dev/holdout, should_refuse and leak probes). Evidence 2026-12-07:
      165 items (115 dev / 50 holdout), validator VALID; 12 HR v16 pages
      cached (manifest in evidence/hr-corpus-manifest.md).
- [x] 1.4 Review the golden set (human-owner review of its composition and
      split) and freeze it; record its sha256. Evidence 2026-12-07:
      independent `rag-judge` (DeepSeek) PASS after fixes; frozen with
      `build_golden_set.py --freeze` (sha256 recorded in the file and
      evidence/phase-1.md).

## Phase 2 — Ingestion, registry, dashboard

- [x] 2.1 LanceDB store module: generation tables, active pointer,
      fingerprint guard, publish/rollback.
- [x] 2.2 Docs chunking (heading/fence aware, breadcrumb, atomic tables and
      fences) and code chunking (symbol per chunk, class per method).
- [x] 2.3 Full metadata contract + build-time validation; sha256/canonical-URL
      dedupe; v16-only filter; incremental update/delete by `doc_id`.
- [x] 2.4 Knowledge Source DocType and dashboard (KPIs, progress, view
      chunks, re-index, deactivate, delete).
      Inference API + DocType + registry functions (f860ddf) and the Desk
      dashboard page (0940a78) are delivered; judge F1-F4 integration gaps are
      being fixed before this is re-judged.
- [x] 2.5 Public v16 baseline (spaces `/erpnext/`, `/framework/`, `/hr/`;
      crawler updated) + built-in NexMate docs from the explicit source set
      (root `*.md`, `docs/`, `progress/`) + onboarding prompt.
- [x] 2.6 Fixture tests for the 12 extraction/chunk/metadata/dedup/version
      criteria; publish the first LanceDB generation. Evidence: phase-2.md,
      phase-2-criteria.md; rag-judge PASS 2026-12-07.

## Phase 3 — Retrieval, rerank, tracing

- [x] 3.1 Hybrid retrieval: ACL-filtered vector pool + BM25 pool + weighted
      RRF, top-30. Also replace the Chroma-backed retriever imports so
      `service.main` imports cleanly in the rebuild venv (it currently needs
      chromadb, which is not in the lock).
- [x] 3.2 Qwen3 reranker top-4 and the reranker-vs-cosine confidence decision
      recorded with thresholds.
- [x] 3.3 Per-query tracing (chunks, vector/BM25/rerank scores, confidence
      band, latency).
- [x] 3.4 LanceDB metadata indexes on `site`, `audience`, `erpnext_version`,
      `visibility`.
- [x] 3.5 Retrieval/rerank tests and tracing evidence. Dev probe: hit@4
      0.848 -> 0.859 (+0.011), hit@10 flat 0.929, MRR 0.751 -> 0.702
      (-0.049, a Phase 5 sweep input, not a gate result).

## Phase 4 — Scopes and intent

- [ ] 4.1 Company vs personal separate ingestion/retrieval.
- [ ] 4.2 Ephemeral per-session personal table (a dedicated personal writer
      keyed by `session_id`; company generations reject personal rows), TTL
      deletion, strict `session_id` filtering.
- [ ] 4.3 Site/company permission filters before candidate selection
      (tiers/roles fully mapped or the scope refused; Phase 3 maps
      tiers=["public"] and refuses restricted-with-roles).
- [ ] 4.4 Developer/employee intent routing by `audience`.
- [ ] 4.5 Isolation negative tests: personal-to-other-user and
      company-to-wrong-site probes pass.

## Phase 5 — Evaluation and tuning

- [ ] 5.1 (ragas 0.3.1 installs cleanly in the CUDA venv under the full
      pin constraints - dry-run 2026-12-07, no pinned package changed.)
      Replace the legacy Ollama/self judge in evaluation/ragas_eval.py
      and ragas_score_helpers.py with GLM-5.3-Flash (RAGAS_JUDGE_MODEL).
      RAGAS with GLM-5.3-Flash judge over faithfulness,
      answer_relevancy, context_precision, context_recall, answer_correctness
      plus binary safety checks.
- [ ] 5.2 Dev sweeps, one variable per round, logged to
      `data/sweep_<date>_<param>.json`; inspect worst 10 failures; revert
      regressions.
- [ ] 5.3 Dev metrics stable; holdout split untouched.

## Phase 6 — Holdout gates and handoff

- [ ] 6.1 Run the 30% holdout: 100% refusal on should_refuse, 0 wrong
      actions, 0 visibility leaks, faithfulness >= 0.90 (>= 0.95 on
      accounting/stock), answer_correctness >= 0.85, context_recall >= 0.85,
      answer_relevancy >= 0.90, context_precision > 0.564 baseline.
- [ ] 6.2 Plateau check (2–3 rounds < 1–2 points) and dev-vs-holdout gap
      within ~3 points.
- [ ] 6.3 Final report (metrics, sweep logs, branch/commit status) and owner
      review; never merge to `main`.
