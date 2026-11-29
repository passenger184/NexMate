# Design — desk-business-write-proposals

## 0. Baseline, scope and authority

Baseline: `56566c4` on `feat/nexmate-write-capability`. The
`drawer-ui-upgrade` and `retire-chat-only-developer-capability-model` changes
are archived at this baseline; `fix-metadata-projection-null-contract` remains
active and complete. The active parallel worktree is
`/home/passenger/nexmate-frontend-vue` (Vue asset/frontend migration); this
change does not touch it, `nexmate-chat-ui`, `ERPNext-AI`, Docker, or any
`frappe_app/public/**` / `hooks.py` path.

This is a Phase 0 planning artifact. It creates no runtime code, DocType JSON,
test, migration, commit or deployment. The canonical ADR draft is
`adr-draft.md`; it is ready for `DECISIONS.md` after owner approval.

Phase 1 is deliberately narrow: **draft create/update only, explicit
owner-bound approval, Frappe session identity, native ORM, no auto-approval,
no submit/cancel/workflow/delete/child tables**. Phase 1B-UI is deferred until
the Vue frontend merges; only the backend contract is specified here.

### Locked decisions

- Draft `create`/`update` only; `docstatus = 0`; no submit, cancel, workflow
  transitions, delete, or business child-table writes (the allowlist DocTypes
  are Frappe child tables, not business row writes).
- Explicit owner-bound Allow/Deny for every proposal; Phase 1 **permits** the
  proposal owner to decide (self-approval) **only on a staging site**. Phase 1
  production execution remains denied pending a future independent approver;
  separation of duties is a later change; no automatic approval.
- Site kill switch disabled by default; empty-by-default DocType **and field**
  allowlists.
- Hard staging/production gate in site configuration; `NexMate Settings` alone
  cannot enable production writes.
- Frappe session identity and native business-ORM permissions
  (`ignore_permissions=False`); guarded `ignore_permissions=True` is confined
  to NexMate control DocTypes; no raw SQL for business data; no shared HTTP
  credentials; no guest links; no Administrator bypass.
- Immutable server-owned approval snapshot and full-payload hash binding.
- Fresh permission, `permlevel`, policy, field-allowlist, `modified` and
  `docstatus` checks immediately before execution.
- Idempotent execution; automatic target read-back on `uncertain` only when the
  target docname is known (updates); creates require manual reconciliation.
- Append-only, fail-closed, conversation-linked audit with archive-only
  retention in Phase 1 and a defined `audit_pending` repair transition.
- State-changing methods are POST-only.
- Change C (`form-update-proposals`, `cur_frm.set_value`) remains a separate
  non-persisting lifecycle.
- Never weaken existing gateway security as a shortcut.

## 1. Phase split

### Phase 1A — Frappe-native write foundation

Deliverables, no Desk UI:

- `write_policy.py` with settings-backed `read_only`/`ask`, empty DocType and
  field allowlists, site-config production gate, deny-first evaluation and
  fail-closed behavior.
- Normalized proposal schema/versioning and server-owned snapshot.
- `erpnext_write.py` draft create/update executor with permission, field
  allowlist and version checks.
- Idempotency, target lock, stale and uncertain handling.
- Session-authenticated `get_write_proposal`, `decide_write_proposal`,
  `execute_write_proposal` methods, POST-only for state changes (usable by
  tests/bench; no browser card yet).
- Retirement guards on the M5 `create`/`approve`/`reject`/`execute` proposal
  methods for `business_write`.
- Audit immutability/fail-closed changes and DocType controller guards.
- Offline tests against the existing M5 fakes plus live tests gated on a Bench
  mount swap.

### Phase 1B-Backend — bounded intent and dynamic capability

- `orchestrator.py` may return a bounded, non-executing `_write_intent`.
- `service/main.py` carries `write_scope` into `/orchestrate` and returns the
  bounded `write_intent` in the final response; no execution.
- `api.ask()` validates intent in Frappe, applies policy/permission/schema,
  persists a proposal, and returns the public `write_proposal` projection.
- `capabilities.py` advertises writes only when `write_scope` is present.
- Legacy direct inference/RAM write bypasses are retired, and the old preview
  `/newdoc`/`/editdoc` approval cards are disabled in the same phase those
  routes are removed so no dead control remains.

### Phase 1B-UI — read-only visibility delivered

The merged Vue UI renders the exact `ask()` `write_proposal` projection in a
read-only card (owner-authorized visibility milestone). The card has no
decision/execution control, no proposal list/restore and no `cur_frm`
integration; those remain deferred. This change does not modify
`specs/nexmate-chat-ui/spec.md`; the card touches only the files listed in the
Phase 1B-UI task.

## 2. Write policy (`write_policy.py`)

### Settings

Add to `NexMate Settings`:

