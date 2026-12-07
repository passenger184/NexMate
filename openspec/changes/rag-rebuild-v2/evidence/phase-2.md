# Phase 2 evidence — ingestion, registry, dashboard

- Date: 2026-12-07
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`
- Venv: `/home/nexmate/.venvs/erpnext-ai-cuda` (Python 3.12.3, torch 2.11.0+cu128)

## Delivered units (commits on feat/rag-rebuild-v2)

| Unit | Commit | Evidence |
|---|---|---|
| LanceDB generation store + metadata contract (2.1) | `2640ea3` | `tests.test_lancedb_store`: 56 tests OK (35 at first delivery, then clone/site/hardening tests); manifest/pointer under `data/generations/lancedb/`, Chroma `active.json` untouched |
| Structure-preserving chunking (2.2) | `c5e6965` | `tests.test_chunking`: 17 tests OK; 60-doc real trial: 633 chunks, max 350 tokens, 0 oversize atomics |
| Qwen3 embedder + baseline builder (2.3/2.5) | `a4cf5b5` | `tests.test_embedder` + `tests.test_build_generation`: 40 tests OK incl. a real-GPU smoke (dim 1024, unpublished) |
| Empty-source policy fix | `682fff4` | 4 empty cached pages reported and skipped; zero-chunk corpus still fails |
| Knowledge ops API (2.3/2.4 inference side) | `00a69a1` | `tests.test_knowledge_service` + `tests.test_lancedb_store`: 94 tests OK; clone/delete/ingest never mutate the parent generation |

## First baseline generation (2.5)

Command (detached, log `/tmp/baseline-build-2.log`):

```bash
/home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m ingestion.build_generation --site frontend --publish
```

Result:

```
Skipped 4 empty source(s) (fail-loud list):
  - https://docs.frappe.io/erpnext/articles: no chunks above the stub floor
  - https://docs.frappe.io/framework/cookbook: no chunks above the stub floor
  - https://docs.frappe.io/framework/introduction: no chunks above the stub floor
  - https://docs.frappe.io/framework/new-wiki-page: no chunks above the stub floor
