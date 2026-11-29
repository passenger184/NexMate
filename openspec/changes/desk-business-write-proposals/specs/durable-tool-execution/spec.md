## MODIFIED Requirements

### Requirement: Durable proposal lifecycle with immutable payload
Frappe SHALL own the durable tool proposal lifecycle end-to-end. For every business write and code edit, Frappe SHALL create a persistent, actor/site-bound proposal recording the exact immutable operation, normalized target, action, payload or diff, reason, expiry, concurrency preconditions, and correlation identifier. A business-write proposal SHALL additionally record `proposal_schema_version`, `policy_version`, `policy_snapshot_hash`, `conversation_id`, the exact `doctype`/`docname`, canonical `field_payload`, `field_diff`, bounded `validation_summary`, `permission_summary`, `expected_modified`, `expected_docstatus`, `idempotency_key`, `idempotency_scope`, `target_lock_key`, and an `approval_snapshot_hash`, and SHALL bind the exact canonical payload and target through a full-payload SHA256 hash.

The proposal SHALL be visible for explicit human approval or rejection, and Frappe SHALL persist that decision durably. A changed payload, target, action, reason, expected target version, or policy snapshot SHALL require a new proposal and a new approval. The proposal record SHALL be immutable after creation except for lifecycle state transitions performed by Frappe; terminal records SHALL remain immutable, and the only post-terminal mutation permitted is the `audit_pending` repair state machine updating status and repair metadata. That repair transition SHALL NOT rewrite the payload, target, approval snapshot, decision, or result.

#### Scenario: Exact payload required for approval
- **WHEN** a user reviews a business-write or code-edit proposal
- **THEN** the presented preview contains, for a business write, the exact immutable DocType/docname, canonical field payload and field diff; for a code edit, the exact immutable unified diff; plus the target and reason that will be executed, and any change creates a new proposal requiring new approval

#### Scenario: Approval and rejection are durable
- **WHEN** an authorized actor approves or rejects a proposal
- **THEN** Frappe persists the decision durably with actor/site/timestamp, and the proposal cannot be executed without that persisted approval

#### Scenario: Expiry and revocation enforced
- **WHEN** a proposal exceeds its expiry or its authorization is revoked
- **THEN** subsequent execution is refused even with a prior approval, and the expiry/revocation is persisted

#### Scenario: Audit-pending repair cannot rewrite business fields
- **WHEN** an `audit_pending` proposal is repaired
- **THEN** only status and repair metadata change, and the payload, target, snapshot, decision and result remain untouched

#### Scenario: Exact target and canonical payload recorded
- **WHEN** a business-write proposal is created
- **THEN** it records the exact DocType, docname or create intent, action, canonical field payload, field diff, expected `modified`/`docstatus`, policy/schema versions and expiry, bound by the payload hash and approval-snapshot hash

#### Scenario: Changed target or policy requires new approval
- **WHEN** the DocType, docname, action, fields, expected version, reason or policy snapshot differs from the approved snapshot
- **THEN** the old approval is invalid and a new proposal with a new hash and new approval is required

#### Scenario: Legacy M5 proposal is not silently executable
- **WHEN** a proposal created before the normalized draft-only contract is inspected
- **THEN** it is marked non-executable/expired with its original history retained, and it cannot enter the new execution path

#### Scenario: Edit cannot mutate an approved payload
- **WHEN** an owner chooses `edit` on a pending or approved proposal
- **THEN** the existing proposal is superseded unchanged and a new proposal with a new hash and new approval is required

### Requirement: Authorization recheck and concurrency control at execution
Frappe SHALL recheck the actor/site permission, the exact target DocType and document permission, field-level Permission Levels, target state, approval validity, policy, snapshot hash, and expiry immediately before execution, after expiry/revocation checks. Frappe SHALL serialize or reject conflicting concurrent operations on the same target rather than silently overwriting. Frappe SHALL enforce idempotency and retry semantics and SHALL NOT blindly replay a write whose upstream outcome is uncertain; uncertain outcomes SHALL be reconciled explicitly and recorded.

For a business write, Frappe SHALL enforce a unique `(site, actor, idempotency_key)` scope and a single active target lock per `(site, target DocType, target docname)`. Same key with the same canonical payload SHALL return the existing proposal or result; same key with a different payload, target, or action SHALL fail `conflicting`. Approval and execution SHALL use atomic compare-and-set or row locking so replay, double-click, and concurrent attempts cannot execute twice. A target whose `modified` or `docstatus` differs from the approved expected values SHALL be refused as stale rather than overwritten.

#### Scenario: Permission recheck before execution
- **WHEN** permissions have narrowed between approval and execution attempt
- **THEN** execution is refused and the denial is audited, even though a prior approval exists

#### Scenario: Concurrent conflicting operations serialized
- **WHEN** two approved proposals target the same document or file concurrently
- **THEN** only one executes or the later is rejected as conflicting, with no silent overwrite and with both outcomes correlated

#### Scenario: Uncertain outcome not blindly replayed
- **WHEN** an execution times out with unknown upstream outcome
- **THEN** Frappe does not automatically retry the same write; it reconciles the upstream state and records the uncertain outcome before any further action

#### Scenario: Field-level permission recheck
- **WHEN** a proposed field has a Permission Level above zero and the session user lacks write access at that level at execution time
- **THEN** execution is refused with an explicit permission-level denial and the field is never silently reset or partially written

#### Scenario: Stale target refuses
- **WHEN** the target `modified` or `docstatus` differs from the values bound at approval
- **THEN** execution is refused as stale and the newer document is not overwritten

#### Scenario: Idempotent retry
- **WHEN** the same actor retries the same idempotency key and the exact canonical payload
- **THEN** the existing proposal or result is returned or reconciled and no second target write occurs

#### Scenario: Same key with a different payload conflicts
- **WHEN** the same idempotency key is reused with a different payload, target, or action
- **THEN** the request fails `conflicting` and no write occurs