| Field | Type/default | Purpose |
|---|---|---|
| `enable_business_writes` | Check, default `0` | Site kill switch. Off → every write decision is `deny`. |
| `business_write_mode` | Select `read_only`, `ask`; default `read_only` | Phase 1 modes only. `ask` still requires every proposal. No auto mode. |
| `business_write_doctype_rules` | Table → `NexMate Write DocType Rule` | Empty by default. Only listed DocTypes/actions may be proposed. |
| `max_write_fields` | Int default `50`, ceiling `100` | Field-count bound. |
| `max_write_bytes` | Int default `65536`, ceiling `131072` | Canonical payload bound. |
| `business_write_ttl_minutes` | Int default `15`, range `1..60` | Proposal expiry. |
| `business_write_auto_approve_cap` | Int default `0`, ceiling `10` | Reserved future ceiling. Phase 1 never auto-approves; `0` is enforced. |

Production gate — **site configuration only, never these Settings**:

| Site config key | Default | Purpose |
|---|---|---|
| `nexmate_write_environment` | absent → treated as `production` | Effective environment. Only exact `staging` enables staging behaviour; absent, unknown or any other value is treated as production. |
| `nexmate_production_writes_approved` | absent → false | Set only by an operator after a recorded `DECISIONS.md` production-write approval. Absent/invalid → production writes denied. |

Both are read from `frappe.conf`, are not editable through `NexMate Settings`,
and are not exposed to the browser. Phase 1 is **staging-only**: the effective
Phase 1 gate is `environment_is_staging` ANDed with the Settings switch, `ask`
mode and the allowlists. `nexmate_production_writes_approved` is read and
reserved for a future approved change that adds an independent production
approver; it does not enable Phase 1 production execution. `NexMate Settings`
alone can never enable a production write. A staging rename to production
denies everything, loudly, even when the flag is set.

New child `NexMate Write DocType Rule`:

| Field | Type | Purpose |
|---|---|---|
| `target_doctype` | Link → DocType | Exact allowed DocType. |
| `allow_create` | Check, default `0` | Draft create permission. |
| `allow_update` | Check, default `0` | Draft update permission. |
| `enabled` | Check, default `1` | Per-row disable. |

New child `NexMate Write Field Rule`, a **direct child of `NexMate Settings`**
(Frappe 16 forbids a child table inside a child table), keyed by
`target_doctype`:

| Field | Type | Purpose |
|---|---|---|
| `target_doctype` | Link → DocType | The DocType rule these fields belong to. |
| `fieldname` | Data (validated against meta) | Exact writable field. |
| `allow_create` | Check, default `0` | Writable on draft create. |
| `allow_update` | Check, default `0` | Writable on draft update. |
| `enabled` | Check, default `1` | Per-row disable. |

This is the field allowlist, not a hint: the executor rejects any field not
explicitly listed, in addition to the meta-derived denials. A DocType rule with
no field rows permits no fields. The allowlist is necessary but not sufficient:
an unconditional protected-field policy is applied before allowlist admission
and cannot be overridden by a field rule. It hard-denies `status`,
`workflow_state`, `naming_series`, `docstatus`, `amended_from`, ownership/audit/
parent fields, and a DocType-specific protected map of computed totals, taxes,
stock, GL and accounting fields for every allowlisted DocType. Tests SHALL
explicitly enable protected rows and prove they are still rejected. Other
non-protected fields require an explicit enabled rule. Child-table fields are
out of Phase 1 scope, so no row-shaped payload can be submitted at all.

The allowlist rows are administrator-only; the browser never receives the full
allowlist in a writable form. `write_scope` exposes only the availability signal
above — no DocType or field list, never authority.

### Decision model

`WritePolicyDecision` is a frozen value:

```
decision: "deny" | "ask" | "allow"
code: bounded machine code
rule_id: stable rule identifier
policy_version: "2026-11-29.1"
```

Phase 1 `decide_write()` never returns `allow`. Future auto-approval must be an
explicit administrator mode and must still pass the same execution checks.

### Precedence (first match wins; specificity never overrides deny)

1. **DENY**
   - the effective environment is not exactly `staging` (Phase 1 is
     staging-only; production remains denied even when the approval flag is set).
   - `enable_business_writes` false, missing, unreadable, or invalid.
   - `business_write_mode` is `read_only` or unknown.
   - empty/missing/malformed DocType allowlist; DocType not listed; action not
     enabled.
   - empty/missing field allowlist for that DocType; field not listed; field
     not enabled for the action.
   - action not exactly `create`/`update`.
   - create with non-empty `docname`; update without `docname`.
   - system/derived fields, read-only fields, child-table fields, or fields
     above the caller's `permlevel`.
   - field count/bytes/rows/type bounds exceeded.
   - actor/site missing, Guest, mismatched, or policy timeout/error.
   - Phase 1: any future auto-approval request (`business_write_auto_approve_cap`
     is not used; `allow` remains unreachable).
2. **ASK**
   - A listed DocType/action passes all denials and the proposal is a draft
     create/update. Every Phase 1 allowed write is `ask`.
3. **ALLOW**
   - Reserved only; not reachable in Phase 1. Any code path returning it must
     be treated as `deny` until a future approved change.

Evaluation happens at **proposal creation** and **execution**. The execution
re-evaluates the same policy plus fresh target state/permissions. Unknown rule,
exception, timeout, or version mismatch → `deny`; no default allow.

### Policy versioning

