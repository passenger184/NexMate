## ADDED Requirements

### Requirement: Write capability is disabled by default and allowlisted

NexMate SHALL enable ERPNext business writes only when the site administrator
has explicitly enabled the site kill switch, added the exact target DocType and
action to the write allowlist, and added the exact writable fields to that
DocType's field allowlist. The kill switch SHALL default to disabled; both
allowlists SHALL default to empty; an absent, unreadable, invalid or empty
policy SHALL deny. Phase 1 SHALL support only the `read_only` and `ask` modes;
there SHALL be no automatic approval mode. Enabling the switch SHALL NOT by
itself permit any write.

The write policy SHALL be stored in `NexMate Settings` and its children
`NexMate Write DocType Rule` and `NexMate Write Field Rule`, evaluated uncached
per proposal and execution, and SHALL NOT be accepted from the browser,
inference, a request payload or site configuration.

#### Scenario: Default site is read-only
- **WHEN** no administrator write configuration exists
- **THEN** every business-write proposal is denied and no target document is changed

#### Scenario: Empty allowlist denies
- **WHEN** the kill switch is on but the DocType allowlist is empty
- **THEN** no DocType or action is permitted

#### Scenario: Empty field allowlist denies
- **WHEN** a DocType is allowed but its field allowlist has no enabled row for the action
- **THEN** every field is denied and no proposal can carry a writable value

#### Scenario: Allowlisted draft action passes policy
- **WHEN** the kill switch is on, mode is `ask`, and the exact DocType/action/field are enabled
- **THEN** the proposal decision is `ask`, not `allow`

#### Scenario: No automatic approval mode
- **WHEN** the policy is inspected in Phase 1
- **THEN** only `read_only` and `ask` are accepted and no configuration can auto-approve a write

### Requirement: Production writes require an explicit site-configuration gate

The effective write environment and the production-write approval SHALL be
server-side site configuration, not `NexMate Settings` fields: an absent or
unrecognised environment SHALL be treated as production. Phase 1 SHALL deny
every production write even when the production approval flag is set, because
Phase 1 has only owner-bound approval and no independent approver. The approval
flag SHALL be reserved for a future approved change that adds independent
production approval; it is a prerequisite, not a Phase 1 grant. `NexMate
Settings` alone SHALL NOT enable production writes. Values SHALL NOT be exposed
to the browser or accepted from a request. A staging site renamed to production
without the approval flag SHALL deny every write and surface the denial.

#### Scenario: Settings cannot enable production writes
- **WHEN** the kill switch, `ask` mode and allowlists are configured on a production site without the approval flag
- **THEN** every write decision is deny

#### Scenario: Missing or unrecognised environment denies
- **WHEN** the environment value is absent or not exactly `staging`
- **THEN** it is treated as production and the approval flag is required

#### Scenario: Approval flag alone is not enough
- **WHEN** the production approval flag is set but the kill switch, mode or allowlists do not permit the call
- **THEN** the write is still denied

#### Scenario: Phase 1 production remains denied
- **WHEN** a production site has the approval flag, kill switch, `ask` mode and allowlists set and the owner approves a proposal
- **THEN** execution is denied because Phase 1 has no independent production approver; the flag only becomes usable in a future approved change that adds one

#### Scenario: Staging gate is explicit
- **WHEN** the site is configured as staging with the kill switch and allowlists in place
- **THEN** writes may be proposed under `ask` without the production approval flag, and the environment is never inferred from a browser or model value

### Requirement: Policy precedence is deny, ask, allow and fails closed

The write policy SHALL evaluate deterministic argument-level rules in the order
`deny`, then `ask`, then `allow`; the first matching rule SHALL determine the
outcome and rule specificity SHALL NOT override a deny. `allow` SHALL be
unreachable in Phase 1. Unknown rules, malformed policy, timeout, policy-version
mismatch, unreadable settings or any evaluation exception SHALL deny. The policy
SHALL be evaluated at proposal creation and again immediately before execution.

#### Scenario: Deny wins over a narrower ask or allow
- **WHEN** a rule denies a DocType, action, field or target and another rule would ask or allow the same call
- **THEN** the result is deny and no proposal or write is made

#### Scenario: Policy failure denies
- **WHEN** policy evaluation raises, times out, returns an unknown value or sees an unsupported mode
- **THEN** the result is deny, no write occurs and the failure is audited

#### Scenario: Policy re-evaluated before execution
- **WHEN** an approved proposal reaches execution
- **THEN** the current policy is evaluated again and a changed or denying policy prevents execution

