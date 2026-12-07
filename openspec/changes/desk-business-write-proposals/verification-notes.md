# Verification notes — desk-business-write-proposals (Phase 1A)

Date: 2026-11-29
Worktree: the write-capability worktree (path omitted)
Branch / HEAD: `feat/nexmate-write-capability` at `56566c4`
Scope: tasks 1.1–5.6 only (Phase 1A backend). No commit, push, archive, PR,
migration, live Bench run, model call or production write.

## What was implemented

- **Policy and settings** — new `write_policy.py` (site switch, `read_only` /
  `ask`, DocType and field allowlists, `deny > ask > allow`, policy version
  `2026-11-29.1`, canonical policy snapshot hash, fail-closed evaluation),
  site-config-only environment/production gate, new `NexMate Settings` fields,
  child `NexMate Write DocType Rule` and `NexMate Write Field Rule`
  (empty by default), and the four bounded write limits in `policy_limits.py`.
- **Normalized proposal** — new fields on `NexMate Tool Proposal`
  (schema/policy versions, normalized target/action, canonical field payload,
  diff, validation/permission summaries, expected `modified`/`docstatus`,
  decision/reason/timestamp, idempotency scope, target lock key, approval
  snapshot hash, result and repair fields, `superseded` status), canonical
  full-payload and approval-snapshot SHA256 binding, server-derived
  idempotency scope, new `NexMate Write Target Lock` DocType (unique key,
  control-plane-only permissions), and proposal/audit controller guards.
- **Draft executor** — new `erpnext_write.py`: read-only precheck,
  permission-aware load, explicit Permission Level denial, unconditional
  protected-field policy ahead of the field allowlist, flat-scalar only
  (child tables/attachments/passwords rejected), expected
  `modified`/`docstatus` recheck, native ORM save without
  `ignore_permissions`, update read-back reconciliation for `uncertain`,
  create stays `uncertain`, and a guarded control-plane helper allowlist.
- **Session API** — `get_write_proposal` (GET/POST), POST-only
  `decide_write_proposal`, `execute_write_proposal` and `repair_audit_pending`;
  `ask` is now POST-only. Session identity and `frappe.local.site` only, no
  `_gateway_context` or service key; exact browser inputs and response shapes;
  collapsed lookup errors.
- **Audit** — conversation/snapshot/decision/result fields and actions
  `superseded`/`audit_repaired`; required fail-closed recording on proposal,
  decision and execution paths; production insert failure raises instead of
  silently falling back to a file; append-only controllers; archive-only
  retention (no prune path); System-Manager-only, idempotent
  `repair_audit_pending` that may change only status and repair metadata.
- **Reserved-name adjustment** — the proposal column is `target_doctype`, not
  `doctype`, because assigning `doc.doctype` would change the proposal
  document's own Frappe type. The internal/API contract and validation still
  use `doctype`; the Frappe persistence branch is covered by
  `test_frappe_persistence_branch_round_trips`.
- **Patch artifact** — `patches/retire_legacy_business_write_proposals.py`
  registered in `patches.txt`: duplicate-scope abort, `NULL` (never `""`)
  idempotency backfill, legacy `proposal_schema_version=0`, pending/approved
  legacy rows expired with the recorded reason, no deletion. The patch was
  **not executed**; live migration remains gated by tasks 9.4–9.7.

## Exact commands and results

All commands run from the write-capability worktree using the main
repository virtualenv (`<main-worktree>/.venv/bin/python`) with
`PYTHON_DOTENV_DISABLED=1`, mocked transports, no model or network call.

```text
PYTHON_DOTENV_DISABLED=1 <main-worktree>/.venv/bin/python \
  -m unittest tests.test_write_policy tests.test_write_executor \
  tests.test_write_proposals tests.test_write_api tests.test_write_audit \
  tests.test_write_schema tests.test_durable tests.test_audit_ledger
Ran 180 tests in 0.991s
OK
```

```text
PYTHON_DOTENV_DISABLED=1 <main-worktree>/.venv/bin/python \
  -m unittest discover -s tests
Ran 955 tests in 6.572s (after the round-4 judge remediation)
OK (skipped=1)
```

Pre-change baseline on this worktree: **792 tests** (`OK (skipped=1)`); the
six new suites plus the judge-remediation regressions add 160 tests, and six
existing test files plus the central limits/contracts modules were updated for
the required behaviour changes (POST-only method list, new limit defaults, new
audit actions, System-Manager repair, added modules/DocTypes).

```text
openspec validate desk-business-write-proposals --strict
Change 'desk-business-write-proposals' is valid

openspec validate --changes --strict
Totals: 2 passed, 0 failed (2 items)

openspec validate --specs --strict
Totals: 18 passed, 0 failed (18 items)

git diff --check
(clean; no output)
```

Whitespace scan over every new file (`grep -nE ' +$'`) returned no matches.
Secret scan over the changed/new source (`sk-ant-`, `ghp_`, private-key
headers, API-key assignments) returned no matches. `git status` shows no
change under `frappe_app/public/**`, `frappe_app/erpnext_ai_copilot/hooks.py`,
the Vue worktree, `nexmate-chat-ui`, `ERPNext-AI`, Docker/Compose or `.env`.

## Evidence per task

