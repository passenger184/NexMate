## MODIFIED Requirements

### Requirement: Correlated lifecycle audit
The system SHALL record a durable audit trail covering AI requests, permitted retrieval provenance, ERPNext business-data reads, tool calls, business-write proposal creation, approval/edit/rejection, expiry, permission and Permission Level rechecks, execution attempts, successes, denials, failures, uncertain outcomes, and security events. Each record SHALL be linked by authenticated actor, site, conversation identifier where applicable, and correlation/request/action identifiers. The trail SHALL account for failed and denied actions as well as successes, and for audit-persistence failures themselves. Audit records SHALL include the exact immutable proposal target and payload or diff reference, the approver, the decision and bounded reason, the approval snapshot hash, the permission recheck result, the result DocType, docname, `docstatus` and `modified`, and the execution outcome.

Every ERPNext business-data read SHALL produce exactly one dedicated ERPNext read audit event, whether it succeeded or was denied, and that action SHALL be distinct from the generic knowledge-retrieval action so record access is never conflated with corpus retrieval in the ledger. Read events SHALL record actor, site, timestamp, operation, DocType, a bounded target document or query identifier, outcome, and correlation identifier, and SHALL distinguish not-found, permission-denied, invalid-request, and success outcomes internally. Read events SHALL carry metadata only and SHALL NOT contain raw ERPNext rows, raw database results, full request payloads, document bodies, field values, filter values, or secrets. Audit persistence is mandatory for reads: if the audit record for a read cannot be written, the read SHALL be denied and no authorized data SHALL be returned, and the failure SHALL be surfaced rather than converted into a successful data response. Where the audit record definition does not yet provide a dedicated ERPNext read action or the required read outcomes, adding them SHALL be performed as an explicit schema change with its migration task recorded, rather than by silently reusing unrelated existing audit vocabulary.

For a business write, audit persistence SHALL be fail-closed. A proposal creation, decision, execution attempt, denial, failure, or result whose required audit record cannot be persisted SHALL NOT be reported as a clean success. Where the write and its audit record share the Frappe transaction, an audit failure SHALL roll the write back; where the write outcome is already fixed, the proposal SHALL enter `audit_pending` and the failure and recovery status SHALL be surfaced. Production SHALL NOT silently fall back to a local audit file and SHALL NOT swallow an audit exception. Audit failure SHALL NEVER be represented as a successful write.

#### Scenario: Full lifecycle traceable
- **WHEN** an observer queries the ledger for a correlation identifier that touched a business write
- **THEN** the ledger returns the linked AI request, conversation, tool proposal, approval/edit/rejection, recheck, execution attempt, result document and version, and final outcome, each with actor/site/timestamp, with no missing success or failure leg

#### Scenario: Denied attempt audited
- **WHEN** a tool execution is denied for insufficient permission, Permission Level, stale target, conflicting lock, expiry, or policy
- **THEN** the denial is recorded with the same actor/site/correlation/conversation linkage as a successful execution, distinguished as denied

#### Scenario: Audit persistence failure surfaced
- **WHEN** a business write, approval, or execution succeeds but the audit record cannot be persisted durably
- **THEN** the system surfaces the audit-persistence failure, does not claim a complete atomic transaction, and records recovery status once restored

#### Scenario: Successful business read audited
- **WHEN** an authorized ERPNext business read succeeds
- **THEN** exactly one dedicated ERPNext read event is recorded with actor, site, timestamp, operation, DocType, bounded target, success outcome, and correlation

#### Scenario: Denied business read audited distinctly
- **WHEN** a business read is refused for permission, not-found, or invalid request
- **THEN** a dedicated ERPNext read event with the matching internal outcome is recorded under the same actor/site/correlation linkage

#### Scenario: Read events separable from retrieval events
- **WHEN** a correlation includes both an ERPNext business read and a knowledge retrieval
- **THEN** the ledger shows them as separate action types and does not conflate record access with corpus retrieval

