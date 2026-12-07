# Phase 2 evidence — ingestion, registry, dashboard

- Date: 2026-12-07
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`
- Venv: `/home/nexmate/.venvs/erpnext-ai-cuda` (Python 3.12.3, torch 2.11.0+cu128)

## Delivered units (commits on feat/rag-rebuild-v2)

| Unit | Commit | Evidence |
|---|---|---|
| LanceDB generation store + metadata contract (2.1) | `2640ea3` | `tests.test_lancedb_store`: 35 tests OK; manifest/pointer under `data/generations/lancedb/`, Chroma `active.json` untouched |
| Structure-preserving chunking (2.2) | `c5e6965` | `tests.test_chunking`: 17 tests OK; 60-doc real trial: 633 chunks, max 350 tokens, 0 oversize atomics |
| Qwen3 embedder + baseline builder (2.3/2.5) | `a4cf5b5` | `tests.test_embedder` + `tests.test_build_generation`: 34 tests OK incl. a real-GPU smoke (dim 1024, unpublished) |
| Empty-source policy fix | `00a69a1` | 4 empty cached pages reported and skipped; zero-chunk corpus still fails |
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

## Open in this phase

- Knowledge registry DocType + dashboard (Frappe side) - in progress.
- Extraction comparison Docling vs unstructured+pypdf and OCR - in progress
  (note will land at `evidence/extraction-comparison.md`).
- 12-criteria fixture evidence and independent `rag-judge` review - pending.
