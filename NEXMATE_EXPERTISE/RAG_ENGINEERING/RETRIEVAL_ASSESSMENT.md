# Retrieval Assessment

**Date:** 2026-12-04
**Scope:** Hybrid retrieval, ranking, confidence and ACL at `a2c7a0e`.
**Status:** V for code; P/F for external practice; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Pipeline as implemented

```text
question
  -> local query embedding (BAAI/bge-small-en-v1.5, 384 dims)
  -> vector pool A: public_doc, metadata-filtered by ACL scope, n = k*2 = 16
  -> vector pool B: our_code | company_doc | resolved_issue, same filter (optional)
  -> BM25 top-n over the same collection, then ACL filter
  -> weighted RRF (vector 1.0, keyword 1.5, company 1.25 when project-scoped)
  -> best-chunk-per-document dedupe (second chunk only with near-equal BM25)
  -> top-k = 8
  -> confidence heuristic -> refusal or generation
```

Sources: `rag/retriever.py:192-344`, `rag/keyword_index.py:137-200`, `config.py:143-225` (V).

### What is good

- **Hybrid BM25 + dense is the right default for ERPNext.** Doctype names, hook names, error strings and CLI commands are exact-term queries; BM25 protects them (P: BEIR, arXiv 2104.08663, 2021; Anthropic contextual retrieval, 2024, vendor experiment).
- **RRF is training-free and robust.** Weighted RRF with `k=60` is a defensible fusion method; it avoids cross-engine score calibration (P: Cormack et al., SIGIR 2009).
- **ACL predicates are applied before fusion on vector pools and BM25 candidates**, so denied content does not enter the candidate list (`rag/retriever.py:232-265`, `rag/acl.py:127-157`; V). This is materially better than post-filtering an answer.
- **Per-document dedupe** keeps the context diverse; the second-chunk exception is a sensible compromise for long pages.
- **Confidence can refuse without a model call**, saving cost and reducing fabrication (`rag/retriever.py:347-393`; V).

### What is weak

#### RAG-01 — Confidence uses the wrong index generation (V, HIGH)

`retrieve()` calls `get_keyword_index(generation)` with the active generation (`rag/retriever.py:256`). `classify_confidence()` calls `get_keyword_index()` with no argument (`rag/retriever.py:366`), which resolves to the legacy collection (`rag/keyword_index.py:233-259`). Consequences:

- If the legacy collection exists, coverage/df/unseen-term statistics come from a different corpus than the retrieved chunks. A query can be vetoed or rescued against stale statistics.
- If the legacy collection was retired after a managed generation, the call raises `RuntimeError` and every RAG turn fails at confidence time.

The M4 live evidence published `gen-1-m4` while the legacy store remained, so the failure is latent rather than observed. Fix: pass `active_generation()` (or the generation stored on each chunk) into `classify_confidence`, and test both legacy and managed-only stores.

#### RAG-02 — No reranker (V, quality ceiling)

First-stage retrieval returns 8 chunks after fusion; there is no cross-encoder or LLM reranker. BEIR found BM25 + cross-encoder reranking was the strongest zero-shot architecture on 16/18 datasets (P: BEIR 2021); Anthropic reports contextual hybrid + reranking cut top-20 failure from 5.7% to 1.9% (P/F: vendor experiment, 2024). A reranker is not free: latency, a new model dependency and a calibration rerun are required. It should be evaluated on a held-out set before adoption.

#### RAG-03 — One chunk per document by default (V, MEDIUM)

`retrieve()` keeps the best chunk per `url_or_path` and only allows a second chunk when its BM25 is at least 90% of the page's best (`rag/retriever.py:319-343`). For long Frappe pages (e.g., `hooks.md` with 94 chunks), the answering section can be dropped because a sibling chunk ranks higher. Parent-document retrieval or a larger per-document budget would help (P: LlamaIndex Auto Merging Retriever docs).

#### RAG-04 — Calibration sample is tiny (V, MEDIUM)