### Requirement: Writes use the live Frappe session and native ORM permissions

Business writes SHALL execute in the Frappe request process as the authenticated
session user (`frappe.session.user`) and the authoritative `frappe.local.site`.
The executor SHALL use permission-aware Frappe ORM operations for the business
target with `ignore_permissions=False`; it SHALL NOT use raw SQL for business
data, a shared ERPNext HTTP credential, `set_user`, arbitrary Python or a role
shortcut. Role Permissions, User Permissions, `if_owner`, DocShare and
Permission Levels (0–9) SHALL be honored against the target DocType and target
document. `Administrator` SHALL NOT be exempt and SHALL NOT be specially
allowed: it passes the same policy, allowlist, Permission Level and target
checks as any other session user.

`ignore_permissions=True` SHALL be permitted only for the NexMate control
DocTypes (proposal, audit entry, DocType rule, field rule, target lock) through
guarded server-owned helpers, because an ordinary user must be able to create
records it cannot edit directly. Those helpers SHALL be limited to an explicit
NexMate DocType allowlist, SHALL NOT accept a business DocType or business field
payload, and SHALL be covered by a test asserting that no business target is
ever written with `ignore_permissions=True`.

The browser SHALL NOT supply an actor, site, role, permission or snapshot.

#### Scenario: Role and User Permission deny
- **WHEN** the session user lacks create/write permission, a required User Permission or an owner condition for the target
- **THEN** creation or update is refused before data is written and the denial is audited

#### Scenario: Different user cannot act
- **WHEN** another authenticated user supplies the proposal identifier
- **THEN** the proposal is not found or not owned, and no decision or execution occurs

#### Scenario: No shared credential path
- **WHEN** a business write is executed
- **THEN** it uses the live Frappe session and ORM, never the inference service key or the shared ERPNext API account

#### Scenario: Administrator has no bypass
- **WHEN** the session user is `Administrator`
- **THEN** the same policy, allowlist, Permission Level and target checks apply and no write is automatically approved

#### Scenario: Control-plane writes are scoped
- **WHEN** a proposal, audit entry, rule or target lock is persisted
- **THEN** the guarded helper may bypass DocType permissions only for the enumerated NexMate DocTypes and never for the business target

### Requirement: Phase 1 is draft-only and protects system fields

Phase 1 SHALL permit only `create` and `update` that leave the target at
`docstatus = 0`. It SHALL NOT permit submit, cancel, workflow transitions,
delete, bulk operations, attachment mutation or child-table rows. The executor
SHALL reject system and audit fields, read-only fields, fields not explicitly
listed in the DocType's enabled field allowlist, and any field the user may not
write at its Permission Level. An unconditional protected-field policy SHALL
reject system, workflow, naming, computed total/tax/stock/accounting and other
controller-owned fields before the field allowlist is consulted; a protected
field SHALL remain rejected even if an administrator enables a matching field
rule. A `permlevel > 0` field without access SHALL be rejected explicitly; it
SHALL NOT be silently reset by Frappe. ERPNext controllers and workflows SHALL
remain authoritative for calculations, taxes, totals, stock, accounting and
posting.

#### Scenario: Submitted target refused
- **WHEN** an update targets a document whose `docstatus` is not `0`
- **THEN** execution is refused before any save

#### Scenario: System field refused
- **WHEN** a proposal contains `docstatus`, ownership, timestamps, parent/system fields or another denied field
- **THEN** the proposal is refused or execution is denied, and the field is never written

#### Scenario: Permission-level field refused
- **WHEN** a field has `permlevel > 0` and the session user lacks write access at that level
- **THEN** the request fails with `permission_level_denied` and the field is not silently reset or partially saved

#### Scenario: Computed ERPNext fields are not written
- **WHEN** a proposal attempts to set `status`, `workflow_state`, `naming_series`, a controller-computed total, tax, stock or accounting field
- **THEN** it is rejected by the unconditional protected-field policy, regardless of the field allowlist, and ERPNext computes any such value through its own controller

#### Scenario: Protected field cannot be enabled by allowlist
- **WHEN** an administrator enables a field rule for a protected system, workflow, naming or computed field
- **THEN** the proposal is still denied and the protected field is never written

#### Scenario: Unlisted field is denied on a broadly allowed DocType
- **WHEN** a DocType is on the DocType allowlist but a proposed field has no enabled field-rule row
- **THEN** the field is denied and the proposal cannot carry it, regardless of the field's meta writability

