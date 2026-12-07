## ADDED Requirements

### Requirement: LanceDB generation storage with fingerprint guard

The serving store SHALL be LanceDB at `data/lancedb_db`. Every rebuild SHALL write a new generation table and never overwrite the active generation. A generation SHALL publish only after its row counts, metadata completeness and embedding fingerprint (`model`, `revision`, `dimensions`, `metric`) verify against the live configuration, and the active pointer swap SHALL be atomic. A prior generation SHALL remain available for rollback.

#### Scenario: mismatched embedding refuses to serve

- **WHEN** a generation was built with a different embedding model or dimension than the configured one
- **THEN** loading it fails loudly and it is not served

#### Scenario: failed publication leaves the active generation untouched

- **WHEN** verification of a staged generation fails
- **THEN** the active pointer still names the previous generation

#### Scenario: rollback restores the parent generation

- **WHEN** the operator rolls back one step
- **THEN** the parent generation becomes active again

### Requirement: Hybrid retrieval with rank fusion and reranking

Retrieval SHALL combine a metadata-filtered LanceDB vector pool (top-30), a BM25 lexical pool, and weighted Reciprocal Rank Fusion into a top-30 candidate list, then rerank with `Qwen/Qwen3-Reranker-0.6B` on CUDA fp16 down to the configured top-k (default 4). The flow SHALL NOT replace these signals with a single-signal retriever.

#### Scenario: exact-term page surfaces

- **WHEN** a query contains a hook name that appears on one page whose embedding similarity is mediocre
- **THEN** the BM25 pool brings it into the fused top-30 and the reranker can place it in the final top-4

#### Scenario: reranker orders the fused pool

- **WHEN** the fused candidate list is reranked
- **THEN** the final context is ordered by the Qwen3 reranker score, and the scores are recorded in the trace

### Requirement: Authorization filtering before candidate selection

Scope predicates SHALL be applied inside every vector pool query and to every lexical candidate BEFORE fusion. Denied content SHALL never enter a candidate list, a cache, a citation or model input. Chunks with missing or invalid access metadata SHALL never match (fail closed).

#### Scenario: denied chunk never retrieved

- **WHEN** a query runs under a scope that denies a chunk's site or role
- **THEN** that chunk is absent from vector pools, BM25 candidates and the final context

#### Scenario: missing metadata fails closed

- **WHEN** a chunk has no valid `site`/`visibility` metadata
- **THEN** it is never returned for any scope

### Requirement: Explicit, calibrated confidence decision

The confidence classifier SHALL use an explicitly recorded signal (reranker score after reranking, or cosine score) with thresholds calibrated on should-answer versus should-refuse items. The decision and its calibration evidence SHALL be recorded, and threshold changes SHALL require an updated calibration record so they cannot drift silently.

#### Scenario: fabricated feature refused

- **WHEN** a question names a feature that exists nowhere in the corpus
- **THEN** the classifier returns `no_match`, no generation call is made, and no sources are shown

#### Scenario: threshold change is documented

- **WHEN** a confidence threshold changes
- **THEN** the calibration record in the phase evidence changes with it

### Requirement: Per-query tracing

Every query SHALL be traceable with its retrieved chunks, vector scores, BM25 scores, reranker scores, confidence band and latency, so failures can be diagnosed without archaeology.

#### Scenario: trace explains a refusal

- **WHEN** a query is refused for low confidence
- **THEN** its trace shows the candidate chunks, their scores and the band that caused the refusal

### Requirement: Metadata indexes for filtered search

LanceDB metadata indexes SHALL exist on `site`, `audience`, `erpnext_version` and `visibility`, and filtered queries SHALL use them as the corpus grows.

#### Scenario: version filter stays fast

- **WHEN** the generation holds the full v16 corpus
- **THEN** a query filtered on `erpnext_version = "16"` completes within the measured latency budget recorded in evidence