`POLICY_VERSION = "2026-11-29.1"` is stored on every proposal. The canonical
snapshot also stores a `policy_snapshot_hash` over the effective environment,
mode, enabled DocType/action and field rules, field/byte bounds and TTL. A
policy change after approval invalidates execution unless the new policy still
returns `ask` and the snapshot hash matches the stored approval snapshot. The
stricter behavior is chosen: a changed policy requires a new proposal.

## 3. Proposal schema and server-owned snapshot

`NexMate Tool Proposal` retains the existing M5 fields for compatibility and
adds:

| Field | Type | Purpose |
|---|---|---|
| `proposal_schema_version` | Int, default `1` | Contract version. |
| `policy_version` | Data | Policy version at creation. |
| `policy_snapshot_hash` | Data | Hash of effective policy. |
| `conversation_id` | Data | Owner-checked conversation link. |
| `doctype` | Data | Exact target DocType. |
| `docname` | Data | Exact name; empty for create. |
| `action` | Select `create`, `update` | Draft action only. |
| `field_payload` | Long Text/JSON | Exact canonical intended field object. |
| `field_diff` | Long Text/JSON | Human-readable `from`/`to` list; update only. |
| `validation_summary` | Long Text/JSON | Bounded precheck summary. |
| `expected_modified` | Datetime | Target `modified` at proposal time; empty for create. |
| `expected_docstatus` | Int | Expected target docstatus (`0`). |
| `permission_summary` | Long Text/JSON | Which permissions/fields were checked, no secrets. |
| `decision` | Select `approve`, `edit`, `reject` | Explicit verdict; empty while pending. |
| `decision_reason` | Small Text | Bounded user reason; audit/chat. |
| `decided_at` | Datetime | Verdict timestamp. |
| `idempotency_key` | Data | Server-derived key. |
| `idempotency_scope` | Data, unique | `sha256(site, actor, idempotency_key)`. |
| `target_lock_key` | Data, indexed | `sha256(site, doctype, docname-or-<new>)`. |
| `approval_snapshot_hash` | Data | Hash of the full frozen snapshot. |
| `result_docname` | Data | Created/updated document. |
| `result_docstatus` | Int | Expected `0`. |
| `result_modified` | Datetime | Post-write version for read-back. |

`payload_hash` remains the exact canonical payload hash and is included in the
snapshot. `payload`, `diff_preview`, `target`, `preconditions` remain readable
for legacy rows but new writes populate the normalized fields; new executors
never infer target/action from free-form text.

Implementation note (Phase 1A): the target DocType column is
`target_doctype`, because `doctype` is a reserved `frappe.model.Document`
attribute and assigning it would change the proposal document's own type.
The internal record, API projection and validation contract still use the
key `doctype`.

### Canonical hash

```
canonical = {
  "schema_version": 1,
  "policy_version": "...",
  "operation": "business_write",
  "action": "create|update",
  "doctype": "...",
  "docname": null | "...",
  "fields": <canonical JSON>,
  "reason": "...",
  "expected_modified": null | "UTC ISO",
  "expected_docstatus": 0,
  "conversation_id": null | "..."
}
payload_hash = sha256(canonical_json(sort_keys=True, separators=(",", ":")))
approval_snapshot_hash = sha256(canonical_json({
  "payload_hash": payload_hash,
  "policy_version": policy_version,
  "policy_snapshot_hash": policy_snapshot_hash,
  "permission_summary": permission_summary,
  "validation_summary": validation_summary
}))
```

`approval_snapshot_hash` is computed before approval and stored. The browser
never submits it back as authority.

## 4. Permission and field boundary

Execution is in the Frappe request process under `frappe.session.user`.
`Administrator` is not exempt and is not specially allowed: it passes through
the same policy, field allowlist, `permlevel` and target checks as any other
session user, so there is no Administrator bypass in either direction.

1. `frappe.has_permission(doctype, ptype="create")` for create.
2. For update, `frappe.get_doc(doctype, docname, check_permission="read")`
   **before any field value is read** — Frappe 16's read check is opt-in, so
   it is requested explicitly — then `frappe.has_permission(doctype,
   ptype="write", doc=doc)`.
3. Reconciliation uses the same read-checked `get_doc` and returns
   `permission_denied` rather than a confirmed result if read access was
   revoked.
4. No `set_user`, `ignore_permissions`, raw SQL or shared HTTP client for
   business data.
5. For every field:
   - reject it first if it is in the unconditional protected set (`name`,
     `owner`, `creation`, `modified`, `modified_by`, `docstatus`, `idx`,
     `parent`, `parentfield`, `parenttype`, `amended_from`, `_user_tags`,
     `_comments`, `_assign`, `_liked_by`, `status`, `workflow_state`,
     `naming_series`) or the DocType-specific protected computed map; a field
     rule cannot override this;
   - must appear in that DocType's `NexMate Write Field Rule` rows, enabled for
     the action; an unlisted non-protected field is denied even if meta allows it;
   - must exist in `frappe.get_meta(doctype)` and be writable;
   - reject if `df.fieldtype` is a layout/system type not allowed, and reject
     every `Table`/`Table MultiSelect` field (child tables are out of Phase 1);
   - reject `df.read_only` and `df.set_only_once` (for update);
   - if `df.permlevel > 0`, require `doc.has_permlevel_access_to(fieldname,
     df, "write")`; otherwise raise explicit `permission_level_denied`; never
     let Frappe silently reset the value.