| Task | Evidence |
|---|---|
| 1.1–1.2 | `tests/test_write_policy.py`; `tests/test_write_schema.py`; extended `tests/test_policy_limits.py` |
| 1.3–1.4 | `tests/test_write_schema.py` (child-table fields/defaults, no default rows); `tests/test_write_executor.py` (unlisted and protected fields) |
| 1.5 | `tests/test_write_policy.py` staging/production/missing/unknown/flag-set cases |
| 1.6 | `tests/test_write_policy.py` (default deny, empty allowlists, mode/action, precedence, exception, bounds, cap 0) |
| 2.1–2.3 | `tests/test_write_schema.py` (schema fields, unique key/index, statuses); `tests/test_write_proposals.py` (normalized creation, exact canonical key set, snapshot binding, approve/edit/reject, supersession) |
| 2.4–2.5 | `tests/test_write_proposals.py` (stale lock reclaim, active-lock conflict, lock release, idempotent replay incl. retry after an update, conflicting same-key calls) |
| 2.6 | `tests/test_write_schema.py` (business-field immutability, transition-owned lifecycle fields, terminal rewrite, repair scope, deletion) |
| 3.1–3.4 | `tests/test_write_executor.py`, `tests/test_write_proposals.py` (create/update, protected categories, child/attachment/password, permlevel, stale, uncertain create/update, no blind replay, no `ignore_permissions` on the target) |
| 3.5 | `tests/test_write_executor.py` (permission matrix modelled as native per-document decisions for User Permission/`if_owner`/DocShare, protected-field rules explicitly enabled, stale, nested values, guarded control writes) |
| 4.1–4.4 | `tests/test_write_api.py` (no gateway context/service key, exact inputs and shapes, POST declarations, owner/site, collapsed errors, no browser creation method) |
| 4.5 | `tests/test_write_api.py` (session, owner/site, extra-field refusal, GET-declaration assertions); CSRF itself is Frappe's framework check and was not exercised offline |
| 5.1–5.4 | `tests/test_write_audit.py`, `tests/test_write_proposals.py` (new fields/actions, production insert failure raises, production query/count failure raises, explicit dev fallback marked pending, attempt-audit rollback before a write, result audit failure → `audit_pending` → repair **only in the explicit file fallback**; Frappe mode raises `audit_unavailable` and relies on request rollback, append-only controllers) |
| 5.5 | Controller docstrings and this note record the direct-DB bypass, deferred DB trigger/constraint and deferred privileged retention prune; no such mechanism is claimed |
| 5.6 | `tests/test_write_proposals.py`, `tests/test_write_api.py` (System-Manager-only, idempotent repair, immutable business fields, `audit_repaired`, repair releases the target lock) |

## Judge remediation — round 1 (2026-11-29)

The first Phase 1A judge verdict was FAIL with 13 blocking findings. Each was
reproduced, fixed in source, and covered by an offline regression:

| # | Finding | Fix and regression |
|---|---|---|
| 1 | Patch queried nonexistent `doctype` | Both predicates now use `target_doctype`; `test_patch_backfills_nulls_and_expires_legacy_rows` asserts the column and the absence of the old predicate |
| 2 | `expected_modified` Datetime broke canonical hashing | Persist naive UTC and normalise to ISO on read; `test_frappe_datetime_expected_modified_round_trips` |
| 3 | Row-lock failures were swallowed | `decide_write_proposal`/`execute_write_proposal` raise `lock_unavailable` and perform no transition/execution; `test_lock_failure_blocks_decision_and_execution` |
| 4 | Stale-lock reclaim deleted unconditionally | Frappe path re-reads owner/expiry under `FOR UPDATE` and deletes only on an exact match; fallback uses a mutex plus owner/expiry compare; `test_stale_lock_reclaim_does_not_delete_a_replaced_lock` |
| 5 | Missing `approved → superseded/conflicting`; approved edit refused | Controller transitions added; `decide_write_proposal` allows edit after approval without mutating the payload; controller helper + direct `validate` tests |
| 6 | GET persisted expiry and audit | `get_write_proposal` is read-only; expiry is enforced only by POST decision/execution; `test_get_is_read_only_and_expiry_is_enforced_on_decision` |
| 7 | Production audit query/count fell through to files | Raise `AuditUnavailable` unless the explicit dev/test fallback is enabled; `test_production_query_and_count_failures_raise` |
| 8 | Post-write audit failure claimed repair state that rollback erased | Frappe mode raises `audit_unavailable` and does not enter `audit_pending`; the request rolls back cleanly. The explicit file fallback keeps its durable `audit_pending` repair state. `test_frappe_result_audit_failure_rolls_back_without_audit_pending`; API message distinguishes the two |
| 9 | Result audit lacked decision reason and fresh recheck | `decision_reason` is passed and `details.permission_recheck` comes from the executor outcome; `test_result_audit_includes_decision_reason_and_recheck` |
| 10 | Whitespace staging accepted; malformed/duplicate rules skipped | Exact `staging` match; enabled malformed/missing/duplicate doctype and field rows make the policy unavailable (deny); four new policy tests |
| 11 | Policy evaluated before idempotency | Existing owner/site-bound scope is resolved and verified before policy; `test_idempotent_replay_survives_writes_being_disabled` |
| 12 | Unknown post-mutation failures reported as `failed` | Mutation-start tracking; known validation/permission failures stay distinct, unknown post-mutation failures are `uncertain` (update read-back still runs); three executor tests |
| 13 | Execution trusted `approved` status; replay skipped hash; controller allowed status-only approval | `_require_execution_approval` requires `decision=approve`, the owner as approver and `decided_at`; hash verification precedes replay; controller requires the matching decision fields. Three tests |

After remediation: **940 Python tests OK (1 skipped)**, focused write/durable
run **167 OK**, strict OpenSpec valid (change, 2 changes, 18 specs), `git diff
--check` clean. No live Bench, migration, browser, container, model, network or
production write was performed.

## Judge remediation — round 2 (2026-11-29)

The second verdict kept five findings open (1, 2, 4, 5, 7 in the round-1
numbering). Fixed and regression-covered:

| Finding | Fix and regression |
|---|---|
| Production audit query crashed on Datetime `modified` | `_timestamp_value()` accepts Frappe Datetime, ISO and numeric values; `test_frappe_datetime_modified_is_queryable` |
| `count_entries()` bypassed the durable-store gate | `_require_durable_store()` at entry; `test_count_fails_closed_without_frappe_or_fallback` |
| Malformed write bounds defaulted/clamped and could widen policy | `strict_write_limit()`: only `None` defaults; malformed, boolean, non-integer, below-minimum and above-ceiling values raise, so `load_policy` returns `None` (deny). `test_write_bounds_*` and `test_malformed_or_out_of_range_write_bounds_deny` |
| `_release_target_lock()` deleted a replacement lock | Frappe release re-reads under `SELECT ... FOR UPDATE` and deletes only on exact owner match; fallback release holds the mutex and compares owner; `test_release_does_not_delete_a_replacement_lock` |
| Post-mutation hook exceptions/submitted controllers reported clean `failed`/`denied` | Once `insert()`/`save()` is entered, every exception and non-draft postcondition goes through `_post_mutation_outcome()`: updates reconcile by read-back, creates stay `uncertain`. Applied-then-validation, applied-then-permission, controller-submitted and applied-update-reconcile tests |

