## ADDED Requirements

### Requirement: Version-pinned v16 baseline corpus

The ingestion pipeline SHALL ship only official ERPNext v16 and Frappe v16
documentation by default. Versioned subtrees (`/erpnext/v<digits>/...`,
`/framework/v<digits>/...`) SHALL be excluded at load time, every row SHALL
carry an `erpnext_version` value, and retrieval SHALL apply a strict
`erpnext_version = "16"` filter unless an administrator explicitly adds
another version.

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
