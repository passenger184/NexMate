# Phase 2 evidence — ingestion, registry, dashboard

- Date: 2026-12-07
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`
- Venv: `/home/nexmate/.venvs/erpnext-ai-cuda` (Python 3.12.3, torch 2.11.0+cu128)

## Delivered units (commits on feat/rag-rebuild-v2)

| Unit | Commit | Evidence |
|---|---|---|
| LanceDB generation store + metadata contract (2.1) | `2640ea3` | `tests.test_lancedb_store`: 49 tests OK (35 at first delivery, 14 clone tests added); manifest/pointer under `data/generations/lancedb/`, Chroma `active.json` untouched |
| Structure-preserving chunking (2.2) | `c5e6965` | `tests.test_chunking`: 17 tests OK; 60-doc real trial: 633 chunks, max 350 tokens, 0 oversize atomics |
| Qwen3 embedder + baseline builder (2.3/2.5) | `a4cf5b5` | `tests.test_embedder` + `tests.test_build_generation`: 35 tests OK incl. a real-GPU smoke (dim 1024, unpublished) |
| Empty-source policy fix | `682fff4` | 4 empty cached pages reported and skipped; zero-chunk corpus still fails |
| Knowledge ops API (2.3/2.4 inference side) | `00a69a1` | `tests.test_knowledge_service` + `tests.test_lancedb_store`: 73 tests OK; clone/delete/ingest never mutate the parent generation |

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

Result: `Ran 1012 tests` -> `FAILED (errors=37)` with **0 failures**. All 37
errors are import errors of pre-existing Chroma/Frappe-dependent modules
(`ModuleNotFoundError: No module named 'chromadb'` x23, plus modules importing
frappe or the legacy memory tool); chromadb is deliberately absent from the
rebuild lock. The four gateway failures that the registry's new API methods
initially caused were fixed by updating the API-surface counts
(`tests/test_frappe_gateway.py`). Log: `/tmp/root-suite.log`.

## Closed in this phase

- Knowledge registry DocType + dashboard: DocType, registry functions,
  four whitelisted API methods, realtime progress and the Desk page
  (`f860ddf`, `0940a78`); 61 frappe_app tests OK (11 pre-existing live-site
  skips), JS syntax checked with node.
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
- Combined rebuild suites: 142 tests OK
  (`test_chunking test_lancedb_store test_embedder test_build_generation
  test_knowledge_service test_extraction`).

## Open in this phase

- Independent `rag-judge` review of Phase 2 - pending.
- The separate Docling extraction venv installation (documented as a separate
  setup step; the in-venv PDF/OCR path works without it).
