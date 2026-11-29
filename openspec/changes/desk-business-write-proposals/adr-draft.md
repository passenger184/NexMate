## [2026-11-29] Desk business-write proposals: draft-only, session-authenticated, explicit approval

**Status:** Accepted — owner-approved 2026-11-29; appended to the canonical
`DECISIONS.md` ledger. Phase 1A implementation is authorized; production writes
remain denied and Phase 1B-UI remains deferred.

**Decision:** NexMate Phase 1 enables ERPNext business writes only as
**draft create/update proposals** executed by the authenticated Frappe session
user through native ORM permissions. The site kill switch is disabled by
default; the DocType allowlist is empty by default; each allowed DocType has an
empty-by-default **field allowlist**, so an ordinary business field is writable
only when an administrator lists it deliberately. A separate unconditional
protected-field policy hard-denies `status`, `workflow_state`, `naming_series`,
system/audit/parent fields and DocType-specific computed totals, tax, stock, GL
and accounting fields **even if an administrator enables a matching field
rule**. Phase 1 modes are `read_only` and `ask` only; every allowed draft
proposal requires explicit, owner-bound Allow/Deny. Phase 1 **permits** the
proposal owner to decide its own proposal **only on a staging site**; production
requires an independent approver in a future change, so Phase 1 denies
production execution. There is no submit, cancel, workflow transition, delete,
child-table write, automatic approval, guest approval, Administrator bypass,
shared HTTP credential, raw business SQL or arbitrary Python.

A hard production gate exists outside `NexMate Settings`: the effective
environment and a production-approval flag are site configuration, an absent or
unrecognised environment is treated as production, and Phase 1 remains
staging-only. The flag is reserved for a future change that adds an independent
production approver; setting it does not enable Phase 1 production execution.
An administrator cannot enable production writes from the Desk form. State-changing
methods (`ask`, `decide_write_proposal`, `execute_write_proposal`) are POST-only,
because Frappe's CSRF check does not cover GET.

Frappe owns a normalized, immutable proposal and a server-owned approval
snapshot: exact target DocType/docname/action, canonical full field payload,
payload hash, policy/schema versions, policy snapshot hash, expected
`modified`/`docstatus`, permission/`permlevel` precheck summary, conversation
ID and expiry. The browser receives only a bounded display projection and may
submit only `{proposal_id, decision, reason}` to session-authenticated methods.
The three-way decision is `approve`, `edit`, `reject`; `edit` supersedes the
proposal and requires a new proposal/hash/approval, and `reject` returns a
bounded reason to chat.

Policy is evaluated at proposal creation and again immediately before
execution with deterministic `deny > ask > allow` precedence; first match wins
and specificity never overrides deny. Unknown policy, timeout or error denies.
Execution rechecks the live session user, target permission, field-level
`permlevel`, field allowlist, policy, `modified`, `docstatus` and target lock.
Execution uses a unique `(site, actor, idempotency_key)` scope, a single active
target lock, atomic status transitions, stale-target refusal and idempotent
retry. Updates with a known docname reconcile an uncertain outcome by read-back;
**creates whose result name is unknown remain `uncertain` for manual
reconciliation**, because Phase 1 adds no correlation marker to business
DocTypes. No blind replay in either case. Audit is conversation-linked,
append-only, fail-closed, archive-only for retention in Phase 1, and records the
approval snapshot hash and result document/version; an `audit_pending` repair
may change only status and repair metadata.

The session-reachable Frappe M5 business-write path is retired, not merely
deprecated: `create_tool_proposal` accepts code edits only,
`approve_tool_proposal`/`reject_tool_proposal` refuse business-write proposals,
`execute_tool_proposal` refuses them before executor selection, and
`create_proposal` refuses a raw `business_write` call from any legacy method.
The direct inference `/tools/erpnext_write/propose|apply` execution path and the
RAM `apply_write` path are retired too, and the old preview write cards are
disabled in the same phase so no dead control remains. Inference may return a
bounded, non-executing `_write_intent`; Frappe validates it, persists a
proposal and returns `write_proposal`. Inference never executes or holds a
credential that can execute a business write. A server-derived `write_scope`
carries only `schema_version` and `policy_version` — no DocType or field list,
mode, limit or enable flag — and its presence grants nothing.

Client-side form proposals (`form-update-proposals` / `cur_frm.set_value`) are
a separate, non-persisting lifecycle: no `NexMate Tool Proposal`, no server
write, no audit mutation. They must not be used as a hidden write path.

