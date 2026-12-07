# Tasks — desk-business-write-proposals

Phase 0 is planning-only. Phase 1A and 1B-Backend are not authorized until
explicit owner approval. Phase 1B-UI is deferred until
`feat/nexmate-frontend-vue` merges. No runtime code, DocType, test, migration,
commit or push is part of Phase 0.

## 0. Phase 0 — contracts and OpenSpec

- [x] 0.1 Create `proposal.md`, `design.md`, `tasks.md`, five spec deltas and
      `adr-draft.md`.
- [x] 0.2 Revalidate the `56566c4` baseline, current archive state and M5
      implementation paths; record the baseline and archive-order plan.
- [x] 0.3 Specify exact Desk API and `write_proposal` JSON contracts for the
      Vue team.
- [x] 0.4 Run `openspec validate desk-business-write-proposals --strict`
      (valid; `--changes --strict` 2 passed / 0 failed) and record the
      archive-order dependency: `fix-metadata-projection-null-contract` is
      still active and also carries a `durable-tool-execution` delta, but its
      delta is ADDED (`Frappe-authorized metadata payloads are admitted within
      the approved ceilings`) while this change only MODIFIES two other
      requirements, so the two are order-independent. Archive the metadata
      change first anyway to keep the change list clean.
- [x] 0.5 Obtain explicit owner approval of this change and the ADR draft.
- [x] 0.6 Confirm the frontend merge/owner handoff before Phase 1B-UI.
- [x] 0.7 Phase 0 revision after owner review: close the legacy Frappe M5
      business-write bypass, add the field allowlist and hard production gate,
      POST-only state changes, create-uncertainty limitation, audit
      retention/repair wording, scoped `ignore_permissions`, same-owner and
      Administrator wording, preview-card sequencing, and NULL-safe migration
      details.
- [x] 0.8 Record the independent Phase 0 judge **PASS** (HungerG Free, session
      `ses_ddb689f59ffeKIcDfDBdRHMXIQ`): ten untracked artifacts, zero tracked
      modifications, strict OpenSpec valid, all pre-existing scenarios
      preserved, protected-field/production/self-approval/write-scope
      contradictions closed, no Phase 1A work. Owner approval 0.5 and Vue
      handoff 0.6 remain open.

## 1. Phase 1A — policy and settings

- [x] 1.1 Add `write_policy.py`: mode/allowlist/action/field bounds, policy
      version and snapshot hash, fail-closed `deny > ask > allow` evaluation.
- [x] 1.2 Add `NexMate Settings` fields `enable_business_writes` (0),
      `business_write_mode` (`read_only` default), write field/byte/TTL
      bounds and the future auto-approval cap (0).
- [x] 1.3 Add child `NexMate Write DocType Rule` with exact DocType and
      create/update flags; empty by default.
- [x] 1.4 Add child `NexMate Write Field Rule` (`fieldname`, create/update,
      enabled); no rows by default; any unlisted field denied; protected fields
      remain denied even when a rule is enabled.
- [x] 1.5 Add the site-config production gate
      (`nexmate_write_environment`, `nexmate_production_writes_approved`):
      absent/unrecognised environment means production; Settings cannot satisfy
      it; Phase 1 denies production even with the flag; test staging,
      production, missing/unknown, and flag-set Phase 1 denial.
- [x] 1.6 Add policy tests: default deny, empty DocType and field allowlists,
      mode/action, precedence, unknown/timeout, field/byte caps, future cap 0.

## 2. Phase 1A — normalized proposal and snapshot

- [x] 2.1 Add proposal fields, schema/policy versions, normalized target/action,
      field payload/diff/validation, expected version/docstatus, permission
      summary, decision/reason, idempotency scope, target lock key, snapshot
      hash and result fields.
- [x] 2.2 Add canonical full-payload and approval-snapshot hashing; pin exact
      key ordering and JSON bounds.
- [x] 2.3 Add `superseded` status and three-way decision semantics; `edit`
      creates a new proposal, never mutates the approved payload.