#### Scenario: Child table is not writable
- **WHEN** a proposal contains a `Table` or `Table MultiSelect` field
- **THEN** it is rejected; Phase 1 accepts flat fields only

### Requirement: Proposals are immutable and bound to the exact call

Frappe SHALL persist a normalized, actor/site-bound proposal containing the
exact target DocType, docname, action, canonical field payload, field diff,
validation summary, expected `modified` and `docstatus`, policy/schema versions,
policy snapshot, permission precheck, conversation ID and expiry. A canonical
full-payload SHA256 hash and an approval-snapshot SHA256 hash SHALL bind the
approved call. Any change to the payload, target, action, expected version or
policy SHALL require a new proposal and a new approval. The proposal SHALL be
immutable after creation except for Frappe-owned lifecycle transitions.

#### Scenario: Exact target and payload displayed
- **WHEN** a proposal is created
- **THEN** it records and displays the exact target, action, fields, diff and expiry that would execute

#### Scenario: Tampered payload refused
- **WHEN** the stored payload, target or expected version differs from the approved snapshot hash
- **THEN** execution is refused and audited

#### Scenario: Changed target requires new approval
- **WHEN** the DocType, docname, action, fields, expected version or reason changes
- **THEN** the old approval is invalid and a new proposal/hash/approval is required

### Requirement: Every allowed proposal needs explicit three-way approval

Phase 1 SHALL require explicit, owner-bound approval for every proposal; no
automatic approval is permitted. Phase 1 **permits** the proposal owner to
decide its own proposal **only on a staging site**; that is a staging-phase
allowance, not a separation-of-duties control. Production requires an
independent approver in a future approved change, so Phase 1 denies production
execution even with the production flag set. The decision SHALL be one of
`approve`, `edit` or `reject`. `approve` SHALL transition a pending proposal to
approved exactly once; `edit` SHALL supersede the proposal and require a
brand-new proposal/hash/approval without mutating the approved payload; `reject`
SHALL record a bounded reason and return it to the chat surface. The browser
SHALL submit only the owned proposal identifier, decision and optional reason;
it SHALL never submit actor, site, fields, validation data or a snapshot.

#### Scenario: Approve is explicit and one-shot
- **WHEN** the owner approves a pending proposal
- **THEN** the proposal becomes approved exactly once and no document is written by the approval action

#### Scenario: Reject feeds feedback without executing
- **WHEN** the owner rejects a proposal with a reason
- **THEN** the proposal becomes rejected, the bounded reason is returned to chat and no document is written

#### Scenario: Edit creates a new proposal
- **WHEN** the owner chooses edit
- **THEN** the current proposal becomes superseded, its approved payload is unchanged, and a new proposal with a new hash and approval is required

#### Scenario: Browser cannot forge a decision
- **WHEN** a request supplies actor, site, fields, snapshot or a decision for another user's proposal
- **THEN** it is refused before any state transition

#### Scenario: Self-approval is an explicit staging-only allowance
- **WHEN** the proposal owner decides its own pending proposal on a staging site in Phase 1
- **THEN** the decision is recorded as owner self-approval and the requirement is not presented as a separation-of-duties guarantee

#### Scenario: Production cannot use owner self-approval
- **WHEN** a production proposal is approved by its owner in Phase 1
- **THEN** execution is denied; production requires a distinct approver added by a future approved change

### Requirement: State-changing methods are POST-only

`ask`, `decide_write_proposal` and `execute_write_proposal` SHALL be exposed as
POST-only Frappe methods. A bare GET-permitting whitelist SHALL NOT be used for
them, because Frappe's CSRF check does not cover GET and a crafted link could
otherwise decide or execute with the victim's session. `get_write_proposal` is
read-only and MAY accept GET or POST.

#### Scenario: GET cannot decide or execute
- **WHEN** a GET request targets `decide_write_proposal`, `execute_write_proposal` or `ask`
- **THEN** it is refused before the handler body runs and no proposal state changes

#### Scenario: POST with session and CSRF succeeds
- **WHEN** the authenticated owner sends a POST with a valid CSRF token
- **THEN** the method runs under the session identity and its normal checks

#### Scenario: GET read is allowed
- **WHEN** the owner fetches a proposal with `get_write_proposal`
- **THEN** the read succeeds without any state change

### Requirement: Execution is idempotent, target-locked and rechecked

