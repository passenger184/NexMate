# durable-tool-execution Specification

## Purpose
Durable, Frappe-owned tool execution with immutable human-approved proposals, rechecked permissions, and a separate confined executor, so business writes and code edits are provably authorized, concurrency-safe, and recoverable.

## Requirements

### Requirement: Durable proposal lifecycle with immutable payload
Frappe SHALL own the durable tool proposal lifecycle end-to-end. For every business write and code edit, Frappe SHALL create a persistent, actor/site-bound proposal recording the exact immutable operation, payload or diff, target, reason, expiry, concurrency preconditions, and correlation identifier. The proposal SHALL be visible for explicit human approval or rejection, and Frappe SHALL persist that decision durably. A changed payload, target, or reason SHALL require a new proposal and a new approval. The proposal record SHALL be immutable after creation except for lifecycle state transitions performed by Frappe.

#### Scenario: Exact payload required for approval
- **WHEN** a user reviews a business-write or code-edit proposal
- **THEN** the presented preview contains the exact immutable HTTP method/URL/body or unified diff, target, and reason that will be executed, and any change creates a new proposal requiring new approval

#### Scenario: Approval and rejection are durable
- **WHEN** an authorized actor approves or rejects a proposal
- **THEN** Frappe persists the decision durably with actor/site/timestamp, and the proposal cannot be executed without that persisted approval

#### Scenario: Expiry and revocation enforced
- **WHEN** a proposal exceeds its expiry or its authorization is revoked
- **THEN** subsequent execution is refused even with a prior approval, and the expiry/revocation is persisted

### Requirement: Authorization recheck and concurrency control at execution
Frappe SHALL recheck the actor/site permission, target state, approval validity, and policy immediately before execution, after expiry/revocation checks. Frappe SHALL serialize or reject conflicting concurrent operations on the same target rather than silently overwriting. Frappe SHALL enforce idempotency and retry semantics and SHALL NOT blindly replay a write whose upstream outcome is uncertain; uncertain outcomes SHALL be reconciled explicitly and recorded.

#### Scenario: Permission recheck before execution
- **WHEN** permissions have narrowed between approval and execution attempt
- **THEN** execution is refused and the denial is audited, even though a prior approval exists

#### Scenario: Concurrent conflicting operations serialized
- **WHEN** two approved proposals target the same document or file concurrently
- **THEN** only one executes or the later is rejected as conflicting, with no silent overwrite and with both outcomes correlated

#### Scenario: Uncertain outcome not blindly replayed
- **WHEN** an execution times out with unknown upstream outcome
- **THEN** Frappe does not automatically retry the same write; it reconciles the upstream state and records the uncertain outcome before any further action

### Requirement: Separate confined code executor
Code/Git execution SHALL be performed by a separate confined executor under Frappe authorization, not by inference. The executor SHALL enforce project-root containment, tracked-not-ignored file checks, clean-tree gating per edit, per-edit confirmed atomic-commit, and shall not acquire ambient write authority. Inference SHALL NOT gain code-write capability and SHALL request tools only through Frappe authorization.

#### Scenario: Executor enforces edit gates
- **WHEN** a code-edit proposal reaches execution
- **THEN** the confined executor verifies project-root containment, that the target is tracked and not ignored, that the working tree is clean, and that the diff matches the approved immutable payload before writing and committing as one atomic commit

#### Scenario: Inference cannot bypass executor
- **WHEN** inference requests a code write directly
- **THEN** the request is refused unless it arrives as a Frappe-authorized, approved durable proposal executed by the confined executor

### Requirement: Read operations are authorized, bounded, and not approval-gated
The explicit tool contract set SHALL describe the ERPNext business-read operation as a read with a declared permission requirement, bounded inputs, bounded outputs, typed errors, a timeout, provenance, and an audit event. A business read SHALL NOT require a durable human-approved proposal, SHALL NOT create or execute one, and SHALL NOT share the write approval lifecycle; approval gating SHALL remain exclusive to side-effecting operations. The read contract's permission requirement SHALL be declared rather than absent, and its authorization SHALL be enforced by the Frappe-native boundary against the live session user. The read contract's bounded inputs SHALL cover operation, DocType, document name, explicit fields, bounded filters, and a maximum list size. The adapter-level maximum list size SHALL be stricter than the general contract maximum and SHALL be recorded as an intentional read-adapter bound, without silently changing unrelated contracts or their existing maxima. Existing write and code-edit contract requirements SHALL be unchanged by this addition.

#### Scenario: Read is not approval-gated
- **WHEN** an authorized ERPNext business read is performed
- **THEN** it succeeds without a durable proposal, approval, or execution record, and no proposal is created for it