**Context:** The M5 durable proposal/audit shell exists, but its business-write
path is neither approved nor safe. `create_tool_proposal`,
`approve_tool_proposal`, `reject_tool_proposal` and `execute_tool_proposal` are
plain session-whitelisted methods that call `_gateway_context()`, which checks
only that the *site* has `nexmate_service_key` and `copilot_api_base` configured
— the caller never presents the key. So any authenticated user with a CSRF
token can create a `business_write` proposal with an arbitrary payload,
self-approve it, and execute it through `frappe.new_doc`/`doc.save()` with a
single `has_permission` check. There is no policy, field allowlist, approval
snapshot, target lock or expected `modified`/`docstatus`. Desk also has no
approved proposal method, the preview approval cards never call approval, the
business-write contract declares `System Manager`, the execution recheck checks
the proposal DocType rather than the target, idempotency and target locking are
fallback-only, audit failures can be swallowed, and the retired-scope gateway
still says writes and proposals are denied. Five open-source references
(vyogotech/frappe_ai, OpenAI Agents SDK HITL, LangGraph interrupts, Vercel AI
SDK approvals and Claude Code `PreToolUse`/ERPNext ORM patterns) converge on a
server-owned pending call, exact binding, explicit decision, one-time atomic
consumption, revalidation, idempotent execution and correlated audit.

**Alternatives considered:**

- **Keep the M5 service-key proposal path and add a browser card.** Rejected:
  the browser has no service key, and the existing methods do not actually
  require one — they are session-reachable today and bypass policy entirely.
- **Restrict the legacy M5 methods instead of retiring their write branch.**
  Rejected as insufficient: a guarded branch still leaves the pre-normalized
  payload path reachable. The business-write branch is deleted and only code
  edits keep the M5 methods.
- **Use the direct inference write routes with the shared ERPNext API account.**
  Rejected: it cannot identify the browser user, ignores session permissions
  and field-level `permlevel`, and is a service-credential bypass.
- **Auto-approve draft creates/updates by default.** Rejected for Phase 1; the
  reference products offer it, but owner approval must be explicit first. A
  future admin-controlled, per-message-capped mode may be considered.
- **Allow submit/cancel/delete in the same phase.** Rejected: posting,
  workflow and destructive actions require a separate action tier, permissions
  and evidence.
- **Use client-side `cur_frm.set_value` as the write path.** Rejected: it
  changes only unsaved browser state; persistence via Frappe Save remains the
  user's action. It is a complementary preview, not a server proposal.
- **Use LangGraph/agent resumable state as the source of truth.** Rejected:
  Frappe must own the durable proposal; no client-held approval snapshot or
  graph checkpoint.
- **Use sticky “always approve” decisions.** Rejected in Phase 1; per-call
  explicit approval only.

**Consequences:**

- A site administrator must explicitly enable `enable_business_writes`, set
  `business_write_mode=ask`, add at least one `NexMate Write DocType Rule`, and
  add at least one `NexMate Write Field Rule` before any field can be written.
  Default behavior remains read-only. A production site is denied in Phase 1
  even with the site-config environment and approval flag; the flag is reserved
  for a future change that adds an independent production approver. `NexMate
  Settings` alone can never enable production writes.
- Any integration that relied on `create_tool_proposal`/`execute_tool_proposal`
  for business writes stops working and must use the new proposal flow; code
  edits are unaffected. The old preview `/newdoc`/`/editdoc` cards are disabled
  with the route retirement.
- Existing M5 `pending`/`approved` proposals are retired as expired and must be
  re-proposed; they are not silently upgraded into executable proposals.
- `NexMate Settings`, `NexMate Tool Proposal`, `NexMate Audit Entry`, new
  children `NexMate Write DocType Rule` and `NexMate Write Field Rule`, and a
  new `NexMate Write Target Lock` require a normal `bench migrate`; live
  migration remains separately gated on a backup and maintenance window.
- Proposal and audit DocType controllers enforce immutability for ORM paths.
  Audit retention is archive-only in Phase 1; in-place pruning needs a
  separately approved privileged path. Direct database writes remain a
  residual risk until a DB-level constraint/trigger is separately approved.
- Same-owner self-approval is an explicit **staging-only** Phase 1 allowance;
  production remains denied in Phase 1, and separation of duties plus an
  independent production approver need a later approved change.
- A create whose outcome is unknown cannot be reconciled automatically without
  a correlation marker; it stays `uncertain` for manual review.
- Child-table writes are deferred; Phase 1 accepts flat fields only.
- The Phase 1B Vue/Desk UI is deferred until `feat/nexmate-frontend-vue` merges;
  this ADR approves no frontend implementation.
- Release remains **NOT READY**, production writes remain **DENIED/PENDING**,
  and private-data cloud/provider consent remains **NO GRANT**. This decision
  authorizes neither production use nor a live migration on its own.

**Provenance:** Phase 1 scope proposed by the owner's task and the five-reference
research baseline, recorded in this OpenSpec change. Owner-approved 2026-11-29
after the independent Phase 0 judge PASS; appended to `DECISIONS.md`. Phase 0
made no runtime code, DocType, test, migration, commit or push; Phase 1A
implementation is authorized, production writes remain denied, and Phase 1B-UI
remains deferred.