Frappe SHALL enforce a unique `(site, actor, idempotency_key)` scope and a
single active in-flight lock per `(site, target DocType, target docname)`.
Same key and same canonical payload SHALL return the existing proposal/result;
same key with a different payload or target SHALL fail `conflicting`. Approval
and execution SHALL use atomic owner-checked compare-and-set or row locking so
replay, double-click and concurrent attempts cannot execute twice. Immediately
before execution Frappe SHALL recheck session identity, site, target permission
and `permlevel`, policy, `modified`, `docstatus`, approval validity, expiry and
the exact snapshot. A stale, changed, expired, conflicting or replayed request
SHALL fail without overwriting the target.

#### Scenario: Retry does not duplicate
- **WHEN** the same actor retries the same idempotency key and canonical payload
- **THEN** the existing proposal/result is returned and no second document is created

#### Scenario: Same key, different payload conflicts
- **WHEN** the same idempotency key is reused with a different payload, target or action
- **THEN** the request fails `conflicting` and no write occurs

#### Scenario: Concurrent target conflict
- **WHEN** two approved proposals target the same DocType/docname
- **THEN** one acquires the target lock and executes; the other is refused as conflicting and audited

#### Scenario: Stale target refuses
- **WHEN** the target `modified` or `docstatus` differs from the approved expected values
- **THEN** execution is refused as stale and the newer document is never overwritten

### Requirement: Uncertain outcomes are reconciled, never silently succeeded

An execution whose outcome is unknown (timeout, transport failure, ambiguous
upstream result) SHALL enter the first-class `uncertain` state. For an update
whose target docname is known, Frappe SHALL read that document back and SHALL
only transition to `succeeded`/`reconciled` when the intended state is
confirmed; otherwise it SHALL remain uncertain or fail. For a create the
resulting name is not known in advance and Phase 1 adds no correlation marker
to business DocTypes, so the proposal SHALL remain `uncertain` and require
explicit human reconciliation; it SHALL NOT be auto-promoted to success. In
neither case SHALL the write be blindly replayed or reported successful without
evidence.

#### Scenario: Timeout is not success
- **WHEN** a write times out with unknown outcome
- **THEN** the proposal is `uncertain` and no success is reported

#### Scenario: Read-back confirms success
- **WHEN** read-back proves the exact intended target state for an update with a known docname
- **THEN** the proposal may reconcile to succeeded with the result document/version recorded

#### Scenario: No blind replay
- **WHEN** an uncertain proposal is retried
- **THEN** the system reconciles the target before any new attempt and never automatically repeats the write

#### Scenario: Create with unknown outcome requires manual reconciliation
- **WHEN** a create times out with unknown outcome
- **THEN** the proposal remains `uncertain`, no success is reported, and only an explicit human reconciliation may resolve it

### Requirement: Legacy direct write bypasses are retired

The inference service SHALL NOT expose a direct business-write proposal or
execution route that can write ERPNext data with a service credential. The
legacy RAM business-write apply path SHALL NOT be executable.

The session-reachable Frappe M5 business-write path SHALL also be retired.
`create_tool_proposal` SHALL accept code edits only and reject
`operation="business_write"`; `approve_tool_proposal` and
`reject_tool_proposal` SHALL refuse business-write proposals;
`execute_tool_proposal` SHALL refuse them before executor selection and its
business-write executor branch SHALL be deleted. `create_proposal` SHALL refuse
a raw `business_write` call from any legacy method; the new validated creation
path SHALL be the only way to create a business-write proposal, distinguished by
a server-set marker that no browser or service caller can supply.

Business writes SHALL exist only through the Frappe session-authenticated
proposal/decision/execution contract; inference may submit only a bounded
non-executing intent.

#### Scenario: Direct inference write refused
- **WHEN** a caller invokes a removed `/tools/erpnext_write/*` execution route with a valid service key
- **THEN** the route is unavailable and no ERPNext document is written

#### Scenario: Inference cannot execute
- **WHEN** inference returns a write intent
- **THEN** Frappe validates and persists it as a pending proposal; no document is written until explicit owner approval and execution

#### Scenario: Legacy Frappe method cannot create a business write
- **WHEN** an authenticated user calls `create_tool_proposal` with `operation="business_write"`
- **THEN** it is refused and no business-write proposal is created

#### Scenario: Legacy Frappe method cannot approve or execute a business write
- **WHEN** an authenticated user calls `approve_tool_proposal`, `reject_tool_proposal` or `execute_tool_proposal` for a business-write proposal
- **THEN** it is refused before any state transition or target write

#### Scenario: Code-edit proposals keep their path
- **WHEN** `create_tool_proposal`, approval or execution is used for a code edit
- **THEN** the existing confined code-edit behaviour is preserved