#### Scenario: Read contract declares a permission requirement
- **WHEN** the read contract is inspected
- **THEN** it declares a permission requirement rather than declaring no permission, and enforcement occurs against the live session user before data is returned

#### Scenario: Read bounded inputs enforced
- **WHEN** a read request exceeds the declared bounded inputs for operation, DocType, name, fields, filters, or list size
- **THEN** it is rejected before any data access

#### Scenario: Adapter list bound is stricter than the general contract bound
- **WHEN** the adapter-level maximum list size and the general contract maximum are compared
- **THEN** the adapter bound is the stricter of the two and is documented, and no unrelated contract maximum is altered

#### Scenario: Write contracts unchanged
- **WHEN** the write and code-edit contracts are inspected after this change
- **THEN** their approval, permission-recheck, and execution requirements are unchanged

### Requirement: Metadata reads are not business reads and are capability-gated

A DocType metadata operation SHALL be classified as a metadata operation, not a
business read. It SHALL NOT be described by, or consume, the business-read
contract: it SHALL NOT return business record data, SHALL NOT be counted against
the business read's field, row or size bounds, and SHALL NOT share the business
read's authorization surface, because a DocType definition contains no business
record values. Metadata SHALL be gated by the authenticated user's NexMate
capability and by the site's administrator-controlled metadata access policy, both
of which SHALL be evaluated in the Frappe control plane against the live session
user, and SHALL NOT require, create or execute a durable proposal. A metadata
request SHALL NOT be permitted on any path that has not established an
authenticated Frappe session, and a denied metadata request SHALL NOT disclose
whether the DocType exists.

The authorized-context round trip MAY be shared between a business read and a
metadata request, and both SHALL share the same bounded round budget. Sharing the
transport does not merge the two contracts: a metadata result SHALL satisfy its
own declared shape and bounds, and a metadata request SHALL NOT be evaluated by
the business-read request validation, whose supported operation set deliberately
excludes metadata operations.

The existing business-read requirements remain unchanged by this addition,
including that a business read SHALL NOT require a durable proposal and SHALL be
authorized by the Frappe-native boundary against the live session user.

#### Scenario: Metadata is not a business read
- **WHEN** a DocType metadata operation is performed
- **THEN** it is not treated as a business read, returns no business record values, and shares no authorization surface or field, row and size bounds with business-record reads

#### Scenario: Metadata requires no proposal
- **WHEN** a permitted metadata request is served
- **THEN** it proceeds without a durable proposal, creates no proposal and no execution record, and does not enter the write approval lifecycle

#### Scenario: Metadata is capability-gated in the control plane
- **WHEN** a metadata request is made
- **THEN** the control plane checks the live session user's capability first and refuses the request without retrieving metadata when the capability is absent

#### Scenario: Metadata is policy-gated after capability
- **WHEN** a metadata request is made by a user who holds the developer capability
- **THEN** the control plane evaluates the site's administrator-controlled metadata access policy and refuses the request without retrieving metadata when the policy does not permit that DocType

#### Scenario: Unattributed metadata is refused
- **WHEN** a metadata request arrives without an authenticated Frappe session
- **THEN** it is refused before any metadata retrieval

#### Scenario: Refusal does not reveal DocType existence
- **WHEN** a metadata request is refused
- **THEN** the caller cannot distinguish a denied capability from a non-existent DocType, from a denied policy, or from any other metadata refusal

#### Scenario: Shared round trip keeps separate contracts
- **WHEN** a metadata request and a business read traverse the same bounded authorized-context round trip
- **THEN** the metadata result satisfies its own declared shape and bounds and is not validated or bounded by the business-read request contract

#### Scenario: Business read requirements unchanged
- **WHEN** the business-read contract requirements are inspected after this change
- **THEN** their permission declaration, minimization, audit and not-approval-gated behavior are unchanged, and their numeric bounds resolve from administrator settings within immutable ceilings with defaults preserving current behavior

### Requirement: Business-read operational limits are administrator-configured within immutable ceilings

The numeric operational limits governing business-record reads SHALL be
administrator settings on `NexMate Settings`, each validated at save time
against its supported range and each enforced at runtime as
`effective_limit = min(admin_configured_value, immutable_service_ceiling)`.
Runtime enforcement SHALL re-check the ceiling independently of Settings
validation. The ceilings SHALL NOT be editable through `NexMate Settings`,
site configuration, the request, the browser, or inference.

The settings, with defaults, minima, administrator maxima and immutable
service ceilings, SHALL be:

- `max_read_rows`: default 20, minimum 1, administrator maximum 100, service
  ceiling 100. Controls the maximum business-record rows returned for a read
  request.
- `max_read_fields`: default 20, minimum 1, administrator maximum 50, service
  ceiling 50. Controls the maximum business-record fields returned for a read
  request.
