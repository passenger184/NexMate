## ADDED Requirements

### Requirement: Knowledge Source registry

Every document, repository or documentation collection SHALL be registered as a Knowledge Source in the `NexMate Knowledge Document` Frappe DocType, which SHALL be implemented in the existing `frappe_app` (not a separate app or service), with `title`, `doc_id`, `source`, `audience`, `version`, `chunks`, `hash` (sha256), `status` (`active` | `superseded` | `failed` | `deleted`), `uploaded_by` and `updated`.

#### Scenario: ingestion registers the source

- **WHEN** a document is ingested
- **THEN** exactly one registry row exists for its `doc_id` with its sha256, chunk count and `active` status

#### Scenario: incremental update supersedes the old version

- **WHEN** a changed document is re-indexed
- **THEN** its registry row's version and hash are updated and no duplicate row is created

#### Scenario: failed job is visible

- **WHEN** chunking or embedding fails for a source
- **THEN** its registry row is `failed` and the failure is listed on the dashboard

### Requirement: Knowledge dashboard

The dashboard SHALL show KPIs (sources, chunks, failed jobs), real-time
background chunking progress and per-source actions: view chunks, re-index,
deactivate and delete.

#### Scenario: KPIs reflect the registry

- **WHEN** a source is added or deleted
- **THEN** the sources/chunks KPIs reflect the change from the registry

#### Scenario: delete action reaches storage

- **WHEN** an operator confirms Delete source
- **THEN** the registry action deletes every chunk for that `doc_id` in LanceDB and marks the record deleted

#### Scenario: progress is visible during chunking

- **WHEN** a large source is being chunked in the background
- **THEN** the dashboard shows its progress without blocking other sources

### Requirement: Separate company and personal ingestion

A user-supplied attachment SHALL be ingested only into the scope the user chose: company knowledge (the company generation table, with a registry row) or personal conversation knowledge (the ephemeral per-session table). Personal content SHALL never be written to the company table.

#### Scenario: personal choice keeps content out of company

- **WHEN** a user indexes an attachment as Personal
- **THEN** no row for it exists in the company table and no registry row is created for company knowledge

#### Scenario: company choice registers the source

- **WHEN** a user indexes a document as Company
- **THEN** it lands in the company generation with a registry row bound to its site

### Requirement: Post-install onboarding

After installation the UI SHALL prompt the user/company to index their codebase by GitHub URL or local source directory into company knowledge, with dashboard progress.

#### Scenario: onboarding prompt appears

- **WHEN** a fresh install has no company knowledge sources
- **THEN** the dashboard offers the GitHub-URL / local-directory indexing prompt

#### Scenario: onboarding indexing reports progress

- **WHEN** the user starts an onboarding index
- **THEN** the dashboard shows its background progress and final status
