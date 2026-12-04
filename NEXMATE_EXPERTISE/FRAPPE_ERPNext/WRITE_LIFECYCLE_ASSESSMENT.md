# Normalized Write Lifecycle Assessment

**Date:** 2026-12-04
**Scope:** `write_policy.py`, `erpnext_write.py`, `proposals.py`, `api.py`, `audit.py`.
**Status:** V for code; P for security practice; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Lifecycle

```text
ask() gets a bounded write_intent from inference
  -> Frappe re-validates the intent (independent strict parser)
  -> write_policy.load_policy() (site kill switch, staging gate, allowlists, mode)
  -> decide_write(): deny > ask > allow; Phase 1 only "ask"
  -> erpnext_write.precheck(): create/update permission, permlevel, fields, version
  -> create_write_proposal(): canonical payload hash + approval snapshot + idempotency scope
  -> owner decision: approve | edit (supersede) | reject
  -> execute_write_proposal(): row lock, ownership, approval, expiry, policy recheck,
     target lock, audit attempt, erpnext_write.execute(), result audit, lock release
```

Sources: `write_policy.py:369-481`, `erpnext_write.py:434-610`, `proposals.py:1602-2356`, `api.py:1025-1201` (V).

## What is strong

1. **Fail-closed policy.** Unreadable/absent/malformed policy denies. Production is denied even if the reserved approval flag is set, because Phase 1 has no independent production approver (`write_policy.py:222-246`, `:440-481`). `production_approved` requires `is True`, not truthiness.
2. **Deny before ask.** Protected fields are unconditional and evaluated before the allowlist (`erpnext_write.py:327-398`); the allowlist is empty by default; child tables are refused; read-only, set-only-once, forbidden fieldtypes and permlevel are checked.
3. **Immutable proposal.** A canonical payload hash plus an approval snapshot hash binds action, target, fields, reason, expected version, conversation, policy version and precheck summaries (`proposals.py:1493-1525`). Execution recomputes both; any change is `payload_changed`.
4. **Owner/site binding.** `_require_owned` checks actor and site; foreign or missing ids collapse to one denial (`proposals.py:1441-1453`, `api.py:1486-1509`).
5. **Fresh execution checks.** Expiry, staging environment, policy snapshot hash, `decide_write`, target version/docstatus, permission, `permlevel`, native ORM save, draft-only postcondition (`proposals.py:2196-2356`).
6. **Idempotency and locks.** Unique `(site, actor, idempotency_key)` scope; a retry with the same intent returns the existing proposal; a terminal proposal is never resurrected; one active target lock per `(site, doctype, docname)` with stale-lock compare-and-delete (`proposals.py:1528-1720`, `:1962-2144`).
7. **Uncertainty handling.** A post-mutation exception is reconciled by reading the target back; creates with unknown identity remain `uncertain`; a known non-draft state becomes `rollback_required` and rolls the request back (`erpnext_write.py:565-610`, `proposals.py:2308-2325`).
8. **Fail-closed audit.** Proposal creation, decision and execution attempt require a durable audit entry; failure rolls back the transaction (`proposals.py:335-385`, `:1826-1851`, `:1934-1958`, `:2266-2283`). Live evidence claims audit-failure rollback and append-only behavior.

This is materially better than the historical RAM proposal path and meets the core "proposal-first, human-approved" requirement.

## Findings

### WL-01 — Self-approval, no dual control (V, design gap)

`_require_execution_approval` requires `approver == actor` (`proposals.py:2185-2193`). The same account can create, approve and execute. This satisfies "human-approved" but not separation of duties for high-value documents. OWASP Transaction Authorization and NIST AC-5 call for dual control on high-value transactions (P). **Recommendation:** optional second approver for configured DocTypes; keep single-owner approval for low-risk drafts. This is a scope/security decision, not a bug.

### WL-02 — Create locks serialize an entire DocType (V, performance)

A create uses the `<new>` placeholder in the target lock key (`proposals.py:1962-1969`), so all creates of the same DocType serialize. This is safe but can become a bottleneck under load. **Recommendation:** accept for Phase 1; revisit if measured latency requires finer locking.

