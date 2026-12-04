# ADR Ledger Review

**Date:** 2026-12-04
**Scope:** `DECISIONS.md` at `a2c7a0e`, reviewed against code.
**Status:** V for code/ADR text; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## What the ledger does well

- Every consequential choice has rationale, alternatives, status and provenance.
- Superseded decisions are marked, not deleted.
- The 2026-09-17 production-direction ADR explicitly separates accepted direction from unresolved implementation, production writes and cloud consent.
- The 2026-11-29 write ADR is unusually detailed: draft-only, staging-only, protected fields, POST-only state changes, immutable snapshot, three-way decision. The code largely matches it.

## Inconsistencies found

### ADR-01 — "Configuration selects; policy enforces" is not true for egress (HIGH)

The egress module's docstring and the BYOK ADR say the global deny-by-default table is unchanged and configuration selects while policy enforces (`rag/egress.py:57-78`, `DECISIONS.md:687-749`). In code, the configured provider is automatically granted all data classes and purposes. Either the ADR's claim is wrong or the code is; `SECURITY.md` says configuration is not consent. This is the clearest ADR/code divergence in the repository.

### ADR-02 — BYOK "per-request cloud consent" is broader than the policy wording (HIGH)

The BYOK ADR says inference checks a grant for prompt, history, company content and live results. That is accurate to the code, but it does not reconcile with `SECURITY.md`'s requirement for "exact data classes, provider and purpose" and an explicit approved policy. The ADR should state whether a user checkbox is an organizational grant or only a user acknowledgment, and what the administrator allowlist is.

### ADR-03 — "Hard production gate" is a site-config string (MEDIUM)

The write ADR says the gate is outside `NexMate Settings` and an administrator cannot enable production from the Desk form. True. But an administrator who can edit site config can label a site `staging`; the gate prevents accidental form enablement, not a determined operator. Phase 1's production denial is a separate check, so the residual risk is a mislabeled environment. The ADR should say this plainly rather than implying a stronger boundary.

### ADR-04 — The M5 code-edit lifecycle has no ADR matching its risk (HIGH)

The ledger includes the M5 durable tool execution decision, but no ADR states who may create/approve/execute a **code edit** through the session API, or why the default root is the app root. The code path is session-reachable without a developer role (`api.py:1240-1452`). This is an unrecorded privilege decision, not just an implementation detail. Either retire it or write an ADR with a role/capability/root decision.

### ADR-05 — Vue migration ADR is delivered but the change remains active (LOW)

`migrate-desk-ui-to-vue` is delivered with legacy-IIFE removal deferred; task 0.13 is annotated superseded. The active change should either be archived with the deferred item recorded or stay open with a clear residual scope. Currently it is ambiguous whether it is "done".

### ADR-06 — Phase 1B task/evidence mismatch (LOW)

Task 9.4 (live migrate) is unchecked while `progress/CURRENT.md` claims a successful disposable-site migrate and 11/11 lifecycle tests. One record is stale. Reconcile before archiving.

### ADR-07 — Historical naming and scope traps remain (LOW)

`hooks.py` still uses "ERPNext AI Copilot"; `PROJECT.md` explains the naming and defers a runtime rename. This is documented, not a defect. Keep it that way until a deliberate rename change.

## ADRs that are still sound

- Chroma as the vector store (with the generation caveat in RAG notes).
- Local embeddings by default.
- Provider-agnostic generation via LiteLLM (single call site).
- Embedded Desk UI, not standalone.
- Single-project scope, multi-workspace deferred.
- Live code tools gated by Git (for the standalone tool).
- Single vector store with metadata tags (coarse ACL caveat).
- Hybrid BM25 + vector with RRF.
- Frappe-owned conversations and normalized proposals.
- U5 Frappe-native authorized reads.
- Vue migration and read-only proposal card.

## Recommendations

1. Resolve ADR-01/ADR-02 in code or in the ledger, not both. Prefer code: make egress deny-by-default and record grants.
2. Write or retire the code-edit ADR (ADR-04) as part of SEC-01.
3. Reconcile ADR-06 and archive/close the Vue change with explicit residual scope.
4. Add a "policy enforcement check" field to the ADR template: name the code line that enforces the decision and the test that proves it.
5. Keep the ledger's provenance style; it is a strength.

## Evidence limits

- This review reads the ADR text and cited code; it does not re-run the historical acceptance.
- Status labels in the ledger are taken as written; no approval provenance was independently verified beyond the repository.