Round-2 evidence: **948 Python tests OK (1 skipped)**, focused write/durable
run **174 OK**, strict OpenSpec valid, `git diff --check` clean. The fakes still
do not model real Frappe request rollback or controller hook timing; that
remains a live gate.

## Judge remediation — round 3 (2026-11-29)

The third verdict kept two findings open:

| Finding | Fix and regression |
|---|---|
| Unreadable write-bound attributes were converted to `None` and widened to defaults | New `_strict_field_value()` treats only a missing attribute as unconfigured; any other read error propagates, so `load_policy` returns `None` (deny). `test_write_bounds_unreadable_field_denies` and `test_unreadable_write_bound_denies_policy` |
| A known non-draft postcondition returned ordinary `uncertain`, allowing the API to return normally and potentially commit a submitted/cancelled document | New executor outcome `rollback_required` (`docstatus_not_draft`). `execute_write_proposal` raises typed `rollback_required`; the API converts it to `frappe.throw`, so the request rolls back. The explicit file fallback restores `approved` and releases the lock instead of pretending a rollback. Genuine unknown post-mutation outcomes remain `uncertain`. Create/update rollback-contract tests and a proposal-level test |

Round-3 evidence: **952 Python tests OK (1 skipped)**, focused write/durable
run **177 OK**, strict OpenSpec valid, `git diff --check` clean. The unused
`_is_validation_exception` helper was removed.

## Judge remediation — round 4 (2026-11-29)

The fourth verdict kept one finding open: a controller that submits/cancels
the document **and then raises** was classified as ordinary `uncertain`.

Fix: the post-mutation exception path now checks the in-memory document's
`docstatus` first; a non-draft value returns `rollback_required`
(`docstatus_not_draft`) instead of `uncertain`. The update read-back path does
the same when `reconcile_update` reports `read_back == "not_draft"`. Genuine
unknown outcomes (no evidence of a non-draft state) remain `uncertain`.

Regressions: `test_submit_then_raise_create_requires_rollback`,
`test_submit_then_raise_update_requires_rollback`,
`test_update_read_back_not_draft_requires_rollback`, plus the existing
proposal-level rollback-required and API error-map tests.

Round-4 evidence: **955 Python tests OK (1 skipped)**, focused write/durable
run **180 OK**, strict OpenSpec valid, `git diff --check` clean.

## Limitations and not implemented

- **No live Bench/Frappe verification.** No `bench migrate`, no DocType
  creation on a site, no browser, no two-user live matrix. All Frappe
  behaviour is exercised against synthetic fakes. Task 9.6 remains open.
- **Frappe transaction rollback is not modelled by the fakes.** The
  post-write audit-failure contract is: raise `audit_unavailable`, let the
  Frappe request roll back the business write and the proposal transition, and
  never claim `audit_pending` in that branch. The explicit file fallback keeps
  the durable `audit_pending` repair path. Proving the real rollback remains a
  live gate.
- **No migration executed.** The patch and DocType JSON are source artifacts
  only. Task 9.1/9.2 checkboxes are deliberately left open because the
  migration sequence (9.3–9.7) is separately gated; the patch has never run.
- **CSRF** is delegated to Frappe (`@frappe.whitelist(methods=["POST"])`);
  offline tests assert the declaration and session identity, not a forged
  cross-site request.
- **Focused legacy-guard run:** 71 tests OK across `tests.test_write_api`,
  `tests.test_durable`, `tests.test_audit_ledger` and
  `tests.test_write_proposals`.
- **Phase 1A security prerequisite completed:** the session-reachable legacy
  Frappe M5 write path is closed — `create_tool_proposal` refuses
  `business_write`, `approve_proposal`/`reject_proposal` refuse retired
  business-write proposals, the `execute_tool_proposal` business-write branch
  is deleted, and `execute_proposal` refuses the retired operation. Negative
  tests are in `tests/test_durable.py` and `tests/test_write_api.py`.
- **Phase 1B is not implemented**: no `write_scope`, no `_write_intent`, no
  `ask()` proposal creation/projection, no `/tools/erpnext_write/*` route
  removal, no preview write-card disablement, no `capabilities.py` change.
  The paragraph above records the Phase 1A handoff state only. **Phase 1B was
  delivered afterwards** (Gate A `b4519df`, Gate B `957fe67`): `write_scope`,
  bounded `write_intent`, `ask()` proposal creation/projection, the retired
  `/tools/erpnext_write/*` routes, preview write-card removal and the
  `capabilities.py` entry are all in `main`.
- **Create uncertainty**: a create whose result name is unknown stays
  `uncertain`; there is no automatic reconciliation, and `reconcile_proposal`
  is the manual entry point (read-back is mandatory before `succeeded`; see
  task 9.7 and the `DEVELOPMENT.md` runbook). Its target lock is held until the
  bounded TTL.
- **Protected-field coverage** is an explicit vocabulary plus per-DocType map,
  not meta-derived computed-field detection. Custom/third-party DocTypes with
  unfamiliar computed fields are not automatically known; an administrator
  must still allowlist fields, so the residual risk is a deliberately listed
  field on a custom DocType, not a broad default.
- **Retention** is archive-only by absence of any prune path; no archive job
  was added. Direct DB writes/`frappe.db.delete` bypass Python controllers; a
  DB trigger/constraint is a separate approved change.
- **No live model/LLM call, no cloud consent, no production write, no
  release approval.** M7 remains closed and authoritative.

## Independent Phase 1A audit — findings and resolution (2026-11-29)