6. Execute with `frappe.new_doc`/`frappe.get_doc`, `doc.update(fields)`,
   `doc.insert()` or `doc.save()` **without** `ignore_permissions`, then assert
   `doc.docstatus == 0`.
7. Never write computed totals, taxes, stock ledger, GL entries, status,
   naming series or workflow state; let ERPNext controllers calculate them.
   The unconditional protected-field policy (system/workflow/naming fields plus
   a DocType-specific computed map) rejects those fields before the allowlist is
   consulted; the allowlist only admits non-protected fields and cannot
   override the protected policy.

`ignore_permissions=True` is forbidden **for the business target only**. The
NexMate control DocTypes (proposal, audit entry, DocType rule, field rule,
target lock) are written by Frappe through guarded helpers, because an ordinary
user must be able to create a proposal it cannot edit directly; the existing M5
code already does this (`proposals.py:452`, `:545`; `audit.py:197`). Those
helpers are limited to an explicit NexMate DocType allowlist, take no target
DocType or field payload, and are covered by a test asserting the business
target is never written with `ignore_permissions=True`.

During proposal creation, run the same checks against a **read-only** target
snapshot and store a bounded `permission_summary`/`validation_summary`; do not
mutate the target. During execution, repeat all checks; never trust the
proposal-time result.

## 5. Session-authenticated Desk API

All methods use standard Frappe session authentication and CSRF. They use
`_authenticated_user()` and `frappe.local.site`; they do **not** call
`_gateway_context()`, read `nexmate_service_key`, or accept actor/site fields.

State-changing methods SHALL be declared `@frappe.whitelist(methods=["POST"])`:
`decide_write_proposal`, `execute_write_proposal` and `ask` (which can create a
proposal). A bare `@frappe.whitelist()` accepts GET, and Frappe's CSRF check
does not cover GET, so a crafted link could otherwise decide or execute with the
victim's session. `get_write_proposal` is read-only and may accept GET or POST.
A GET to a POST-only method SHALL be refused by Frappe before any handler body
runs, and tests SHALL assert that.

### `get_write_proposal(proposal_id: str) -> dict`

- Owner/site checked.
- Returns the bounded `write_proposal` projection plus lifecycle/result
  metadata; never the full internal snapshot, key or raw exception.
- Refuses malformed/foreign/missing IDs with one collapsed error.

### `decide_write_proposal(proposal_id: str, decision: str, reason: str | None = None) -> dict`

- Browser input exactly `{proposal_id, decision, reason}`; `decision` is
  `approve`, `edit`, or `reject`; reason is optional, trimmed, max 500 chars,
  no control characters, never interpreted as instructions.
- `approve` → `approved`, one-shot; `edit` → `superseded` and
  `requires_new_proposal: true`; `reject` → `rejected` with feedback.
- Atomic owner-checked transition; replay/second click returns the existing
  terminal decision, not a second execution.
- Returns:
```
{
  "proposal_id": "NMTP-00001",
  "status": "approved|rejected|superseded",
  "decision": "approve|edit|reject",
  "decided_at": "2026-11-29T12:00:00+00:00",
  "can_execute": true|false,
  "feedback": "bounded rejection/edit reason returned to chat"
}
```

### `execute_write_proposal(proposal_id: str) -> dict`

- Browser input exactly `{proposal_id}`.
- Only an owner/site-approved, unexpired, snapshot-matching proposal may
  execute; no decision or fields accepted here.
- Returns:
```
{
  "proposal_id": "NMTP-00001",
  "status": "succeeded|denied|failed|uncertain",
  "result": {
    "docname": "CUST-00001",
    "docstatus": 0,
    "modified": "2026-11-29T12:01:00+00:00"
  },
  "audit_correlation": "NM-00001"
}
```
- `uncertain` never reports success. For an update the target docname is known,
  so Frappe re-reads that document and reconciles automatically. For a create
  the resulting name is not known in advance, so the proposal stays `uncertain`
  and requires explicit human reconciliation; it is never auto-promoted to
  success. Phase 1 adds no correlation marker field to business DocTypes.

### `ask()` write projection

`ask()` accepts only `question` and `conversation_id`. It may add one optional
`write_proposal` object to its normal response; no write intent, raw fields or
snapshot is returned separately.

Exact `write_proposal` JSON (all keys present; `preview.fields` is an object,
`preview.diff` is an array, `write_proposal` is `null` when none):

```
{
  "proposal_id": "NMTP-00001",
  "conversation_id": "NM-00001",
  "schema_version": 1,
  "policy_version": "2026-11-29.1",
  "status": "pending",
  "action": "create|update",
  "doctype": "Customer",
  "docname": null,
  "reason": "Bounded user-visible reason",
  "expires_at": "2026-11-29T12:15:00+00:00",
  "preview": {
    "fields": {"customer_name": "Acme", "customer_type": "Company"},
    "diff": [],
    "validation": {
      "draft_only": true,
      "field_count": 2,
      "warnings": []
    }
  },
  "decision": null,
  "decision_reason": null,
  "can_decide": true,
  "can_execute": false
}
```

