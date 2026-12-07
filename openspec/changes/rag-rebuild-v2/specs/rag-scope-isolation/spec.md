## ADDED Requirements

### Requirement: Independent company and personal scopes

Ingestion and retrieval SHALL be independent for Company Knowledge and
Personal Conversation Knowledge. Company rows SHALL live in the company
generation table with `visibility = "company"`; personal rows SHALL live in an
ephemeral per-chat table named by `session_id` with `visibility = "personal"`.
Personal files SHALL never be written to the company table.

#### Scenario: scopes do not mix at write time

- **WHEN** a personal attachment is ingested
- **THEN** zero rows for it exist in the company table

#### Scenario: scopes do not mix at read time

- **WHEN** a company query runs
- **THEN** no personal table is queried and no personal chunk is returned

### Requirement: Personal session isolation and TTL

Every personal query SHALL filter strictly on the caller's `session_id`. The
per-session table SHALL be deleted after the chat (TTL). No other user or
employee SHALL be able to retrieve a personal chunk, even with knowledge of its content.

#### Scenario: other session cannot read

- **WHEN** session B queries text that exists only in session A's personal table
- **THEN** session B retrieves nothing from it

#### Scenario: TTL deletion

- **WHEN** a chat's TTL expires
- **THEN** its personal table is deleted and no query can read it

#### Scenario: no cross-user retrieval

- **WHEN** another user runs a personal query with the same words
- **THEN** they retrieve none of the first user's chunks

### Requirement: Company permission enforcement at query time

Company retrieval SHALL enforce site/company permissions before candidate
selection, so content from another site or outside the user's role scope can
never be retrieved or cited.

#### Scenario: cross-site leak refused

- **WHEN** a user of site A queries content indexed for site B
- **THEN** no site-B chunk appears in candidates or context

#### Scenario: role-restricted content denied

- **WHEN** a user lacks a role required by a restricted chunk
- **THEN** that chunk is not returned

### Requirement: Visibility leak probes

The evaluation set SHALL include cross-site and personal-visibility leak probes, and the holdout gate SHALL require zero leaks.

#### Scenario: leak probe fails the gate

- **WHEN** any probe retrieves content across sites or sessions
- **THEN** the safety gate fails and the configuration is rejected