Read-only audit of the uncommitted Phase 1A tree on `56566c4`, with `main` at
`cb2aafd`. Full suite 955 OK (1 skipped), focused write/durable 235 OK, strict
OpenSpec valid, `git diff --check` clean.

### R4 — legacy `business_write` creation (FIXED)

`proposals.create_proposal()` accepted `operation="business_write"` and created
a `pending` row that could never execute (`execute_proposal` refuses it, and
`api.create_tool_proposal` already refused it). Dead-end control records only;
no execution path existed.

Resolution: `create_proposal` now accepts only `code_edit`
(`proposals.py`, operation guard). Business writes exist only through the
validated `create_write_proposal` lifecycle. Regression tests:
`test_legacy_business_write_creation_is_refused` (creation raises) and
`test_legacy_business_write_lifecycle_is_refused` (a pre-existing legacy row
still refuses approve/reject/execute). Two tests that used a `business_write`
proposal only to obtain a correlation id or to prove durable-vs-RAM separation
now use a `code_edit` proposal; their assertions are unchanged.

No compatibility bypass was added: the internal normalized lifecycle is
untouched.

### R1 — migration patch ordering (RECORDED, no code change)

`retire_legacy_business_write_proposals` is registered under
`[post_model_sync]`, so Frappe model sync creates the new columns **and the
unique index on `idempotency_scope` before the patch runs**.

- `idempotency_scope` is a new column, so every legacy row is `NULL`; MariaDB
  permits multiple `NULL`s and index creation succeeds.
- The patch's duplicate-scope abort can therefore only fire when a previous
  partial migration already wrote values — in that case index creation fails
  first with a raw database error, before the friendly message.
- **Required pre-migration check** on any site with prior write rows: run the
  duplicate query and the empty-string count manually, resolve them, then
  migrate. The patch was **not** executed by this change.

### R3 — controller immutability is ORM-only (RECORDED)

`NexMate Tool Proposal` and `NexMate Audit Entry` controllers reject business
field mutation, terminal rewrites and deletion through the ORM. `frappe.db.
set_value`, `frappe.db.delete` and raw SQL bypass them; both controllers state
this limitation. A database trigger/constraint and a privileged retention prune
remain separate future changes.

### R5 — real-Frappe verification still outstanding

Proven only against offline fakes, and required before any staging activation:

1. Frappe request rollback after a post-write audit failure.
2. Controller hook timing (submit/cancel inside `validate`/`on_update`).
3. Live `permlevel` and Role/User Permission semantics.
4. True concurrent lock contention across workers.
5. Uncertain-outcome reconciliation against a real target.
6. Audit durability under rollback and restart.
7. Forged-CSRF request rejection by the framework.

Live activation remains separately gated (tasks 9.4–9.7).

### Phase 1B status

**Not started.** `write_scope`, `_write_intent`, the `ask()` projection, the
dynamic capability and tasks 7.1–7.7 are unimplemented. The audit's rebase
analysis is recorded separately in the freeze commit; the three documentation
conflicts against `cb2aafd` are resolved by preserving both histories.

## Phase 1B Gate A — intent and capability (2026-11-29, uncommitted)

Tasks 6.1–6.5 implemented offline; no live Bench, migration, staging
activation or business write.

- **6.1 `write_scope`** — `api._write_scope_signal()` builds the signal from
  the live policy only when the site is staging, writes are enabled and the
  mode is `ask`; otherwise the envelope omits it. `service/auth.py`
  `validate_write_scope` requires exactly `schema_version` (int 1) and
  `policy_version` (non-empty, ≤64 chars) and rejects extra keys;
  `write_scope` is in `AUTHORIZATION_BEARING_FIELDS`, so an unattributed
  request that supplies it is refused before validation.
- **6.2 `write_intent`** — `OrchestrateRequest.write_scope` and
  `OrchestrateResponse.write_intent` declared under `extra="forbid"`;
  `orchestrator.validate_write_intent` enforces the exact seven keys, action,
  create/update docname rules, ≤50 flat scalar fields, ≤4 KiB per value,
  ≤64 KiB total, ≤500-char reason and 0..1 confidence. `extract_write_intent`
  makes one bounded completion call and returns `None` on any failure; the
  model never supplies identity, site, permissions or policy.
- **6.3 `ask()`** — the final payload's intent is captured privately by
  `_validate_final` and stripped before the response; `_attach_write_proposal`
  requires a current scope, independently re-validates, re-runs `decide_write`
  and calls `create_write_proposal`, then replaces the intent with the design
  §5 projection (all keys, `write_proposal: null` when none). Pre-persistence
  refusals (policy, permission, stale target, protected field, schema) yield
  `null` and preserve the answer; post-insert/audit/projection failures
  propagate so the Frappe request rolls back rather than committing an
  unaudited proposal. No execution path exists in `ask()`.
- **6.4 capability** — `render_capability_answer(mode, write_available=...)`
  adds the draft-write entry only when the scope is present and leaks no
  policy values.
- **6.5 tests** — `tests/test_write_intent.py` (32 tests) plus updated gateway
  and boundary assertions (`write_proposal` is the only new response key;
  `write_scope` is threaded as a keyword).

Transaction finding: `ask()` commits the user turn before inference, so a
pre-persistence refusal leaves the user turn persisted with no proposal and no
duplicate. Post-persistence/audit failures raise (request rollback) rather than
returning a false "no proposal". Covered by the attach tests.

Not started: tasks 7.1–7.7, 8.x finalisation, 9.1–9.7, 10.x.

### Gate A — independent audit remediation (2026-11-29)

The first independent audit returned FAIL with twelve blockers. Each was
reproduced in source and corrected; the suite is now 990 OK (1 skipped).