For update, `docname` is a string and `preview.diff` contains
`{"fieldname","from","to"}` items. Values are JSON-safe and bounded; the UI
must escape/render them as data, never instructions.

## 6. `write_scope` and `_write_intent`

Frappe derives a bounded `write_scope` for each `ask()`:

```
{
  "schema_version": 1,
  "policy_version": "2026-11-29.1"
}
```

It is server-derived and omitted when writes are off, invalid or
production-gated; its **presence** is the availability signal. It carries
**no DocType list, no field list, no mode, no limit, no enable flag and no
policy content**, so it is protocol metadata, not administrator configuration.
`service/auth.py` validates it structurally; `orchestrator` uses its presence
only to decide whether to ask for a write intent and to render a truthful
capability answer. Frappe revalidates policy and permissions when the intent
arrives.

Internal intent (Frappe-only; never returned to the browser):

```
{
  "schema_version": 1,
  "action": "create|update",
  "doctype": "Customer",
  "docname": null,
  "fields": {"customer_name": "Acme"},
  "reason": "Create the customer requested in chat",
  "confidence": 0.0
}
```

`service/main.py` adds optional `write_intent` to the final `/orchestrate`
response and accepts `write_scope` in the envelope. `api.ask()`:
1. validates the intent shape/bounds;
2. runs `write_policy`, meta/field checks, permission/permlevel prechecks;
3. creates the proposal through the Frappe-owned lifecycle;
4. replaces the intent with `write_proposal` in the public response;
5. never executes or calls a tool.

If intent validation fails, `ask()` returns a bounded safe refusal/answer and
does not create a proposal. `write_intent` is not forwarded to the browser.

## 7. Lifecycle, idempotency, locking and uncertainty

Statuses:

```
pending → approved | rejected | superseded | expired
approved → executing
executing → succeeded | failed | denied | uncertain
uncertain → reconciled | failed
any terminal + audit failure → audit_pending (repair only)
```

- **Idempotency**: `idempotency_key` is server-derived from canonical intent +
  conversation; `idempotency_scope = sha256(site, actor, key)` is unique. Same
  key + same payload hash returns the existing proposal/result. Different
  payload/target → `conflicting`, no write.
- **Target lock**: `NexMate Write Target Lock` has a unique
  `(site, target_doctype, target_docname)`; create uses `"<new>"` as the name
  placeholder, serializing new creates per DocType. Acquire before
  `executing`; release on terminal; stale locks expire with a bounded TTL and
  owner-checked compare-and-set. A second active target → `conflicting`.
- **Atomic transition**: `SELECT ... FOR UPDATE` on the proposal row plus a
  compare-and-set on status; approval/execution/replay cannot both succeed.
- **Stale target**: re-read `modified`/`docstatus`; mismatch →
  `stale_target`/`denied`, no write, audit.
- **Uncertain**: transport/timeout/unknown → `uncertain`; never report success.
  For an update, Frappe re-reads the known docname and reconciles to
  `succeeded`/`reconciled` only when `modified` and the intended fields match.
  For a create, the result name is unknown, so the proposal remains `uncertain`
  and requires explicit human reconciliation; Phase 1 does not auto-promote a
  create to success and does not add a correlation marker field to business
  DocTypes. No blind replay in either case.
- **Edit decision**: `superseded`; returns `requires_new_proposal: true`; a new
  intent/proposal is required, new hash and new approval.

## 8. Audit design

Every write lifecycle event carries actor/site/correlation/conversation,
proposal ID, `approval_snapshot_hash`, action/doctype/docname, decision/reason,
permission recheck, and result docname/docstatus/modified.

- `proposals.py`: remove `try/except: pass` around proposal/approval/execution
  audit writes; audit failure must raise and roll back the business write or
  mark `audit_pending` only when the write outcome is already fixed and
  read-back is available.
- `audit.py`: in Frappe-backed production, a DB audit insert failure raises; no
  silent local-file fallback. File fallback remains explicit dev/test only.
- `NexMate Tool Proposal` and `NexMate Audit Entry` Python controllers enforce
  immutability:
  - proposal: only Frappe-owned lifecycle fields may change; target, payload,
    snapshot, decision and terminal outcome are immutable after creation; reject
    deletion;
  - audit: reject every update and every deletion through the ORM.
- **Retention (resolves the contradiction)**: Phase 1 is **archive-only**. A
  policy that requires expiry archives the slice to non-API-accessible storage
  and leaves the row in place; authenticated in-place deletion is deferred to a
  separately approved change that adds a privileged, audited prune path.
  "Reject every deletion" and "retention honored" are therefore not in
  conflict: nothing deletes through the ORM in Phase 1.