- `max_read_bytes`: default 65536 bytes (64 KB), minimum 4096 bytes (4 KB),
  administrator maximum 131072 bytes (128 KB), service ceiling 131072 bytes.
  Controls the maximum business-record read payload size. Desk may display and
  edit this value in KB; runtime enforcement is byte-based.

These limits SHALL narrow, never widen: the effective read request SHALL remain
constrained by the intersection of Frappe authorization and NexMate policy, and
no setting SHALL permit a record, field, row or byte that Frappe denies or
that the DocType and field allowlists exclude.

#### Scenario: Read-bound defaults preserve current behavior
- **WHEN** the numeric read settings have never been configured
- **THEN** reads enforce at most 20 rows, 20 fields and 65536 serialized bytes

#### Scenario: Saving Settings without editing the numeric bounds is a no-op
- **WHEN** an administrator saves `NexMate Settings` without modifying any
  numeric bound, including when none has ever been configured
- **THEN** each unset bound is stored as its documented default, the effective
  bounds are unchanged, and a second ordinary save also succeeds, because Frappe
  materialises an untouched `Int` as `0` on the write path

#### Scenario: An explicit out-of-range bound is still refused
- **WHEN** an administrator saves a numeric bound below its minimum or above
  its administrator maximum, including an explicit `0`
- **THEN** the save is refused, and only an unset or blank bound is treated as
  unconfigured

#### Scenario: Supported read bounds take effect on the next read
- **WHEN** an authorized administrator saves a supported value and the change
  is committed
- **THEN** the next business read enforces it, with no restart and no cache
  flush, up to the immutable service ceiling

#### Scenario: Read bounds never widen authorization
- **WHEN** an administrator raises a read bound within its supported range
- **THEN** reads may return more of what Frappe authorizes but never anything
  Frappe denies, and never above the service ceiling

#### Scenario: Out-of-range read bounds are rejected or clamped
- **WHEN** a read-bound value outside its supported range is saved, or reaches
  runtime enforcement by any path
- **THEN** the save is refused in the first case, and enforcement clamps to
  the ceiling in the second, so the ceiling value itself is never exceeded

#### Scenario: Adapter bounds match the service ceilings
- **WHEN** a business read carries rows, fields or bytes up to the immutable
  service ceiling (100 rows, 50 fields, 131072 bytes)
- **THEN** the business-record read adapter accepts it for authorization, and
  values above the ceilings are refused by the adapter itself with the
  standard collapsed denial, independent of any administrator setting

#### Scenario: No downstream consumer is narrower than the approved ceiling
- **WHEN** a Frappe-authorized business context within the approved ceilings
  (100 rows, 50 fields, 131072 bytes) reaches the inference service
- **THEN** it is admitted by the authorized-context validator, and only a
  context above those ceilings is refused, so a consumer bound may never
  discard a read Frappe already authorized

### Requirement: Frappe-authorized metadata payloads are admitted within the approved ceilings

The authorized-context round trip MAY be shared between a business read and a
metadata resolution. The inference-side validator SHALL admit a Frappe-authorized
metadata payload that is within the approved metadata ceilings, which are 500
projected field entries and 131072 serialized bytes, and which the Frappe
control plane resolves per decision as `min(administrator_configured_value,
immutable_service_ceiling)`.

The producing control plane SHALL guarantee that a metadata projection is
total — exactly the declared attributes, each present once and each a non-null
string or boolean — so that a payload refused by the validator can never be
attributed to a producer representation mismatch. The validator's strict
assertion that every projected metadata value is a string, a boolean or an
integer SHALL be retained unchanged: it is the enforcement point that makes the
producer's guarantee observable, and it SHALL continue to refuse a malformed
payload. Admitting a conforming payload SHALL NOT require relaxing, disabling
or re-scoping that assertion, and the business-read bounds, the business-read
validator and the business-record adapter SHALL be unchanged by this
requirement.

#### Scenario: A conforming metadata payload is admitted within the ceilings

- **WHEN** a metadata payload produced by the Frappe control plane, within the
  approved metadata ceilings and conforming to the total projection contract,
  reaches the inference validator
- **THEN** it is admitted, and it SHALL NOT be refused because of a producer
  representation mismatch

#### Scenario: The consumer remains strict about the metadata projection

- **WHEN** a metadata payload reaches the inference validator with a missing
  declared attribute, an extra attribute, or a projected value that is not a
  string, boolean or integer
- **THEN** it is refused with the standard invalid-context response, unchanged
  by any producer guarantee

#### Scenario: Business-read contract is unaffected

- **WHEN** the business-read bounds, the business-read authorized-context
  validator and the business-record read adapter are inspected after this
  change
- **THEN** their row, field and byte bounds and their validation behavior are
  unchanged
