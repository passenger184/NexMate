# Phase 2 evidence — the twelve verification criteria

- Date: 2026-12-07
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`
- Venv: `/home/nexmate/.venvs/erpnext-ai-cuda` (Python 3.12.3, torch 2.11.0+cu128)

Phase 2 owns the extraction/chunk/metadata/dedup/version subset (1-6, 9, 10).
Criteria 7-8 are Phase 4 and 11-12 are Phase 3 by `memory/phase-plan.md`.

| # | Criterion | Evidence (command, date, result) | Status |
|---|---|---|---|
| 1 | PDFs, Word, Markdown and code extract cleanly | `evidence/extraction-comparison.md` (2026-12-07): Docling PDF 6/6 phrases, 4/4 table rows; DOCX 2/2; MD 5/5. `tests.test_extraction` 17 tests OK (PDF/OCR paths stubbed); one manual OCR smoke outside the suite read an image-only PDF. DOCX in-process needs the separate Docling extraction environment (documented; not installed). | PARTIAL (md/txt/code verified; PDF+OCR stub-tested + one manual smoke; DOCX pending the Docling venv) |
| 2 | Chunk boundaries keep sections, tables, fences, classes, functions | `tests.test_chunking` 17 OK: long table whole in one chunk, 5-backtick fence whole, class split per method with `Class.method`, oversized function re-split with no lost/duplicated lines. | PASS |
| 3 | Chunk sizes balanced | `tests.test_chunking` balanced-size assertion. Full corpus build 2026-12-07 (`lgen-20261207T140243Z-f10298a0`): 8,390 chunks, tokens min 11 / median 93 / p95 321 / max 3,449; `oversize_atomic=25` (0.3%, all atomic tables/fences that must stay whole) and `dropped_stubs=592`, both now persisted in the manifest `chunk_stats` and printed by every build. | PASS (atomic oversize blocks explicitly reported) |
| 4 | Every chunk traces to doc_id, section, url_or_path, audience, erpnext_version | `rag/metadata.py` contract validated at build time and again at publication (`verify_generation` metadata completeness); `tests.test_build_generation` asserts every row. | PASS |
| 5 | sha256 and canonical URLs prevent duplicate chunks | `tests.test_build_generation`: duplicate canonical URLs embedded once, source sha256 stored per row; `tests.test_knowledge_registry`: unchanged hash is a no-op. | PASS |
| 6 | `erpnext_version = "16"` filters out v13/v14/v15 | Loader excludes versioned subtrees (`/erpnext/v*`, `/framework/v*`, `/hr/v*`) - `tests.test_build_generation`; the baseline generation was built from 1012 cached pages minus the one v13 page. The strict query-time filter lands with the Phase 3 retriever. | PARTIAL (corpus side PASS; query side Phase 3) |
| 7 | Personal session chunks unreadable by other users/conversations | Phase 4 scope work; not implemented yet. | PENDING (Phase 4) |
| 8 | Company site/permission isolation strictly enforced | Phase 4 scope work; not implemented yet. | PENDING (Phase 4) |
| 9 | Modified documents incrementally re-indexed (delete by doc_id, insert new) | `tests.test_lancedb_store` clone/replace tests and `tests.test_knowledge_service` ingest: old rows for the doc_id are dropped 100%, new rows inserted, other rows byte-identical, parent generation unchanged. | PASS |
| 10 | Deleting a source deletes 100% of its chunks | `tests.test_lancedb_store` delete_by_doc_id re-count; `tests.test_knowledge_service` `/knowledge/delete` (404 unknown, 409 last document, parent untouched). | PASS |
| 11 | Hybrid BM25 + LanceDB + RRF + Qwen3 reranker returns accurate context | Phase 3 retrieval work; vector-only probe on the baseline shows the expected pre-rerank gaps. | PENDING (Phase 3) |
| 12 | Answers cite the exact file, section breadcrumb or code symbol | Phase 3 generation work. | PENDING (Phase 3) |

## Commands used

```bash
/home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
  tests.test_chunking tests.test_lancedb_store tests.test_embedder \
  tests.test_build_generation tests.test_knowledge_service tests.test_extraction
/home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m ingestion.build_generation --site frontend --publish
```

The first published generation is `lgen-20261207T120135Z-3f9dea54` with 8,390
rows (erpnext_docs 5,986 / framework_docs 1,718 / company_doc 686).
