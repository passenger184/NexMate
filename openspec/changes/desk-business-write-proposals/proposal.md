## Why

NexMate's Desk chat cannot create or update ERPNext business records through an
approved contract, but it does not lack a write path today — it has an
unapproved one.

The M5 methods `create_tool_proposal`, `approve_tool_proposal`,
`reject_tool_proposal` and `execute_tool_proposal` are plain
`@frappe.whitelist()` session methods (`api.py:1017`, `:1051`, `:1066`, `:1151`).
They call `_gateway_context()` (`api.py:670`), which derives the session
user/site and only requires the *site* to have `nexmate_service_key` and
`copilot_api_base` configured; it does not require the caller to present the
service key. `create_proposal()` accepts `operation="business_write"` with an
arbitrary JSON payload (`proposals.py:379`), `approve_proposal()` is
owner-only (`proposals.py:582`), and the `business_write` executor branch calls
`frappe.new_doc`/`frappe.get_doc` with `doc.update(fields)` plus one
`frappe.has_permission` check — no policy, no field allowlist, no approval
snapshot, no target lock, no expected `modified`/`docstatus`. Any authenticated
user with a CSRF token can therefore create, self-approve and execute an
arbitrary-field business write. That is the defect this change must close
first, and it is why the "legacy bypass" scope includes the Frappe M5 methods,
not only inference routes.

Beyond that, the retired-scope gateway spec still says business writes and
proposals are denied, the business-write contract still declares
`System Manager`, and the preview write cards call apply without ever approving
their proposal. There is no approved contract for a safe Desk write.

This change defines Phase 1 only: **draft `create`/`update` proposals with an
explicit owner-bound Allow/Deny, executed through the Frappe session user and
native ORM**. It does not add submit, cancel, workflow transitions, delete,
automatic approval, or a browser write path. Phase 1B delivers a **read-only**
proposal card in the merged Vue UI (visibility only, owner-authorized);
decision/execution controls, a proposal list and `cur_frm` integration remain
deferred.

The approved direction is an authenticated Frappe control plane owning
identity, proposals, approvals, execution authority and audit. Inference may
propose a bounded write intent, but it never executes one, never holds a
credential that can execute one, and never decides authorization.

## What Changes

- **NEW `write_policy.py`** — site kill switch (default off), empty-by-default
  DocType **and field** allowlists, a hard staging/production gate that
  `NexMate Settings` alone cannot satisfy, Phase 1 modes `read_only` and `ask`
  only, deterministic `deny > ask > allow` argument-level precedence,
  fail-closed policy errors, and the future per-message auto-approval cap
  ceiling.
- **HARD PRODUCTION GATE** — the effective write environment and the
  production-approval flag are site-config values, not `NexMate Settings`
  fields. Phase 1 is staging-only; the flag is reserved for a future approved
  change that adds an independent production approver. An administrator cannot
  enable production writes from the Desk form.
- **FIELD ALLOWLIST + PROTECTED FIELDS** — a new child
  `NexMate Write Field Rule` (a direct `NexMate Settings` child, keyed by
  `target_doctype`) lists the exact writable fieldnames per DocType
  with `create`/`update` flags, empty by default. Any field not explicitly
  listed is denied, and a separate unconditional protected-field policy denies
  `status`, `workflow_state`, `naming_series`, system/audit fields and
  DocType-specific computed totals, tax, stock and GL fields even when a rule
  is enabled. Child tables are deferred.
- **NEW `erpnext_write.py`** — Frappe-native draft create/update executor:
  target load, flat-field allowlist and meta validation, unconditional
  protected-field policy, explicit `permlevel` rejection, expected
  `modified`/`docstatus` checks, native ORM save only, normalized result
  capture, and destination idempotency.
- **NORMALIZED PROPOSAL CONTRACT** — add `proposal_schema_version`,
  `policy_version`, `conversation_id`, `doctype`, `docname`, `action`,
  `field_payload`, `field_diff`, `validation_summary`, `expected_modified`,
  `expected_docstatus`, `permission_summary`, `decision`, `decision_reason`,
  `decided_at`, `idempotency_scope`, `target_lock_key`,
  `approval_snapshot_hash`, and normalized result fields to
  `NexMate Tool Proposal`. Existing generic fields remain for compatibility
  until migration retires their use.
- **SERVER-OWNED APPROVAL SNAPSHOT** — the exact canonical payload, target,
  expected version, policy decision, field/permission precheck and schema
  versions are bound into one server-owned snapshot. The browser receives a
  bounded display projection and opaque proposal ID only.
- **THREE-WAY DECISION** — `approve`, `edit`, `reject`; `edit` supersedes the
  current proposal and requires a brand-new proposal/hash, never mutates the
  approved payload; `reject` stores and returns a bounded reason to chat.
- **SESSION-AUTHENTICATED DESK METHODS** — `get_write_proposal`,
  `decide_write_proposal`, `execute_write_proposal`; standard Frappe session
  and CSRF; `decide`/`execute` (and `ask`) require `methods=["POST"]` so a
  crafted GET link cannot decide or execute; browser input only
  `{proposal_id, decision, reason}`; no `_gateway_context`,
  `nexmate_service_key`, client fields or snapshots.