- [x] 2.4 Add target lock DocType/index with explicit control-plane permissions
      and stale-lock TTL cleanup; atomic transitions; stale/expiry.
- [x] 2.5 Add idempotency unique scope and same-key/different-payload
      `conflicting` behavior.
- [x] 2.6 Add proposal controller lifecycle guards (business fields immutable;
      only the `audit_pending` repair may touch status/repair metadata).

## 3. Phase 1A — draft executor

- [x] 3.1 Add `erpnext_write.py`: read target, permission/`permlevel`/meta
      checks, field-allowlist enforcement, unconditional protected-field policy,
      child-table rejection, canonical field object.
- [x] 3.2 Execute draft `create`/`update` only with `ignore_permissions=False`;
      assert `docstatus=0`; capture `result_docname/docstatus/modified`.
- [x] 3.3 Recheck `modified`, `docstatus`, policy, field allowlist, permission
      and lock at execution; stale/conflict refuses without overwrite.
- [x] 3.4 Implement `uncertain`: read-back reconciliation for updates; creates
      stay `uncertain` for manual reconciliation; no blind replay.
- [x] 3.5 Add executor tests: permissions, User Permission, `if_owner`,
      DocShare, `permlevel`, protected fields (`status`, `workflow_state`,
      `naming_series`, `grand_total`, tax, stock, GL) **including rules that
      explicitly enable them**, stale, tamper, child tables rejected, business
      target never written with `ignore_permissions=True`.
      Note: User Permission, `if_owner` and DocShare are exercised as native
      per-document decisions; the live two-user matrix remains task 9.6.

## 4. Phase 1A — session Desk API

- [x] 4.1 Add `get_write_proposal`, `decide_write_proposal`,
      `execute_write_proposal` using `_authenticated_user()` and
      `frappe.local.site`; no `_gateway_context`.
- [x] 4.2 Declare `ask`, `decide_write_proposal` and `execute_write_proposal`
      as `methods=["POST"]`; `get_write_proposal` may stay GET.
- [x] 4.3 Enforce browser input exactly `{proposal_id, decision, reason}` and
      `{proposal_id}` for execute; no fields/snapshot/actor/site.
- [x] 4.4 Return the exact bounded `write_proposal` projection and decision/
      execution result shapes from `design.md`.
- [x] 4.5 Add CSRF/session/owner/site, GET-refusal and extra-field rejection
      tests.
      Note: CSRF is Frappe's framework check; offline evidence asserts the
      POST-only declarations, session identity, owner/site binding and
      extra-field refusal. A forged-CSRF browser request is not exercised here.

## 5. Phase 1A — audit and immutability

- [x] 5.1 Add conversation/snapshot/decision/result audit fields and
      fail-closed write-path recording.
- [x] 5.2 Remove `try/except: pass` around proposal/approval/execution audit;
      remove silent file fallback in production.
- [x] 5.3 Add append-only guards in proposal/audit DocType controllers with an
      archive-only retention path; not `hooks.py`.
- [x] 5.4 Add audit failure/rollback/pending, `audit_pending` repair-scope and
      immutability tests.
- [x] 5.5 Record the direct-DB residual risk, the deferred DB trigger and the
      deferred privileged retention prune.
- [x] 5.6 Add the `repair_status`/`repair_reason`/`repaired_by`/`repaired_at`
      fields, the System-Manager-only `repair_audit_pending(proposal_id)` entry
      point and the `audit_repaired` action; test authorization, idempotent
      repair and immutable business fields.

## 6. Phase 1B-Backend — intent and capability

- [x] 6.1 Add the server-derived `write_scope` presence signal
      (`schema_version`, `policy_version` only) to the gateway envelope and
      validate it structurally; omission means writes off, and it carries no
      DocType/field list, mode, limit or enable flag and grants nothing.
- [x] 6.2 Add optional bounded `write_intent` to `/orchestrate` final response;
      no execution.