- **`audit_pending` (resolves the repair-state wording)**: business fields stay
  immutable. The only permitted transition is the repair state machine
  (`audit_pending` → `reconciled`/`failed`) updating status and repair metadata
  through a privileged repair path; it may not rewrite the payload, target,
  decision or result. Repair fields are `repair_status`
  (`pending|repaired|failed`), `repair_reason`, `repaired_by` and `repaired_at`.
  The entry point is a privileged `repair_audit_pending(proposal_id)` callable
  only by System Manager, and each repair writes an `audit_repaired` event;
  tests cover authorization, idempotent repair and the immutable business
  fields.
- `hooks.py` is **not** used for this. Limitation: direct database writes,
  `frappe.db.delete`/`set_value`, or a privileged raw SQL connection bypass
  Python controllers. Without DB triggers/constraints, those paths cannot be
  fully blocked here; this is recorded as an explicit residual risk. A future
  DB-level trigger/constraint, and the privileged retention prune, are separate
  decisions.

## 9. Legacy bypass retirement

The single most important retirement is the **Frappe M5 business-write path**,
because it is session-reachable today:

- `create_tool_proposal` (`api.py:1017`) SHALL reject
  `operation="business_write"` and accept code edits only.
- `approve_tool_proposal` (`:1051`) and `reject_tool_proposal` (`:1066`) SHALL
  refuse business-write proposals; code-edit proposals keep their behaviour.
- `execute_tool_proposal` (`:1151`) SHALL refuse
  `proposal.operation == "business_write"` before selecting an executor. Its
  `frappe.new_doc`/`doc.update(fields)`/`doc.save()` branch is deleted, not
  merely gated.
- `create_proposal()` (`proposals.py:354`) SHALL refuse a raw
  `operation="business_write"` call from any legacy method; the new validated
  creation path is the only way to create one, distinguished by an internal
  server-set marker that no browser or service caller can supply.
- A negative test SHALL prove an authenticated user cannot create, approve or
  execute a business write through the legacy methods.

The inference-side paths are retired with them:

- Remove `/tools/erpnext_write/propose` and `/tools/erpnext_write/apply` from
  `service/main.py`; they are direct service-auth write execution paths.
- Remove/deprecate `tools/erpnext_write.apply_write` RAM path; no RAM proposal
  may execute a business write.
- Disable the old preview `/newdoc`/`/editdoc` approval cards in the same phase
  the routes are removed, so the preview does not show a control that cannot
  work. The Desk/Vue card arrives later against the new API.
- Keep `tools/erpnext_write` only as a retired compatibility/reference module
  if tests need history; new code never imports it for writes.
- Desk cannot reach inference for proposals/approvals/execution; only Frappe
  methods.
- Update `endpoint-access-control` route inventory accordingly.

## 10. Migration strategy

New/changed schema:

- `NexMate Settings`: fields above; no permissive default.
- New child `NexMate Write DocType Rule`; no rows by default.
- New child `NexMate Write Field Rule`; no rows by default.
- New `NexMate Write Target Lock`; unique `(site, target_doctype,
  target_docname)`; no rows by default. It is a control-plane table: created
  and released only by the guarded control-plane helper (the ordinary user must
  be able to acquire a lock for its own approved proposal), never exposed as a
  business DocType, with an explicit DocType permission set and a bounded
  stale-lock TTL plus cleanup on terminal status.
- `NexMate Tool Proposal`: new fields; `idempotency_scope` unique index;
  `target_lock_key` index; status options gain `superseded`; `decision` values.
- `NexMate Audit Entry`: `conversation_id`, `schema_version`,
  `approval_snapshot_hash`, `decision_reason`, `result_docname`,
  `result_docstatus`, `result_modified`; action vocabulary gains `superseded`,
  `write_denied`, `write_failed`, `write_uncertain` only if not already
  representable; preserve existing actions.

Legacy rows:

- Existing `NexMate Tool Proposal` rows are M5 schema. Do not infer new
  target/action fields from free-form payload. Set `proposal_schema_version=0`,
  preserve history, and mark any `pending`/`approved` legacy rows `expired`
  with `decision_reason="M5 legacy proposal not executable under the draft-only
  contract"`. Terminal rows remain readable; none are executed.
- `idempotency_scope` SHALL be **NULL** on every legacy row, never `""`.
  MariaDB's unique index permits multiple NULLs but collides on shared empty
  strings, so a backfill that wrote `""` would break the index. The patch
  aborts if any duplicate non-NULL scope exists:
  `SELECT idempotency_scope, COUNT(*) FROM \`tabNexMate Tool Proposal\`
   WHERE idempotency_scope IS NOT NULL AND idempotency_scope <> ''
   GROUP BY idempotency_scope HAVING COUNT(*) > 1`.
- `status` option changes are additive (`superseded` appended); existing rows
  keep their current value and no option is renamed or removed, so the option
  migration cannot orphan a row.
- Existing audit rows remain append-only history; new fields nullable.
- Migration must never delete rows or collapse proposals silently.
- Controller immutability is deployed after the backfill; the patch may use
  Frappe DB control-plane updates for legacy backfill (not business data) and
  must record the exception.