- **BOUNDED `_write_intent` PASS-THROUGH** — `orchestrator.py` may return a
  non-executing write intent; `service/main.py` carries it through
  `/orchestrate`; `api.ask()` validates it in Frappe, creates a durable
  proposal, and returns a bounded `write_proposal` projection. No execution
  occurs in inference or `ask()`.
- **DYNAMIC WRITE CAPABILITY** — the Frappe gateway supplies a bounded,
  server-derived `write_scope`; inference may advertise/request a write only
  when the site gate and allowlist permit it. `write_scope` is never
  authorization and is revalidated at proposal creation and execution.
- **IDEMPOTENCY, LOCKS, UNCERTAINTY** — unique
  `(site, actor, idempotency_key)` via a scoped key, one active target lock
  per `(site, doctype, docname)`, atomic approval/execution transitions,
  stale-target rejection, automatic read-back reconciliation for updates with a
  known docname, and explicit manual reconciliation for creates whose result
  document cannot be identified.
- **AUDIT IMMUTABILITY** — conversation-linked proposal/approval/execution/
  result audit; remove silent `try/except: pass` and production file fallback;
  append-only in DocType controllers with archive-only retention in Phase 1 and
  a defined `audit_pending` repair transition; not `hooks.py`.
- **LEGACY BYPASS RETIREMENT** — retire the session-reachable Frappe M5
  business-write methods (`create`/`approve`/`reject`/`execute_tool_proposal`
  lose `business_write`), the direct inference
  `/tools/erpnext_write/propose|apply` execution path, and the RAM
  `apply_write` path. The old preview `/newdoc`/`/editdoc` cards are disabled
  in the same phase those routes are removed, so no dead approval control
  remains. Business writes execute only through the new session-authenticated
  ORM path.
- **MIGRATION** — additive DocType fields, `NexMate Settings` controls, child
  `NexMate Write DocType Rule` and direct Settings child
  `NexMate Write Field Rule`,
  `NexMate Write Target Lock`, indexes with NULL-safe legacy idempotency
  scopes, and a safe legacy-row policy. Live `bench migrate` remains
  separately gated.

## Capabilities

### New Capabilities

- `erpnext-write-authorization`: site policy and allowlist, draft-only action
  tier, session/ORM permission boundary, exact proposal binding, decisions,
  idempotency/locking/uncertainty, and legacy-bypass retirement.

### Modified Capabilities

- `durable-tool-execution`: normalized business-write proposal schema,
  draft-only executor contract, full-payload hash, target locking,
  idempotency, stale/uncertain semantics.
- `frappe-api-gateway`: `ask()` may return a server-persisted, non-executing
  `write_proposal`; session-auth Desk methods; write-scope envelope; explicit
  replacement of the retired-scope "writes denied" clause without weakening
  other denials.
- `endpoint-access-control`: direct inference business-write routes are
  retired; write execution exists only behind the Frappe session boundary.
- `audit-ledger`: conversation-linked, append-only, fail-closed write
  lifecycle audit with snapshot hash and result fields.

## Impact

- Frappe app: new `write_policy.py`, new `erpnext_write.py`, `proposals.py`,
  `audit.py`, `api.py`, retirement guards on the M5 proposal methods,
  new/updated DocTypes, patches.
- Inference/service: `orchestrator.py`, `capabilities.py`, `service/main.py`,
  `service/auth.py`, `tools/contracts.py`, retirement in
  `tools/erpnext_write.py` and the preview write-card code paths.
- Tests: new policy/proposal/executor/API/audit suites and updated gateway,
  durable, hardening, contract and boundary tests.
- OpenSpec: this change's five backend capability deltas plus ADR draft.
- **Gate B UI exception (owner-approved):** tasks 7.5 and 7.5a retire the
  legacy business-write affordances only. That exception is limited to
  `frappe_app/frontend/src/services/chatStore.ts`, `App.vue`,
  `components/Message.vue`, `components/WriteCard.vue`, `lib/types.ts`, the
  two affected Vitest specs, and
  `frappe_app/erpnext_ai_copilot/public/legacy/{copilot.legacy.js,copilot.legacy.test.cjs}`.
  It adds no proposal, approval or execution UI and does not modernize the
  frontend.
- **Still not touched:** `frappe_app/erpnext_ai_copilot/hooks.py`, DocTypes,
  patches, migrations, durable Frappe proposal/policy/executor code, Docker,
  and the durable write decision/execution UI, proposal list and `cur_frm`
  integration (a separate future milestone). The read-only proposal card is
  included in Phase 1B.
- No runtime code, schema, test, commit, push, migration or model call in
  Phase 0.

## Out of Scope

Submit, cancel, workflow transitions, delete, automatic approval, auto-approve
all, guest approval, Administrator bypass (Administrator is subject to the same
policy and session path, not exempt and not specially allowed), child-table
writes, arbitrary SQL/Python, attachments, and Phase 1B decision/execution
controls, the proposal list and `cur_frm` integration. The read-only proposal
card is in scope.
`form-update-proposals` (`cur_frm`) remains a separate non-persisting lifecycle
after the frontend migration.