### WL-03 — Policy version is a static constant (V, MEDIUM)

`POLICY_VERSION = "2026-11-29.1"` (`write_policy.py:33`). The approval snapshot covers the policy snapshot hash, so rule changes invalidate old approvals. But a semantic code change without a version bump would not change the hash. **Recommendation:** tie the version to a reviewed semantic change and require a bump when policy/executor behavior changes.

### WL-04 — The "hard production gate" is a configuration string (V, governance nuance)

`effective_environment()` treats only an exact `staging` as staging; everything else is production (`write_policy.py:222-232`). The value lives in site config, not `NexMate Settings`. This prevents accidental enablement from the Desk form, but an administrator who can edit site config can label a production site staging. Phase 1 denies production even with the approval flag, so the residual risk is a mislabeled environment, not a UI toggle. **Recommendation:** add an independent deployment identity check (e.g., a signed environment marker or a separate approver) before any production-enablement change. Do not call the current gate a security boundary.

### WL-05 — Live evidence is disposable-site only (V, bounded)

The 2026-11-29 run: 11/11 lifecycle tests and 22/22 HTTP checks on a disposable Frappe 16.31.0 / ERPNext 16.33.0 site; real Desk card render. Not verified: multi-process concurrency, request-wrapper rollback timing, process-restart retrieval, pre-existing-site migration, realtime, NLU quality (`progress/CURRENT.md`, 2026-11-29 live entry; `ARCHITECTURE.md:725`; V). The active change still has task 9.4 (live migrate) unchecked while the progress entry claims migration; reconcile the record (WL-06).

### WL-06 — OpenSpec task/evidence inconsistency (V, LOW)

`openspec/changes/desk-business-write-proposals/tasks.md` shows 9.4 unchecked and 9.6 checked; `progress/CURRENT.md` says the disposable site migrated and the lifecycle passed. One of the records is stale. Fix the task/evidence trail before archive.

### WL-07 — No decision/execution UI (V, deferred)

The Desk card is read-only; `decide_write_proposal` and `execute_write_proposal` have no UI (tasks 10.4–10.5 open). The API is tested; the human workflow is not usable end to end in Desk. This is the largest product gap in the write feature.

### WL-08 — Legacy test hook (V, LOW)

`execute_tool_proposal` honors `preconditions.force_uncertain` to simulate a timeout (`api.py:1395-1397`). It belongs to the legacy code path that should be retired (SEC-01).

## Comparison with established practice

| Control | NexMate | Standard |
|---|---|---|
| Immutable payload + hash | Yes | Yes |
| Explicit human decision | Yes (owner) | Yes; dual control for high value |
| Expiry/revocation | Yes | Yes |
| Permission recheck at execution | Yes | Yes |
| Version/stale check | Yes | Yes (TOCTOU) |
| Idempotency | Yes | Yes (request id) |
| Target lock | Yes | Yes |
| Uncertain outcome reconciliation | Yes | Yes |
| Fail-closed audit | Yes | Yes |
| Separation of duties | No | Recommended for high risk |
| Multi-process proof | No | Required before scale |

## Recommendations (R, ordered)

1. Reconcile the OpenSpec task record with the live evidence (WL-06).
2. Build the decision/execution UI and proposal list against the existing API (10.4–10.5); the backend is ready.
3. Add optional dual control for configured high-risk DocTypes (WL-01); record the decision in `DECISIONS.md`.
4. Run the live suite in a repeatable environment (Docker/Frappe) and add multi-process, restart and pre-existing-site cases.
5. Retire the legacy code-edit path (SEC-01); do not leave two write authority models.
6. Add a policy version discipline test: a semantic change without a bump fails review.

## Evidence limits

- No live Frappe site was available; the lifecycle code is V, runtime behavior is not.
- The 2026-11-29 live evidence is reported, not rerun.
- Frappe ORM/transaction behavior must be verified on the target patch level; a real Frappe 16 bug (`check_permission` opt-in) was found only in live testing previously.