- [x] 6.3 In `api.ask()`, validate intent, apply policy/schema/permission,
      create proposal, replace intent with `write_proposal`; never execute.
- [x] 6.4 Add dynamic write capability to `capabilities.py` only when
      `write_scope` is present; keep the capability reply truthful.
- [x] 6.5 Add tests for intent bounds, rejection, projection, no-execution and
      unavailable/disabled capability.

Evidence (2026-11-29, Gate A, uncommitted): `service/auth.py` validates the
exact two-key scope and refuses it on unattributed requests; `orchestrator.py`
adds `validate_write_intent`/`extract_write_intent` with strict bounds and
attaches an intent only when the scope is present; `api.py` builds the scope
from live policy, independent-validates the intent, re-runs policy/precheck and
creates a proposal, returning the design §5 projection (never executing);
`capabilities.render_capability_answer(..., write_available=)` advertises writes
only with the scope. `tests/test_write_intent.py` covers the contract. No live
Bench, migration or execution.

## 7. Phase 1B-Backend — retire legacy write bypasses

- [x] 7.0 Phase 1A security prerequisite: `create_tool_proposal` refuses
      `business_write`; `approve_tool_proposal`/`reject_tool_proposal` refuse
      business-write proposals; `execute_tool_proposal`’s business-write branch
      is deleted and `execute_proposal` refuses the retired operation. Negative
      tests are in `tests/test_durable.py` and `tests/test_write_api.py`.
      The inference `/tools/erpnext_write/*` routes, raw `create_proposal`
      business-write callers, `write_scope`/intent, and preview-card
      disablement remain Phase 1B work.
- [x] 7.1 Guard the M5 Frappe methods: `create_tool_proposal` code-edit only;
      `approve_tool_proposal`/`reject_tool_proposal` refuse `business_write`;
      `execute_tool_proposal` refuses before executor selection; delete the
      business-write branch; `create_proposal` refuses raw `business_write`.
- [x] 7.2 Add the negative test: an authenticated user cannot create, approve
      or execute a business write through the legacy methods.
- [x] 7.3 Remove `/tools/erpnext_write/propose|apply` direct execution routes.
- [x] 7.4 Retire the `tools/erpnext_write.apply_write` RAM path; no RAM
      business-write execution.
- [x] 7.5 Disable the old preview `/newdoc`/`/editdoc` write cards in the same
      phase (owner approval required for `frappe_app/public/**`).
- [x] 7.5a Update or retire the 138-check write-card harness assertion in the
      same approved `frappe_app/public/**` exception; preserve the parity floor
      and coordinate with the Vue worktree.
- [x] 7.6 Update route inventory, endpoint-access-control tests and
      `test_legacy_replacement`.
- [x] 7.7 Verify no direct inference/service-key write can execute.
      Evidence: `RETIRED_LEGACY_WRITE_ROUTES`, a 404-with-key/401-without test,
      `tools.erpnext_write` deleted (module absent, no inference write
      transport), `test_legacy_replacement` absence/UI-source scans, and the
      Vue/legacy preview retirements. See `verification-notes.md`, "Gate B".

## 8. Cross-cutting tests and validation

- [x] 8.1 Offline suites via the project `.venv` with
      `PYTHON_DOTENV_DISABLED=1`, mocked transports, no model calls.
- [x] 8.2 Update `test_durable`, `test_hardening`, `test_contracts`,
      `test_frappe_gateway`, `test_chat_boundary`.
- [x] 8.3 Strict OpenSpec validation and `git diff --check`.
- [x] 8.4 Secret scan and confirm no hooks/DocType/patch changes; the Gate B frontend/public delta is the owner-approved retirement exception in `proposal.md`, and the Phase 1B-UI delta is the read-only card and tests.

## 9. Migration (separately gated)