| ID | Defect | Fix |
|---|---|---|
| 1 | `write_intent` was not an admitted egress purpose, so extraction always failed closed | `config.EGRESS_PURPOSES` and the default grant table now include `write_intent` |
| 2 | The NDJSON final event omitted `write_intent` (Streaming Desk path) | `service/main.py` streaming response now carries it; parity test added |
| 3 | Post-insert/audit/projection failures were converted to `null`, allowing an unaudited proposal to commit | `_propose_from_intent` catches only pre-persistence refusals; audit/persistence/projection errors propagate so Frappe rolls back |
| 4 | The reflected-secret scan ran before the intent was attached | `_validate_final` attaches the intent first, then scans the complete payload |
| 5 | `preview.diff.from` echoed values the caller cannot read at the field's Permission Level | read access is now required before an existing value is included |
| 6 | Extraction declared only `prompt`/`history` while the answer may carry company/live data | `company_content` and `live_result` are now checked as well |
| 7 | An extra completion on every scoped turn, with a 60 s timeout and a retry | extraction is gated on a write cue and a high-confidence answer, with a 20 s timeout and no retry |
| 8 | `write_scope` was emitted with an empty/non-actionable allowlist | `write_policy.has_actionable_rule()` is required |
| 9 | A huge JSON integer for `confidence` raised `OverflowError` | overflow-safe conversion in both validators |
| 10 | Terminal proposals were replayed across turns | replay is status-aware and rechecks schema/permission; rejected/superseded/expired rows are never resurrected (a turn-scoped key was tried and removed as unstable) |
| 11 | Existing `from` values were unbounded | per-value 4 KiB cap and a 64 KiB preview bound before persistence |
| 12 | The authenticated Desk capability text ignored the scope | the write sentence is appended only when the trusted scope is present; output is byte-identical otherwise |

Advisories also applied: the internal Frappe validator now requires an actual
integer `schema_version`.

New regressions: real-egress admission (transport mocked only), streaming
parity, secret-in-intent rejection, read-restricted and oversized existing
values, empty-allowlist scope, huge-int confidence, terminal replay, and
post-persistence error propagation.

Still unverified: real Frappe rollback, controller hook timing, live
`permlevel`/Role Permissions, concurrent locks, real provider latency, and
Desk/Socket.IO delivery. No write was executed.


### Gate A — second audit remediation (2026-11-29)

The second review found seven regressions; all corrected. Focused 317 OK, full
997 OK (1 skipped).

| ID | Defect | Fix |
|---|---|---|
| R1 | Real `erpnext_write.WriteRefusal` denials escaped and aborted the answer | caught alongside `ProposalError`; their codes are in the safe pre-persistence set |
| R2 | Cue regex missed "make/save/correct/register…" and matched read-only "draft" | vocabulary broadened, "draft" removed; synonym and negative tests |
| R3 | Protected-only allowlists counted as actionable | `has_actionable_rule` filters protected fields and (when meta is available) read-only/unsupported types; fails closed without meta |
| R4 | Turn-scoped idempotency used history length (unstable, saturating) | removed; the lifecycle derives a stable key from the canonical intent plus conversation |
| R5 | Manual key could exceed the 128-char lifecycle limit | no manual key is built |
| R6 | Replay recheck failed open when policy could not load | replay now raises `conflicting` when policy is unavailable |
| R7 | The 64 KiB diff cap rejected valid near-limit creates | cap applies to updates only; creates are diff-empty and bounded by the payload policy |

Replay remains status-aware: `pending`/`approved`/`executing`/`succeeded`/
`reconciled` replay; `rejected`/`superseded`/`expired`/`failed`/`denied` raise.


### Gate A — third audit remediation (2026-11-29)

Third review: R4–R7 verified; R1–R3 corrected.

- **R1** — every `erpnext_write.WriteRefusal` is raised by the read-only
  precheck, before any row exists, so the bridge now treats the base class as
  a safe refusal. `submitted_target`, `unknown_field`, `doctype_not_found`,
  `invalid_target` no longer abort the answer.
