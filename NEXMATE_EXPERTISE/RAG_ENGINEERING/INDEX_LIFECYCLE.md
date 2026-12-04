# Index and Ingestion Lifecycle

**Date:** 2026-12-04
**Scope:** Corpus ingestion, chunking, generations, freshness and rebuild.
**Status:** V for code; P for external practice; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Current design

### Corpus layers

One Chroma collection, with `source_type` metadata rather than separate stores (`config.py:140-141`, `rag/retriever.py:49`):

| Source type | Ingestion | Default visibility |
|---|---|---|
| `public_doc` | Cached Frappe/ERPNext markdown, heading parse, resplit, image scrub (`ingestion/chunk_and_embed.py`) | `public` (global, empty site) |
| `company_doc` | Project markdown, heading parse (`ingestion/ingest_project.py:167`) | `site` |
| `our_code` | Project Python, stdlib AST at function/class boundaries (`ingestion/ingest_project.py:76`) | `site` |
| `resolved_issue` | Commit message + diff after a successful edit (`tools/memory.py:67`) | `site` |
| `core_code` | Reserved; no pipeline | N/A |

ACL metadata is stamped at ingestion and checked at build time (`rag/acl.py:38-68`; V). This is the right place: a chunk missing ACL metadata fails the build rather than becoming silently public.

### Chunking

- Markdown heading parser (`MarkdownNodeParser`) then a token splitter for oversized sections: 400-token chunks, 50-token overlap, resplit above 2,400 chars, drop chunks under 50 chars (`config.py:126-138`, `ingestion/chunk_and_embed.py:120-150`; V).
- Code is parsed with Python's `ast` at function/class boundaries, not tree-sitter (`ingestion/ingest_project.py:76`; V). Large classes split at methods.
- Project discovery covers `.py` and `.md` only; other languages are not indexed (`ingestion/ingest_project.py:44`; V).

### Generations

`rag/generations.py` implements explicit index generations:

- A generation has a manifest with id, parent, sources, embedding fingerprint, ACL schema version and per-corpus counts (`rag/generations.py:71-96`).
- Publication is an atomic pointer swap after a verification callback (`rag/generations.py:119-139`).
- Rollback reactivates the parent, refusing a generation retired by an ACL revocation (`rag/generations.py:141-162`).
- Revocation is a durable ledger; a revoked generation cannot be republished (`rag/generations.py:164-201`).

This is a significant improvement over a single mutable collection and matches established practice: a collection's embedding dimension/metric are fixed at creation; model changes require a new collection and a controlled cutover (P: Chroma collections docs).

## Residual gaps

### IDX-01 — Default public ingestion is still destructive (V, HIGH)

`_embed_and_store()` deletes the target collection when no staged name is passed (`ingestion/chunk_and_embed.py:155-166`). The `--collection` staged path exists, but the default CLI path remains destructive. A public rebuild can remove company and resolved-issue chunks. The generation tooling is only safe if the operator uses the staged workflow in `DEVELOPMENT.md:417-475`; the code does not force it.

**Fix (R):** make the default refuse to touch the live collection; require `--collection` + `--publish`, or a `--bootstrap` flag for the initial empty store. Add a test that a public rebuild cannot delete non-public source types.

### IDX-02 — BM25 is process-scoped and generation-keyed (V, MEDIUM)

`get_keyword_index(generation)` builds the entire BM25 snapshot lazily from Chroma and caches it per process (`rag/keyword_index.py:209-259`). Consequences:

- A new generation published by another process is picked up on the next call only if the generation id changes; the cache key handles that.
- The confidence path does not pass the generation (RAG-01), so it can build a second, legacy snapshot.
- Memory is O(corpus) per worker; 7.4k chunks is fine, but it is not a persistent lexical index.

**Fix (R):** make the generation explicit everywhere; consider a persisted lexical index only when scale demands it (U9).

### IDX-03 — Code edits do not refresh `our_code` (V, MEDIUM)

A successful code edit indexes a `resolved_issue` chunk, not refreshed `our_code` chunks (`tools/edit.py:295`; V). A project sync replaces only `our_code`/`company_doc` (`ingestion/ingest_project.py:252`). The index can therefore describe an older version of the code while the repository has moved.

**Fix (R):** after a confirmed edit, queue an incremental update for the changed file's `our_code` nodes; or mark the generation stale and require a sync. Do not claim "current code" without it.

### IDX-04 — Embedding revision is `"unknown"` (V, MEDIUM)

`current_fingerprint()` records `revision: "unknown"` (`rag/retriever.py:62-73`). Compatibility checks enforce model name, dimensions and metric, but not the model weights revision. A same-name model update can silently change vectors (P: Chroma docs recommend pinning model identity). Record the HuggingFace commit/revision and refuse a mismatch when both sides know it.

### IDX-05 — No incremental update/delete (V, MEDIUM)

There is no per-document update or delete path; a change requires a new generation or a project sync. Deletions/updates land only via new generations (`rag/generations.py:1-10`; V). For ERPNext docs that change frequently, this is a freshness and cost problem.

**Fix (R):** add document-level upsert/delete with generation provenance; keep the generation pointer for publication, not for every mutation.

### IDX-06 — No ingestion tests (V, HIGH for confidence)

No test file targets `ingestion/chunk_and_embed.py`, `scrape_or_load_docs.py` or `ingest_project.py` (V: repository-wide search). The ACL stamping origin, chunk boundaries and resplit behavior are untested. This is a coverage gap with security relevance: a bad stamp can expose a chunk.

**Fix (R):** unit-test chunking, ACL stamping, source-type discovery and staged publication with a tiny fixture corpus. Assert every chunk has valid ACL metadata and that a missing stamp fails.

### IDX-07 — No version-pinned corpus (V, HIGH product)

`EXCLUDED_PATH_PATTERNS` removes versioned subtrees (`config.py:100-119`); the corpus is "current docs", not the installed version's docs. Combined with the suppressed version lookup on Desk, answers cannot be version-aware. This is larger than ingestion: it needs a versioned corpus strategy and a version signal from Frappe (U8/product).

## Recommended lifecycle

```text
source snapshot (versioned)
  -> chunk + stamp ACL + record source/version
  -> embed into a NEW collection
  -> write manifest (model revision, dims, metric, counts, ACL schema)
  -> verify counts + probe queries + ACL negatives
  -> atomic pointer swap
  -> keep parent for rollback; revoke on ACL incident
  -> incremental upsert/delete for changed documents
```

This is close to the existing generation design; the missing pieces are forced staging, revision pinning, incremental updates, and tests.

## Evidence limits

- No ingestion or retrieval was executed; the host has no embedding model, Chroma store or project virtualenv.
- Counts in historical progress notes (7,410 public + 325 project) are reported evidence, not a current inventory.
- The generation code is V; its live publication behavior is reported from the M4 run, not reverified.