Live verification ran on the dedicated disposable site
`nexmate-live.localhost` (project `nexmate_live_verify`, port 8099): migrate
exit 0, 11/11 lifecycle tests and 22/22 HTTP boundary checks. The runnable
suite is `frappe_app/erpnext_ai_copilot/tests/test_live_write_lifecycle.py`
(skipped offline; documents its disposable-site prerequisites). The existing
8081 test Bench was not migrated or modified. Details in
`verification-notes.md`, “Live Frappe verification”.

- [x] 9.1 Add patch: Settings fields, child DocType and field rules, target
      lock, proposal/audit fields, unique/index creation, status/decision
      vocabulary.
- [x] 9.2 Backfill/expire M5 legacy proposals without deleting history; set
      `idempotency_scope` NULL (never `""`) and abort on duplicate non-NULL
      scopes with the recorded query.
- [x] 9.3 Verify the additive `status` options preserve every existing row.
- [ ] 9.4 Back up the target site and run `bench --site <site> migrate` only
      after explicit owner authorization.
      - 2026-11-29: the live run used a **newly created disposable site**
        (`nexmate-live.localhost`) with no pre-existing data, so no
        pre-migration backup was applicable; `bench migrate` ran only there.
        The task stays open for any **existing** site, where a verified
        backup and rollback evidence are still required.
- [x] 9.5 Verify tables, indexes, lock permissions, legacy-row counts, no
      orphan deletion and default read-only behavior.
- [x] 9.6 Live two-user permission/`permlevel`/stale/concurrent/idempotent/
      uncertain/audit tests on the designated Bench mount, no production site.
- [x] 9.7 Document and test the manual create-reconciliation runbook: match the
      exact approved fields, owner and creation window; record the reconciling
      actor/evidence; reconcile only on one unambiguous match; never replay the
      create automatically.

## 10. Phase 1B-UI — read-only card and owner-bound decision inbox

- [x] 10.1 Wait for `feat/nexmate-frontend-vue` merge and owner handoff.
- [x] 10.2 Build the Vue **read-only proposal card** against the exact API/JSON
      here. The proposal list/restore and decision/execution controls are not
      part of this milestone.
      no client-side write execution.
- [x] 10.3 Add browser tests: pending/approved/rejected/superseded,
      stale/expired, a11y, hostile field values, no field submission.
- [ ] 10.4 Keep `form-update-proposals` (`cur_frm`) a separate non-persisting
      lifecycle.
- [x] 10.5 Build the proposal list/restore and the decision/execution controls.
      Delivered 2026-12-07 as the Desk-only proposal inbox, under the owner's
      narrowed Phase 1B scope (UI + local tests; live CI/live suite,
      multi-process/restart tests and the live-Frappe gate remain skipped).
      - `list_write_proposals` is POST-only with an exact `{cmd}` input
        allowlist. It calls `proposals.list_proposals(actor, site)` with the
        inbox's status list and limit, maps each normalized
        (`operation = "business_write"`, schema 1) record through the bounded
        `write_proposal_projection`, keeps only `pending` and `approved`, sorts
        newest first (expiry is creation plus the policy TTL) and caps at 50.
        It returns exactly `{"proposals": [...]}` and never decides, executes
        or creates.
      - `frontend/src/services/proposals.ts` calls only `frappeCall` (Desk
        POST + CSRF), validates every response against the exact projection
        and sends exactly `{proposal_id}` or
        `{proposal_id, decision, reason}`.
      - `ProposalInbox.vue` lists status/action/target/reason/expiry/can flags,
        restores the full projection, renders the unchanged read-only
        `WriteProposalCard` for the payload/diff, and keeps Approve, Request
        changes (required bounded reason), Reject (required reason) and
        Execute (approved + `can_execute`, second explicit confirmation)
        outside it. Expired and non-decidable proposals show no controls;
        stale/foreign/missing ones collapse to `Proposal not found.` with no
        data. Every action re-reads the proposal and list from the server.
      - `edit` is labelled "Request changes", supersedes with the bounded
        reason and tells the user to ask for a revised proposal in chat; no
        approved payload is mutated in the browser and nothing auto-executes.