Thresholds were calibrated on 15 developer questions and 3 negatives (`config.py:188-225`). The recorded RAGAS baseline has 8/15 valid faithfulness rows. A 15-question calibration cannot support a general confidence claim across accounting, stock, HR and custom apps. A held-out set of at least 100–300 questions with gold passages is needed (P: BEIR's out-of-domain finding; standard IR evaluation practice). See `TESTING_EVALUATION/EVALUATION_HARNESS_ASSESSMENT.md`.

#### RAG-05 — Keyword-only hits re-embed every chunk (V, performance)

For each BM25-only hit, `_cosine()` computes a fresh text embedding with the local model (`rag/retriever.py:287-296`). With 16 candidates this can add substantial CPU latency per query. Cache embeddings or store them with the chunk; the BM25 side already has the text.

#### RAG-06 — No token budget for passages (V, MEDIUM)

Generation concatenates up to 8 passages plus history with no token count (`rag/generator.py:303-318`). History is bounded (6 turns/6,000 chars), but passages are not. A long page can overflow the model context or inflate cost. Enforce a passage token budget and truncate deterministically with provenance.

#### RAG-07 — Version awareness is absent (V, HIGH for product invariant)

The public corpus excludes versioned subtrees (`config.py:100-119`) and is not pinned to the installed Frappe/ERPNext version. Desk-attributed requests suppress the version lookup (`service/main.py:941-942`). A "current docs" corpus plus no installed-version context cannot satisfy "version-aware" (`PROJECT.md:66-74`). This is a product/architecture gap, not just retrieval tuning.

#### RAG-08 — ACL is coarse and not Frappe permission parity (V, by design)

`rag/acl.py` implements public/site/restricted tiers with role intersection. A developer sees the entire site corpus; restricted docs match any role in the user's role list. This is explicitly not ERPNext permission parity (`rag/acl.py:1-20`). It is a reasonable MVP but not the target (`ARCHITECTURE.md` R13/R18).

#### RAG-09 — BM25 pre-filter can starve allowed candidates (V, LOW/MEDIUM)

`keyword_index.search()` ranks all chunks, then `retrieve()` filters by ACL (`rag/retriever.py:256-265`). If many top BM25 hits are disallowed for this user, the allowed subset in the fixed top-`pool` window is smaller than intended. This is not a leak, but it reduces lexical recall for restricted users. An ACL-filtered lexical index (or a larger candidate window) would fix it.

## Comparison with modern practice

| Practice | NexMate | Gap |
|---|---|---|
| Hybrid dense + BM25 | Yes | None |
| RRF fusion | Yes, weighted | Weights hand-tuned on small set |
| Cross-encoder rerank | No | RAG-02 |
| Contextual chunk enrichment | No | Could improve ambiguous chunks |
| Parent/child retrieval | No | RAG-03 |
| Query rewriting | Condensation for follow-ups only | No HyDE/expansion; appropriate for cost |
| Metadata/ACL prefilter | Yes, coarse | RAG-08 |
| Held-out retrieval evaluation | No | RAG-04 |
| Token budget | History only | RAG-06 |

## Recommendations (R, not authorized)

1. **Fix RAG-01 first.** It is a small, testable correctness fix with a clear regression test.
2. **Build a held-out retrieval set** with gold pages, then measure Recall@k (candidate stage) and nDCG@10 (final ranking). Do not add a reranker before this exists.
3. **Add a token budget and an embedding cache.**
4. **Evaluate parent-document retrieval** for long pages before adding a reranker; it may solve RAG-03 at lower latency.
5. **Do not add HyDE or query expansion by default**; it adds a model call to every query and the condensation path already covers follow-ups. Test it only for vague queries.
6. **Keep confidence separate from retrieval score semantics.** If a reranker is added, recalibrate thresholds and record the new distribution.

## Evidence limits

- No retrieval was executed for this audit: no Chroma index, no embedding model, no `.venv`.
- All quality statements are code/architecture analysis plus external evidence, not measured NexMate results.
- The 2026-08-24 RAGAS and routing results are historical reported evidence, not reruns.