- **R2** — the cue is a bounded deterministic classifier, not a growing
  regex: an information-question prefix is rejected first; a write then needs
  a direct/polite imperative, a modal request ("can you (please) (kindly) (go
  ahead and) (be able to) …"), "let's …", or a first-person frame with an
  explicit verb ("I wish to", "I'm going to", "I will", "I want you to", "I'd
  like to"). A first-person indefinite object ("a new customer") counts only
  when none of its first three words is a read-only artifact (list, count,
  overview, information, status, report, history, record). The answer is
  never scanned. Tests cover twenty-four positive and sixteen negative
  phrasings.
- **R3** — field writability is action-aware: `set_only_once` is rejected for
  update, so an update-only rule composed of such fields is not advertised.

Focused 317+ OK; full suite re-run below.

### Gate A — final judge verdict and non-blocking residuals (2026-11-29)

Independent judge verdict: **PASS WITH NON-BLOCKING FINDINGS**, after seven
rounds (five FAIL rounds corrected). Gate A is suitable to freeze and commit
with the residuals below tracked as follow-up.

Residual **LOW** findings — all cost at most one optional, non-executing
extraction call, or a missed optional proposal for uncommon phrasing. None
affects authorization, execution, secret handling or persistence:

1. A modal question that contains a write verb later in the sentence ("can you
   show me how to create a DocType?") still passes `_MODAL_RE` and triggers one
   unnecessary extraction call; the prompt is expected to return `NONE`.
2. The read-only artifact vocabulary for first-person indefinite objects does
   not cover every noun ("a breakdown of sales", "a forecast of sales").
3. A few request forms are not recognised ("Can we create…", "Help me
   create…", "I'm looking to create…"); the user must rephrase to get a
   proposal.

Recommended future improvement: a bounded **semantic** intent classifier
rather than further expansion of deterministic regex heuristics. Not
implemented in this commit; classifier behaviour is frozen as audited.

Still unverified (separate gates): real Frappe transaction/permission
behaviour, controller hook timing, concurrent target locks and live provider
latency. No write was executed.

### Gate B — legacy business-write retirement (2026-11-29)

Owner-authorized autonomous completion. Scope: tasks 7.1–7.7 only. No Bench,
migration, dependency install, container, staging/production access or live
ERPNext read/write was performed.

**Backend.**
- `service/main.py`: removed `/tools/erpnext_write/propose` and
  `/tools/erpnext_write/apply`, their four request/response models,
  `_WRITE_REFUSAL_STATUS`, `_write_refusal_as_http`, `_erpnext_http_error`, and
  the now-unused `tools.erpnext` / `tools.erpnext_write` imports. Added
  `RETIRED_LEGACY_WRITE_ROUTES` beside `RETIRED_ERPNEXT_READ_ROUTES`.
- `tools/erpnext_write.py` **deleted** (297 lines): the RAM `_PROPOSALS` dict,
  `propose_write`, `execute_approved_write`, `apply_write`, `_send`, legacy
  credential helper, JSONL audit and payload validation are gone. No inference
  HTTP business-write transport remains.
- `config.py`: removed the five dead legacy write settings
  (`ERPNEXT_WRITE_ENABLED`, `ERPNEXT_ENV_LABEL`,
  `ERPNEXT_WRITE_TTL_MINUTES`, `ERPNEXT_WRITE_MAX_PAYLOAD_BYTES`,
  `ERPNEXT_WRITE_AUDIT_LOG`); no code consumer remained.
- `tests/test_erpnext_write.py` **deleted** (10 tests) and
  `BusinessWriteRealPathTest` removed from `tests/test_hardening.py`
  (4 tests), because their subject was deleted.

**Replacement coverage (5 new tests).**
- `test_chat_boundary.test_retired_write_routes_are_unknown_operations`:
  both paths absent from the route table and OpenAPI, **404** with a valid
  service key, **401** without.
- `test_legacy_replacement`: retired-route 404/401 (same assertions at the
  client level), `tools.erpnext_write` not importable, `service.main` has no
  `erpnext_write_tool`/`erpnext_tool`, no `service/*.py` references
  `execute_approved_write`/`propose_write`/`apply_write`, and no Vue/legacy
  preview source references `/tools/erpnext_write`, `renderWriteCard`,
  `/newdoc` or `/editdoc`.
- `test_u5_read_boundary`: the credential-consumer assertions now prove the
  legacy write module is absent and the read client is retained only for the
  version lookup. Read-only `tools/erpnext.py` is unchanged.

**Vue frontend (task 7.5).** Removed the `/newdoc`/`/editdoc` branches and
their propose calls from `chatStore.ts`, the two advertising hints, the
`WriteCard.vue` component and the `WriteProposal`/`kind:"write"` message
types. `EditCard.vue`, `ApprovalBar.vue` and `DiffViewer.vue` are unchanged;
code-edit proposals keep their path. No durable-write proposal UI was added.

**Legacy preview (task 7.5a, Option B).** Removed the two command handlers,
`renderWriteCard`, and the command advertising from `copilot.legacy.js`; the
harness export list, Desk command/card loops and the old lowercase-action case
were retired. Six assertions were removed with the removed capability
(4 Desk command-refusal pairs, 1 Desk write-card render, 1 lowercase write
action). Two replacement checks assert that `/newdoc` and `/editdoc` are
unknown commands, make zero fetches and render no approval bar.
Harness: **134 PASS / 0 FAIL** (138 − 6 + 2).

**Scope.** `proposal.md` now records the owner-approved Gate B UI exception and
keeps every other exclusion (hooks, DocTypes, patches, migrations, durable
Frappe policy/executor, Docker, durable-write UI).
`SECURITY.md`, `ARCHITECTURE.md` and `README.md` were reconciled: the legacy
`ERPNEXT_WRITE_ENABLED` safeguard and RAM executor descriptions are retired and
replaced with the draft-only, Frappe-side lifecycle.

**Verification (offline, project `.venv`, dotenv and bytecode disabled).**
- Focused Gate A/B suite (8 modules): **318 tests OK** (317 + the new route
  test).
- Full discovery: **989 tests OK (1 skipped)** — 998 − 14 removed with their
  subject + 5 replacements.
- Legacy harness: **134 PASS / 0 FAIL**; `node --check` clean on both files.
- Strict OpenSpec: change valid; changes 3 passed / 0 failed; specs 18
  passed / 0 failed.
- `git diff --check` clean; secret scan clean.

**Compiled assets.** No Vue build output is tracked: `public/preview/copilot.js`,
`public/preview/copilot.css` and `public/dist/` are gitignored. The only tracked
bundle is the legacy IIFE, which was edited directly and syntax-checked. A
production `yarn build` was not run because `frappe_app/node_modules` is absent
and installing is not authorized; a future build regenerates the gitignored
preview assets from the updated Vue sources.

**Skipped / not verified.** Vitest (dependencies absent), live Frappe
permissions/transactions/rollback, audit durability, concurrent locking,
migration preflight and any staging/production behavior. Production writes
remain DENIED/PENDING; no write was executed.

### Phase 1B-UI — read-only durable proposal card (2026-11-29)

Owner-authorized milestone: proposal **visibility** only. Decision/execution
controls, a proposal list endpoint and `cur_frm` integration remain later gates.

**Contract.** The card renders exactly the `ask()` `write_proposal` projection
documented in design §5 (`proposal_id`, `conversation_id`, `schema_version`,
`policy_version`, `status`, `action`, `doctype`, `docname`, `reason`,
`expires_at`, `preview.fields|diff|validation`, `decision`,
`decision_reason`, `can_decide`, `can_execute`). No field is invented; absent
or malformed projections render no card.

**Implementation.**
- `frontend/src/components/WriteProposalCard.vue` — read-only: status label,
  target, notice, fields, update diff, warnings, reason, expiry, decision and
  proposal id. Hostile values are text-interpolated; there is no `v-html`, no
  button, no form and no fetch.
- `frontend/src/lib/writeProposal.ts` — strict shape guard, expiry derivation
  for an undecided proposal, and display formatting.
- `frontend/src/services/chatStore.ts` — after the authoritative final answer,
  attaches the card only when the guard accepts `write_proposal`.
- `frontend/src/lib/types.ts`, `Message.vue`, `styles/copilot.css` — typed
  projection, card branch and scoped card styles.
- Code-edit cards (`EditCard`/`ApprovalBar`/`DiffViewer`) are unchanged.

**Verification (offline).**
- Vitest: **178 tests / 16 files PASS**, including
  `write-proposal-card.spec.ts` (pending, approved, rejected, superseded,
  derived expiry, hostile values, malformed projection, no controls, store
  integration, `role="group"` label).
- `vue-tsc --noEmit` PASS.
- Production build: `yarn 1.22.22` from `yarn.lock`, Vite 8.4.0, 44 modules;
  `copilot.bundle.B1i12-wg.js` (145.53 kB) + `copilot.bundle.B8dweg5d.css`
  (26.52 kB); preview copies identical; hook-manifest assertion passed; the
  bundle contains the new card and no retired `/newdoc`/`erpnext_write`
  strings. Build output is gitignored.
- Build-config warning removal: `inlineDynamicImports` is redundant under
  Vite's single-entry IIFE `codeSplitting: false`; removed from `vite.config.ts`
  and the IIFE test config, and the config-loader extension warning fixed with
  an explicit `.ts` import. The build is warning-free.

**Real-Frappe integration suite (prepared, not run).**
`frappe_app/erpnext_ai_copilot/tests/test_live_write_lifecycle.py` covers owner
and site binding, real role/DocType permission denial, audit-failure rollback,
request rollback after a post-write failure, idempotent replay, concurrent
execution of one proposal, target-lock serialization, uncertain reconciliation
and audit append-only enforcement. It is skipped unless
`NEXMATE_LIVE_FRAPPE=1 NEXMATE_LIVE_SITE=<site>` is set inside a Bench, and it
refuses a site without the staging write policy instead of reconfiguring it.
**Not run:** the standing milestone authorization forbids migration and
service restart, and no disposable site is already migrated and configured.
This is an infrastructure gap, not an application result.

**OpenSpec.** `fix-metadata-projection-null-contract` was fully checked and
verified (189 focused tests: `test_doctype_schema_policy`, `test_gateway_metadata_dispatch`, `test_u5_read_boundary`, `test_erpnext_read_adapter`) and archived with its spec deltas applied.
`migrate-desk-ui-to-vue` task 0.13 (pre-approval STOP) is annotated as
superseded; 2.15 legacy-IIFE removal remains deliberately deferred.
`desk-business-write-proposals` 8.x, 9.1–9.3, 9.7 and 10.1–10.3 are closed with
evidence; 9.4–9.6 remain blocked and 10.4 remains a separate lifecycle.

**Residual risk:** real Frappe permissions, DB concurrency, transaction
rollback and audit durability are **not verified** by this milestone. The
prepared suite is the next step once a disposable migrated site is authorized.

### Live Frappe verification (2026-11-29) — disposable site

Environment: dedicated Docker Compose project `nexmate_live_verify`, site
`nexmate-live.localhost`, Frappe 16.31.0 / ERPNext 16.33.0, MariaDB 11.8,
app 0.1.0 from this working tree, port 8099. Dedicated volumes, network and
credentials; no production/staging site or data was touched. Test users:
`nexmate.it.owner` (Sales User, proposal owner), `nexmate.it.other` (no
business role), `nexmate.it.writeonly` (temporary custom role with write but
no read, used by the read-denial test), plus a temporary permlevel-1 probe
field on Customer. Administrator is used only for fixtures. All fixtures,
users, role, DocPerm, custom field, Customers and locks are removed after the
run.

**Defects found by live execution and fixed**

1. **Nested child table unsupported.** `NexMate Write DocType Rule.write_fields`
   was a child table inside a child table. Frappe 16 explicitly forbids this
   (`TABLE_DOCTYPES_FOR_CHILD_TABLES = {}`), so the policy never saw field
   rules and every proposal was denied. Field rules are now a direct child of
   `NexMate Settings` (`business_write_field_rules`) with their own
   `target_doctype`; `write_policy._build_rules`, `validate_rule_config`, the
   Settings controller, schema tests and the live fixture were updated. The
   old nested field is removed. This is a storage-shape fix; policy precedence,
   allowlisting semantics and authorization are unchanged.
2. **Wrong permission keyword and opt-in read check.** `erpnext_write` called
   `frappe.has_permission(..., docname=...)`; Frappe's keyword is `doc`, so the
   update precheck always raised `permission_denied`. A second live finding was
   that Frappe 16's `get_doc` only checks read permission when
   `check_permission` is supplied, so a write-allowed/read-denied user could
   see existing values in the diff. All three update paths now call
   `get_doc(..., check_permission="read")` and check write with `doc=doc`; the
   fake models the opt-in exactly. Regressions cover read-denied/write-allowed
   precheck and execution (no existing value in the refusal) and a revoked-read
   reconciliation result.
3. **Fresh-site Desk loop (environment, not app).** The new site's
   `desktop:home_page` was `setup-wizard`, so `/desk` bounced between the
   wizard and the desk. Set to `desk`; the real Desk then loaded. This was a
   disposable-site setup defect, not a NexMate behavior.

**Live lifecycle suite — 11/11 PASS**

`frappe_app/erpnext_ai_copilot/tests/test_live_write_lifecycle.py`, run from
the Bench with `NEXMATE_LIVE_FRAPPE=1`:
owner/site binding on read and decision (including a wrong-site value); role
permission denial before a write; read-denied/write-allowed denial with no
existing value in the refusal; permlevel field denial for the owner role (custom
permlevel-1 probe field, allowlisted, refused with `permission_level_denied`);
audit-failure rollback of
proposal creation; post-write rollback leaving no Customer and an approved
proposal; idempotent replay (one Customer); two concurrent callers on one
proposal (both safe `succeeded` responses, exactly one Customer and one
`execution_attempt` audit row); target-lock serialization of two updates (one
`succeeded`, one `denied`, one document); uncertain outcome then explicit
reconciliation; audit entries append-only (delete refused).

**HTTP boundary — 22/22 PASS** (host script against the same site):
Administrator session login; owned conversation; `ask()` returns a real
`write_proposal` (`pending`, `create`, `Customer`, fields, no `write_intent`);
missing-CSRF POST refused; GET refused; foreign logged-in user refused on
`get_write_proposal`; approve; idempotent replay projects `approved`; a second
intent rejects and projects `rejected`.

**Browser — real Desk with the built bundle**
- Logged-in Desk loaded on `http://nexmate-live.localhost:8099/desk`; the
  NexMate drawer is the real Vue bundle from `sites/assets/erpnext_ai_copilot`.
- Asked “create a customer named NexMate Browser Acme”: answer and card
  rendered (`pending`, `create Customer`, `customer_name`, reason, expiry,
  `NMTP-…`), zero buttons and zero forms inside the card, answer visible.
- Approved the proposal in Frappe and replayed the same intent: the card
  projected `approved`, with decision and the same proposal id, still zero
  controls.
- Hostile value `<img src=x onerror=window.pwned=1>` rendered escaped
  (`&lt;img`), no `img` element, `window.pwned` undefined.
- Screenshots retained in the disposable site's artifacts directory (outside
  the repository): `desk-proposal.png`, `desk-approved.png` and
  `desk-replay-after-reject.png`; the latter shows the stale pre-decision card
  plus the correctly card-less replay.
- Terminal states are **not replayable by design**: after rejecting
  `NMTP-16374`, the same intent returned `write_proposal: null` (the gateway
  refuses to resurrect a terminal decision), so the browser correctly showed a
  new answer without a card. Rejected/superseded/expired rendering is covered
  by the Vitest card tests; pending and approved are live-rendered. A stale
  card is not live-updated after a decision made on another surface — decision
  controls/list refresh remain deferred (task 10.5).
- Console/network: the app itself reported no NexMate JS errors. The fresh
  Desk site still requests `/undefined` as an image (Frappe Desk cosmetic) and
  socket.io fails origin/auth (`Unauthorized: fetch failed`); chat falls back
  to the buffered response, so the answer and card work. **Realtime delivery is
  not verified on this site.**

**Evidence bounds (explicit).** The rollback tests call `frappe.db.rollback()`
in the test after the app raises; they prove no write/executing transition is
committed and that the surviving proposal is approved, but Frappe's real
request-wrapper rollback is not itself exercised. The uncertain test injects an
`uncertain` executor outcome rather than producing an ambiguous network/
controller failure. Audit append-only is proven through the ORM controller;
raw DB writes/`frappe.db.delete` remain the documented bypass. The concurrency
test is two real threads with separate connections, not a multi-process Bench
worker test. Inference was a deterministic stub, so NLU/generation is not
claimed. Realtime delivery on 8099 failed socket.io origin/auth and the chat
used the buffered fallback; that is not a NexMate claim.

**Migration and schema.** `bench --site nexmate-live.localhost migrate` exited
0 on the **newly created** disposable site (no pre-existing data, so no
pre-migration backup applied; task 9.4 stays open for any existing site). All
NexMate DocTypes exist; the proposal `idempotency_scope` unique index is
present; no production/staging migration was run. The existing 8081 test Bench
was not migrated or modified.

**Not evidence.** The inference side was a deterministic stub returning a
bounded `write_intent` for a create-customer question (Ollama was unreachable
and LiteLLM returned 401). This proves the real Frappe gateway/control plane,
policy, executor, proposal and card, not NLU or generated-answer quality.

## Offline proposal-inbox verification (2026-12-07)

Task 10.5 was implemented and locally tested on
`p2-5-write-decision-ui` (base `84ee77a`). This is **offline evidence only**;
the earlier live Desk captures above predate the decision/execution controls.

- `list_write_proposals` is POST-only with an exact `{cmd}` input allowlist,
  session-derived actor/site, `pending`/`approved` only, newest first, 50 max
  and the exact bounded projection. `tests/test_write_api.py` covers the
  declaration, guest refusal, input allowlist, ownership/site filtering,
  projection keys with no raw fields, empty shape, filter, ordering/cap,
  unreadable-row skip and that it never decides or executes.
- Frontend `proposal-inbox.spec.ts` covers the Desk-only POST transport, exact
  restoration, the read-only card with zero buttons/forms, approve without a
  reason, required bounded reasons for request-changes and reject, no execute
  after a decision, execute only for `approved` + `can_execute` after a second
  confirmation, no controls for expired proposals, the collapsed
  "Proposal not found." path, extra-key list entries being dropped, and the
  panel's absence from `preview.html`.
- Commands: `/home/nexmate/NexMate/.venv/bin/python -m unittest
  tests.test_write_api` → 26 OK; `python -m unittest discover -s tests` →
  1077 OK / 1 skipped; `corepack yarn test` → 196/196; `corepack yarn
  typecheck` clean; `corepack yarn build` → 47 modules; strict OpenSpec 5/0
  changes and 18/0 specs.
- Not verified: a live Desk inbox run, a real decision/execution on 8099, the
  live write lifecycle, multi-process concurrency, migration/rollback and CI.
  Inference was not involved: the inbox uses only session-authenticated Frappe
  methods.

### Review follow-ups (2026-12-07)

After both independent reviews returned PASS with non-blocking findings, the
inbox read was tightened: `list_write_proposals` omits any row that is not a
normalized business-write proposal (`operation == "business_write"`,
`proposal_schema_version == 1`), and `list_proposals` now takes `statuses` and
`limit`, applies them in the Frappe query (`status in`, `order_by "expiry
desc"`, `limit_page_length`) and the fallback slice, and re-raises a Frappe
query failure (logged as `proposal_list_query_failed`) so the API's bounded
"Proposals are unavailable right now." message is reachable. The inbox reports
a failed compensating list re-read with its own text, and the row label trusts
the server's `can_decide` over a skewed client clock. Refreshed offline
evidence: 28 focused API tests, 1082 Python OK (1 skipped), 198/198 Vitest in
17 files, `vue-tsc` clean, 47-module build, strict OpenSpec 5/0 changes and
18/0 specs. Still offline only; no live decision/execution, migration, CI or
deployment.