Generation lgen-20261207T120135Z-3f9dea54: 8390 rows {'erpnext_docs': 5986, 'framework_docs': 1718, 'company_doc': 686} (parent None)
Published lgen-20261207T120135Z-3f9dea54 as the active LanceDB generation
```

Corpus: cached v16 docs (`/erpnext/`, `/framework/`, `/hr/`, versioned subtrees
excluded) plus NexMate repo docs (root `*.md`, `docs/`, `progress/`) for site
`frontend`. Metadata indexes created before publication; the generation was
verified against the live embedding fingerprint. The Chroma rollback pointer
`data/generations/active.json` (`gen-1-m4`) is unchanged.

Rebuilt after the F7 fix (2026-12-07 14:02 UTC), log `/tmp/baseline-build-3.log`:

```
Chunk stats: 8390 chunks, tokens min=11 median=93.0 p95=321.0 max=3449, oversize_atomic=25, dropped_stubs=592
Generation lgen-20261207T140243Z-f10298a0: 8390 rows {'erpnext_docs': 5986, 'framework_docs': 1718, 'company_doc': 686} (parent lgen-20261207T120135Z-3f9dea54)
Published lgen-20261207T140243Z-f10298a0 as the active LanceDB generation
```

The 25 oversize chunks are atomic tables/fences that must never be split; they are
now counted in the manifest. The prior generation is retained as parent for rollback.

## Root test-suite baseline (2026-12-07)

Command: `PYTHON_DOTENV_DISABLED=1 /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest discover -s tests`

Result: `Ran 1038 tests` -> `FAILED (errors=37)` with **0 failures**. All 37
errors are pre-existing environment errors in Chroma/Frappe-dependent code:
23 missing-`chromadb` imports and 14 `AttributeError: module 'tools' has no
attribute 'memory'` raised from `tests/test_edit.py` setUp; chromadb is deliberately absent from the
rebuild lock. The four gateway failures that the registry's new API methods
initially caused were fixed by updating the API-surface counts
(`tests/test_frappe_gateway.py`). Log: `/tmp/root-suite-final.log`.

## Closed in this phase

- Knowledge registry DocType + dashboard: DocType, registry functions,
  seven whitelisted API methods, realtime progress and the Desk page
  (`f860ddf`, `0940a78`, `391853b`); 109 frappe_app tests OK (11 pre-existing
  live-site skips), JS syntax checked with node.
- Extraction comparison and OCR (`evidence/extraction-comparison.md`,
  `536661f`): Docling chosen for PDF/DOCX, plain read for Markdown/code,
  pypdf text-layer probe, Tesseract OCR fallback. Tesseract OCR and
  poppler-utils were installed system-wide for the evaluation; the CUDA venv
  was never touched. Docling cannot be installed in the CUDA venv (pin
  conflicts), so it runs from a separate extraction venv through
  `ingestion/extract_cli.py`; pypdf/pytesseract/pdf2image were added to the
  CUDA venv without changing any pinned package (`pip check` clean, torch CUDA
  still true).
- Twelve-criteria mapping: `evidence/phase-2-criteria.md`. Criteria 1-6, 9 and
  10 have Phase 2 evidence; 7-8 belong to Phase 4 and 11-12 to Phase 3.
- Combined rebuild suites: 168 tests OK
  (`test_chunking test_lancedb_store test_embedder test_build_generation
  test_knowledge_service test_extraction`).

## Independent review

`rag-judge` (DeepSeek V4.1 Flash) reviewed Phase 2 three times; the third
review returned **PASS** at HEAD `dd9aa3b` (all earlier blockers closed with
reproducible evidence, no test weakened, Chroma rollback intact).

Carried into later phases (non-blocking):
- A node `vm` harness that actually executes the Desk page (now only
  source-pattern assertions plus `node --check`).
- DNS TOCTOU on the GitHub clone (resolve once more / pin the validated IPs).
- Phase 4 must land the query-time site filter that now carries site trust
  together with the verified service key.
- The separate Docling extraction venv installation (documented as a separate
  setup step; the in-venv PDF/OCR path works without it).

## Phase 2 re-review fixes (2026-12-07)

The first judge review FAILed; every finding was fixed and the second
re-review's blockers were fixed too:

- Registry writer: `sync_registry_from_service` mirrors `/knowledge/sources`
  into the DocType, exposed as `knowledge_sync` and a dashboard button.
- Onboarding: the card appears when there are no COMPANY sources and starts a
  bounded background job for a local directory or GitHub URL.
  Security: System Manager only, local paths under `nexmate_code_source_roots`
  (default `/home/nexmate`), GitHub hosts allowlisted and DNS-checked against
  private/link-local/loopback addresses.
- Progress: the indexing job publishes per-batch ticks to the requesting
  user's realtime room.
- Dashboard actions: View chunks (`/knowledge/chunks`), Deactivate (deletes the
  chunks first, then supersedes), Re-index (refreshes the row), failed jobs
  recorded on every service failure; dashboard queries are bounded and
  aggregate in the database.
- Codebase `doc_id`s are repository-scoped (`repo:<host>/<owner>/<name>/<rel>`
  or `repo:local:<basename>-<hex>/<rel>`) so two repos cannot delete each
  other's chunks.
- Destructive registry actions require the caller's own site; shared public
  docs can only be destroyed by a System Manager.
- Company generations reject `visibility=personal`; code documents are
  symbol-chunked; oversize atomic chunks are counted and persisted in the
  manifest; the site rule is per request (no process-global comparison).
- Evidence counts above are from HEAD `dd9aa3b`; the root suite is
  `/tmp/root-suite-final.log` (1038 tests, 0 failures, 37 pre-existing import
  errors).

Known residual: a direct call to the service `/knowledge/ingest` (bypassing
Frappe) does not create a registry row; the dashboard's "Sync registry" action
reconciles it. The product flow goes through Frappe, which registers rows.
