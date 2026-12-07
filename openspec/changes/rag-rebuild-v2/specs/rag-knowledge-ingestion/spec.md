## ADDED Requirements

### Requirement: Multi-format extraction with compared tooling

PDFs, Word documents, Markdown and code SHALL extract cleanly into text. Before an extraction stack is installed, Docling SHALL be evaluated against unstructured + pypdf on this corpus and the better fit documented with the reason; Tesseract OCR SHALL handle scanned PDFs.

#### Scenario: scanned PDF text recovered

- **WHEN** a scanned PDF page has no text layer
- **THEN** OCR extracts its text and the chunk records its page source

#### Scenario: extraction choice documented

- **WHEN** the extraction stack is selected
- **THEN** the comparison of Docling versus unstructured + pypdf on this corpus and the reason for the choice are recorded in the phase evidence

#### Scenario: Word and code extract

- **WHEN** a Word document and a Python source file are ingested
- **THEN** both produce clean text chunks with their source metadata

### Requirement: Corpus hygiene before embedding

Inline base64 screenshot data-URIs SHALL be stripped, chunks shorter than 50 characters SHALL be dropped as junk stubs, and duplicate canonical URLs SHALL be embedded once.

#### Scenario: base64 screenshot does not become a chunk

- **WHEN** a cached page embeds a multi-KB base64 image
- **THEN** the image payload is replaced and no gibberish chunk is embedded

#### Scenario: junk stub dropped

- **WHEN** a heading fragment yields a chunk under 50 characters
- **THEN** it is dropped and can never surface as a citation

### Requirement: Built-in NexMate documentation

The baseline corpus SHALL include NexMate's own documentation: user docs, installation/configuration, architecture, troubleshooting, feature guides and supported integrations/APIs, tagged as company knowledge for the owning site. The built-in source set is explicit: every `*.md` at the repository root (`PROJECT.md`, `ARCHITECTURE.md`, `SECURITY.md`, `DEVELOPMENT.md`, `EVALUATION.md`, ...), `docs/**/*.md` and `progress/**/*.md`, ingested as `source_type = "company_doc"` with `visibility = "company"` and the owning site.

#### Scenario: NexMate docs indexed

- **WHEN** a fresh install indexes its built-in documentation
- **THEN** questions about installing, configuring and troubleshooting NexMate retrieve those pages with company visibility and the owning site.

#### Scenario: repo product docs are retrievable

- **WHEN** the golden set asks about a documented product rule (for example the service key requirements in `DEVELOPMENT.md` or the cloud egress policy in `SECURITY.md`)
- **THEN** the corresponding repository markdown chunk is in the company generation with its `url_or_path`.

### Requirement: Version-pinned v16 baseline corpus

The ingestion pipeline SHALL ship only official ERPNext v16 and Frappe v16
documentation by default, drawn from the official doc spaces `/erpnext/`,
`/framework/` and `/hr/` (Frappe HR v16). Versioned subtrees
(`/erpnext/v<digits>/...`, `/framework/v<digits>/...`, `/hr/v<digits>/...`)
SHALL be excluded at load time, every row SHALL carry an `erpnext_version`
value, and retrieval SHALL apply a strict `erpnext_version = "16"` filter
unless an administrator explicitly adds another version.

#### Scenario: v13 page never enters the baseline

- **WHEN** the raw-doc cache contains a page under `/erpnext/v13/`
- **THEN** the loader skips it, no chunk with that URL exists in the generation, and no query can retrieve it

#### Scenario: older version retrievable only after explicit admin addition

- **WHEN** an administrator has not added v15 content and a query matches a v15-only topic
- **THEN** the strict v16 filter returns no v15 chunk

### Requirement: Structure-preserving chunking

Documents SHALL be chunked heading-aware and code-fence-aware; tables and
fenced code blocks SHALL remain atomic; oversized sections SHALL be re-split
within the ~400–600 token budget with 50-token overlap; and `section` SHALL
carry the full `H1 > H2 > H3` breadcrumb, prepended to the embedded chunk text.
Code SHALL be chunked at symbol boundaries (100–400 tokens), with classes
split per method rather than arbitrary slices, capturing file, symbol and
language metadata.

#### Scenario: table not split across chunks