- Live `bench --site <site> migrate` is separately gated on a backup and a
  maintenance window. Phase 0 does not run it.

## 11. Threat model and negative test matrix

| Attack / defect | Required control | Test |
|---|---|---|
| Wrong permission recheck (`proposals.py` checks proposal DocType, not target) | Recheck target `doctype/docname/action`; never proposal DocType; fail closed | Two users, create/write allow/deny |
| Role Permission denial | `frappe.has_permission` target ptype | Denied role returns `denied`, no write |
| User Permission / `if_owner` / DocShare | Live `frappe.has_permission` with `docname`; no shared account | Fixture matrix denies hidden records |
| `permlevel > 0` field | Explicit `permission_level_denied`, not silent reset | User without level 1 cannot propose/execute field |
| System/derived fields | Field allowlist + hardcoded denylist + meta read-only checks | `docstatus`, totals, taxes, stock, GL rejected |
| Broad DocType, computed field | Field allowlist is mandatory; unlisted `status`/`workflow_state`/`naming_series`/totals cannot be proposed | Adding `Sales Invoice` to the DocType allowlist grants no field |
| Legacy Frappe M5 business write | `create`/`approve`/`reject`/`execute_tool_proposal` refuse `business_write`; executor branch deleted | Authenticated user cannot create/approve/execute via legacy methods |
| Stale `modified`/`docstatus` race | `expected_modified`, `expected_docstatus`; re-read before save | Concurrent edit → `stale_target`, no overwrite |
| Payload tampering | Canonical full hash + snapshot hash | Mutate `field_payload` → hash mismatch |
| Forged/different actor approval | Session identity; owner/site; explicit decision | Other user approval refused/audited |
| Replay/double-click | Unique idempotency scope + atomic status | Second decision/execute no second write |
| Concurrent target conflict | Target lock unique + row lock | Two approved proposals → one executes, one `conflicting` |
| Prompt injection via document fields | Treat values as data; escape UI; never instructions; no model authority | Malicious field text cannot alter policy/tool call |
| Service-key/direct-route bypass | Retire direct write routes; service key grants no write | Direct `/tools/erpnext_write/*` 404/refused; no write |
| GET link decides/executes | `methods=["POST"]` on `ask`/`decide`/`execute` | GET refused before handler; no state change |
| Production enabled from Desk | Environment and approval flag are site config only; Phase 1 is staging-only | Settings cannot enable production; production is denied even with the flag until an independent approver exists |
| Create with unknown outcome | Stays `uncertain`; manual reconciliation; no auto-success | Timeout on create never reports success |
| Audit persistence failure | Fail closed; no file fallback in production; rollback or `audit_pending` | Audit insert failure → no success claim |
| Edit changes approved payload | `edit` supersedes; new proposal/new hash/new approval | Edit cannot mutate approved payload |
| Policy error/timeout/unknown | Fail closed to deny | Invalid settings/policy exception → no write |
| Empty DocType or field allowlist | Default deny | Every write refused |
| Browser fields/snapshot | Only `{proposal_id, decision, reason}` accepted | Extra field → 417/422, no write |
| Guest/Administrator shortcuts | No guest links; Administrator is neither exempt nor specially allowed | Guest refused; Administrator passes the same policy checks |

## 12. Test plan

Offline (project `.venv` at `/home/passenger/ERPNext-AI/.venv`, dotenv disabled,
mocked transports; no model calls):

- `tests/test_write_policy.py`: default deny, modes, empty DocType and field
  allowlists, staging/production/missing-environment/flag-set Phase 1 denial,
  action/field flags, deny > ask > allow, unknown/timeout, field/byte caps,
  future cap 0.
- `tests/test_write_proposals.py`: schema/versions, full hash, snapshot,
  idempotency same/different, NULL legacy scope, edit/reject, expiry, replay,
  target lock, update reconcile, create manual-uncertain, legacy row
  non-execution.
- `tests/test_write_executor.py`: fake Frappe ORM; create/update, permission,
  permlevel, system fields, unlisted/denied computed fields (`status`,
  `workflow_state`, `naming_series`, `grand_total`, tax, stock, GL), rejected
  child tables, stale, result capture, audit failure, business target never
  written with `ignore_permissions=True`.
- `tests/test_write_api.py`: session-only methods, POST-only refusal on GET for
  `ask`/`decide`/`execute`, CSRF/session, owner/site, browser field allowlist,
  `ask` projection, direct-route retirement, legacy Frappe M5 business-write
  refusal, no service key.
- Update `tests/test_durable.py`, `test_hardening.py`, `test_contracts.py`,
  `test_frappe_gateway.py`, `test_chat_boundary.py`, `test_legacy_replacement.py`.

Live (gated; no Docker/model calls in Phase 0):

- Bench backup + migrate on a disposable/site mount swap; two users, roles,
  User Permission, `if_owner`, DocShare, permlevel 0–9, computed fields,
  rejected child tables; stale/concurrent/idempotent/uncertain/audit rollback;
  no direct inference write; no production site.

## 13. File ownership (Phase 1)

Allowed:

- `frappe_app/erpnext_ai_copilot/write_policy.py` (new)
- `frappe_app/erpnext_ai_copilot/erpnext_write.py` (new)
- `frappe_app/erpnext_ai_copilot/proposals.py`
- `frappe_app/erpnext_ai_copilot/audit.py`
- `frappe_app/erpnext_ai_copilot/api.py`
- `frappe_app/erpnext_ai_copilot/erpnext_ai_copilot/doctype/nexmate_settings/`
- `.../doctype/nexmate_tool_proposal/`
- `.../doctype/nexmate_audit_entry/`
- new `.../doctype/nexmate_write_doctype_rule/`
- new `.../doctype/nexmate_write_field_rule/`
- new `.../doctype/nexmate_write_target_lock/`
- `frappe_app/erpnext_ai_copilot/patches/` + `patches.txt`
- `orchestrator.py`, `capabilities.py`, `service/main.py` (backend routes and
  response only; do not touch the `/ui` StaticFiles mount), `service/auth.py`,
  `tools/contracts.py`, `tools/erpnext_write.py`, and the old preview
  `/newdoc`/`/editdoc` card disablement in `frappe_app/public/js/` — **owner
  approval required before touching `frappe_app/public/**`**, since this change
  otherwise forbids it.
- new/updated tests and OpenSpec/main docs at approval time.

Forbidden:

- `/home/passenger/nexmate-frontend-vue`, `/home/passenger/nexmate-chat-ui`,
  `/home/passenger/ERPNext-AI`
- Docker, `NEXMATE_APP_DIR`, containers, live model calls, production data
- `frappe_app/public/**`, `frappe_app/erpnext_ai_copilot/public/**`,
  `frappe_app/erpnext_ai_copilot/hooks.py` — except the single preview
  write-card disablement listed above, and only after separate owner approval;
  no other frontend change is authorized by this change.
- `openspec/specs/nexmate-chat-ui/spec.md` in this worktree
- Any archive/commit/push/PR in Phase 0.

## 14. Unresolved decisions and risks

1. **Self-approval**: Phase 1 **permits** the proposal owner to decide **only
   on a staging site**. That is a staging-phase allowance, not a
   separation-of-duties control. Phase 1 denies production execution even with
   the production flag; production requires an independent approver added by a
   future approved change. The owner must consciously accept the staging
   allowance.
2. **Rejection feedback to model**: Phase 1 returns a bounded `feedback` to the
   chat/UI and stores it. It does not inject the reason into the next LLM
   prompt; that would need a bounded, explicit conversation-context field.
3. **Target lock storage**: `NexMate Write Target Lock` is a control-plane
   table with a unique constraint, created/released only by the guarded
   helper, with an explicit DocType permission set and a bounded stale-lock
   TTL. If reviewers prefer no new DocType, an indexed generated/unique
   proposal constraint must be specified instead.
4. **Audit immutability**: DocType controllers block ORM edits/deletes, but
   direct DB writes/raw deletes bypass them. Phase 1 is archive-only for
   retention; a DB trigger/constraint and the privileged prune need separate
   approved changes.
5. **Child tables**: **deferred** for Phase 1A. Only flat fields are accepted;
   the executor rejects every `Table`/`Table MultiSelect` field. Child-field
   allowlisting and row bounds come with a later change if a concrete DocType
   requires them.
6. **Legacy rows**: pending/approved M5 proposals are expired, not migrated
   into an executable state; owners must re-propose. This is intentional.
7. **Archival/order**: `fix-metadata-projection-null-contract` remains active
   at baseline and also carries a `durable-tool-execution` delta. The two are
   order-independent because that delta is ADDED (a new metadata-admission
   requirement) and this change only MODIFIES two different requirements, so
   neither archive drops the other's scenarios. Archive the metadata change
   first anyway to keep the active change list clean.
   `retire-chat-only-developer-capability-model` was archived in commit
   `8d53766` and is present at `56566c4`; this change's delta explicitly
   replaces its “writes denied” clause instead of adding a second,
   contradicting guard.
8. **Phase 1B-UI**: unknown Vue component contract until
   `feat/nexmate-frontend-vue` merges; this change fixes only the JSON/API.
   The old preview write cards are disabled with the route retirement, so the
   interim has no dead approval control.
9. **Create uncertainty**: a create whose outcome is unknown cannot be
   identified for read-back without a correlation marker on business DocTypes,
   which Phase 1 does not add. It stays `uncertain` for manual reconciliation.
   The operator runbook is: inspect the target DocType for a document matching
   the exact approved fields, owner and creation window; if exactly one match is
   found, record it as the result and reconcile; if none or multiple matches
   remain, mark the proposal failed/uncertain with evidence; never replay the
   create automatically. The reconciling actor, timestamp and evidence are
   persisted in the proposal/audit. Task 9.7 records the procedure and test.

10. **Production gate**: Phase 1 is staging-only. The site-config
    `nexmate_production_writes_approved` flag is reserved for a future change
    that adds an independent production approver; setting it does not enable
    Phase 1 production execution. `NexMate Settings` cannot enable production
    writes, and production remains denied even with the flag until the future
    SOD change is approved.