#### Scenario: Read audit excludes business content
- **WHEN** a read event is inspected
- **THEN** it carries no document body, field value, filter value, or credential, only bounded metadata

#### Scenario: Read denied when audit cannot be written
- **WHEN** the audit write accompanying a business read fails
- **THEN** no authorized ERPNext data is returned and the audit-persistence failure is surfaced

#### Scenario: Write audit carries the approval snapshot binding
- **WHEN** a business-write execution event is inspected
- **THEN** it records the proposal identifier, `approval_snapshot_hash`, action, DocType, docname, decision and bounded reason, permission recheck outcome, and result docname/`docstatus`/`modified`

#### Scenario: Write audit failure is not success
- **WHEN** a business write's required audit record cannot be persisted
- **THEN** the write is not reported as a clean success, the failure is surfaced, and no silent local-file fallback occurs in production

### Requirement: Redaction, access, retention, and tamper resistance
Audit storage SHALL enforce redaction of sensitive fields, role/policy-based access control, tamper-resistance, retention and archival policy, and restore objectives. Complete lifecycle audit SHALL NOT mean retention of every raw prompt or raw result; content SHALL be minimized and redacted per policy. Secrets and credentials SHALL be excluded from audit records regardless of ordinary content approval.

`NexMate Audit Entry` SHALL be append-only through the Frappe ORM: its controller SHALL reject every update and every deletion. `NexMate Tool Proposal` SHALL reject deletion, and SHALL allow only Frappe-owned lifecycle state transitions: a direct edit of its target, payload, approval snapshot, decision, or terminal outcome SHALL be rejected. The only post-terminal proposal mutation permitted SHALL be the `audit_pending` repair transition updating status and repair metadata, never the business fields. Immutability SHALL be enforced in the DocType controllers, not only in `hooks.py`, UI restrictions, or client behaviour.

Retention in Phase 1 SHALL be **archive-only**: an expired slice is archived to non-API-accessible storage and the row remains. Authenticated in-place deletion/pruning SHALL require a separately approved change that adds a privileged, audited maintenance path; until then no ORM deletion is permitted, so append-only and retention are not in conflict. The residual limitation that direct database writes, `frappe.db.delete`/`set_value`, or a privileged raw SQL connection can bypass Python controllers SHALL be recorded explicitly; a database trigger or constraint requires a separate approved decision and SHALL NOT be claimed as delivered.

#### Scenario: Redacted content
- **WHEN** an audit record containing a prompt with a contained secret is inspected
- **THEN** the secret field is redacted while actor/site/action/outcome metadata remains queryable

#### Scenario: Access restricted
- **WHEN** a user without audit-read permission queries the ledger
- **THEN** the request is refused without leaking audit content

#### Scenario: Retention and deletion honored
- **WHEN** retention policy requires expiry of an audit slice
- **THEN** the slice is archived per policy to non-API-accessible storage, the original row is retained in Phase 1, and in-place authenticated deletion remains unavailable until a separately approved privileged prune path exists

#### Scenario: Audit row cannot be edited or deleted through the ORM
- **WHEN** a caller attempts to update or delete an existing `NexMate Audit Entry`
- **THEN** the controller refuses the mutation and the existing record remains unchanged

#### Scenario: Proposal terminal state cannot be rewritten
- **WHEN** a caller attempts to edit a terminal proposal's target, payload, snapshot, decision, or result through the ORM
- **THEN** the controller refuses the mutation and the original record remains unchanged

#### Scenario: Audit-pending repair is limited to status and repair metadata
- **WHEN** a proposal in `audit_pending` is repaired
- **THEN** only its status and repair metadata change and its business fields remain immutable

#### Scenario: Direct database bypass is recorded as residual risk
- **WHEN** immutability is assessed without a database trigger or constraint
- **THEN** the assessment records that direct database writes and raw deletes can bypass Python controllers rather than claiming complete tamper resistance