- **WHEN** a markdown section contains a table longer than the token cap
- **THEN** the table appears whole in exactly one chunk

#### Scenario: fenced code block not split

- **WHEN** a fenced code block exceeds the token cap
- **THEN** the block is emitted atomically in one chunk

#### Scenario: section breadcrumb preserved

- **WHEN** a chunk comes from a `## Setup` subsection under `# Stock` and `### Steps`
- **THEN** its `section` is `Stock > Setup > Steps` and that breadcrumb prefixes the chunk text

#### Scenario: class split at methods

- **WHEN** a Python class exceeds the code chunk budget
- **THEN** it is split at method boundaries with `Class.method` symbol metadata, never mid-method

### Requirement: Balanced chunk sizes

Chunk sizes SHALL be balanced across the corpus: no fragmentation into stubs and no bloated chunks past the configured token cap. The phase evidence SHALL report the chunk-size distribution (min/median/max and the share above the cap).

#### Scenario: no chunk exceeds the cap after splitting

- **WHEN** a corpus is chunked
- **THEN** every emitted chunk is at or under the configured token ceiling except atomic tables or fences, which are reported explicitly

#### Scenario: fragmented stubs rejected

- **WHEN** a section would produce many sub-50-character fragments
- **THEN** those fragments are dropped or merged rather than indexed as separate chunks

### Requirement: Fail-loud empty chunk checks and raw-doc ingestion

Ingestion SHALL read the cached raw documents as its source. A source document that yields no chunks SHALL be reported by id with its reason and excluded from the generation; a corpus that yields zero chunks SHALL fail loudly and publish nothing. An empty or silently-partial generation is never written.

#### Scenario: empty corpus fails

- **WHEN** the loader produces zero chunks
- **THEN** ingestion raises an error and no generation is published

#### Scenario: empty document reported, not silent

- **WHEN** a cached page is front-matter only or yields only sub-threshold stubs
- **THEN** it is listed by id with the reason in the build output and excluded from the generation

#### Scenario: empty-text node dropped loudly

- **WHEN** a node has empty text
- **THEN** it is dropped with a reported count, never silently skipped

### Requirement: Complete chunk metadata contract

Every stored row SHALL carry `doc_id`, `document_id`, `ref_doc_id`,
`section`, `site`, `source_type`, `title`, `updated`, `url_or_path`,
`visibility`, `audience`, `erpnext_version` and `hash`, in addition to its
`vector` and `text`. `source_type` SHALL be one of `erpnext_docs`,
`framework_docs`, `company_doc`, `code`, `forum_qa`, `resolved_issue`,
`memory`. A chunk missing required metadata SHALL fail the build loudly.

#### Scenario: missing metadata fails the build

- **WHEN** a chunk lacks `doc_id` or `audience`
- **THEN** ingestion raises an error naming the offending document instead of storing the chunk

#### Scenario: every chunk traces to its source

- **WHEN** any chunk is read back from the generation
- **THEN** it resolves to a `doc_id`, section breadcrumb, `url_or_path`, `audience` and `erpnext_version`

### Requirement: Hash and canonical-URL deduplication

Documents SHALL be deduplicated by canonical URL and by sha256 content hash
before embedding. Re-ingesting unchanged content SHALL add no duplicate
chunks.

#### Scenario: duplicate alias pages collapse

- **WHEN** two cached paths serve the same canonical page
- **THEN** only one copy of its chunks is embedded

#### Scenario: unchanged document skipped

- **WHEN** a document's sha256 matches the registry's stored hash
- **THEN** re-ingestion skips it and writes no new chunks

### Requirement: Incremental re-index by doc_id

When a document changes, ingestion SHALL delete all previous chunks for its
`doc_id` and insert the new chunks, producing no duplicate or orphaned
generations.

#### Scenario: modified document replaced

- **WHEN** a registered document changes and is re-indexed
- **THEN** the old chunks for its `doc_id` are deleted and exactly the new chunk set is present

### Requirement: Source deletion removes every chunk

Deleting a knowledge source SHALL delete 100% of its chunks by `doc_id` from
the serving table and mark the registry record deleted.

#### Scenario: delete leaves no residue

- **WHEN** a source with N chunks is deleted
- **THEN** a query for its `doc_id` returns zero rows and the registry record is marked deleted
