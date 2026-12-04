# Open Questions and Decision Register

**Date:** 2026-12-04
**Scope:** U1–U10, O2–O4 and the decisions this audit recommends.
**Status:** V for current status; R for recommendations. No decision is made here.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Governance state (unchanged)

M7 remains authoritative: release **NOT READY**, production writes **DENIED/PENDING**, private-data cloud consent **NO GRANT**. The approved direction is an authenticated Frappe control plane with separate private inference; it is not a selected topology, protocol, executor placement or cloud grant.

## U1–U10

| ID | Question | Current status (V) | Why it matters | Roadmap link |
|---|---|---|---|---|
| U1 | Physical tenancy and repository binding | Per-site instances vs shared service not decided; single-site code | Isolation, cost, cache safety | P3 architecture decision |
| U2 | Index/ingestion ownership | Generation mechanism exists; ownership/publication policy not selected | Rebuild safety, deletion, provenance | P2 index work |
| U3 | Code executor | Legacy M5 executor exists; placement/credentials/binding undecided | Privilege boundary; SEC-01 | **P0** security; decision needed |
| U4 | Service/tool/provider contracts | Shared key + frozen envelope; no signing/replay/version negotiation | Identity, compatibility, streaming | P2 |
| U5 | Intra-site ACLs | Partially resolved for ERPNext business reads; knowledge ACL coarse | Pre-retrieval permission parity | P2 |
| U6 | Egress policy | Defaults grant configured provider; no grant/revocation mechanism | Cloud data exposure; SEC-02/03 | **P0/P1** decision |
| U7 | Durable workflow/audit | Normalized lifecycle strong; retention/redaction/access unselected | Audit guarantees, privacy | P2 |
| U8 | Versions and packaging | Dynamic 0.1.0, Frappe >=16; no matrix/Docker/upgrade proof | Release readiness | P3 |
| U9 | Operational/quality budgets | No latency/quality/scale/recovery targets | Cannot declare acceptance | P1 (thresholds) |
| U10 | Transparency/MCP/Workbench | Debug limited; MCP/Workbench deferred | Scope discipline | P3/deferred |

## O2–O4 thresholds

| ID | Threshold | Status | Recommendation |
|---|---|---|---|
| O2 | Latency/cost/recovery budgets | Unagreed | Propose p95 latency, tokens/turn and recovery targets before any performance claim |
| O3 | Held-out/NLU quality bars | Unagreed | Define after a held-out set exists; do not invent passing numbers |
| O4 | Audit retention/deletion and Debug disclosure | Unagreed | Propose retention windows and role-based access with the owner |

O1 (staging-only) and O5 (local-only) were confirmed by M7. Do not reopen them implicitly.

## Decisions this audit recommends the owner make

### D-01 — Retire or gate the legacy M5 code-edit API (security, P0)

**Context:** any authenticated session can create/approve a code-edit proposal; execution is Administrator-only and owner-bound because of a malformed permission check. The default root is the NexMate app repository; the methods are GET/POST (`api.py:1240-1452`). The normalized write path does not need this API.
**Options:** (a) delete the M5 code-edit methods and executor; (b) keep them but require a developer capability + app-scoped root + POST-only; (c) keep for the standalone preview only, behind a separate service credential.
**Recommendation:** (a) for Desk; retain the standalone edit tool (`tools/edit.py`) for the preview, which already has root scoping and confirmation. This is a security fix, not a feature.
**Why it needs the owner:** it removes an existing API surface and may affect the standalone preview workflow.

### D-02 — Make egress denial real (security/policy, P0)

**Context:** `GENERATION_PROVIDER` automatically grants all data classes (`rag/egress.py:57-78`), contradicting `SECURITY.md`.
**Options:** (a) require an explicit grant file/config separate from provider selection; (b) keep config-as-consent and amend the policy; (c) allow only local providers until a grant mechanism exists.
**Recommendation:** (a), with grants recording data class, provider, purpose, approver and expiry. Until then, (c) is the safest posture. This is a cloud-data-consent decision (U6).

### D-03 — BYOK cloud consent scope (security/product, P1)

**Context:** a user can self-consent to send company content and live results to a provider they chose (`provider_config.py:302-344`, `rag/model_config.py:45-53`).
**Options:** (a) administrator-only cloud BYOK; (b) per-user consent recorded as an auditable grant with scope; (c) allow only a configured provider allowlist.
**Recommendation:** (b) with an administrator allowlist; record the consent and make it revocable.

### D-04 — Version-aware answers on Desk (product, P1)

**Context:** Desk suppresses the version lookup and generation has no version preamble (`service/main.py:941-942`, `orchestrator.py:1287-1289`); `PROJECT.md` requires version awareness.
**Options:** (a) Frappe sends the installed versions in the envelope and inference injects them; (b) add a versioned corpus and retrieve by version; (c) amend the product invariant.
**Recommendation:** (a) now, (b) as a larger corpus project. Do not amend the invariant without the owner.

### D-05 — Desk developer capability (product/security, P1)

**Context:** Desk denies the code route (`orchestrator.py:1187-1194`), but the primary persona is a developer.
**Options:** (a) allow read-only code search/explain on Desk under a developer role, with no edit; (b) declare Desk employee-only and keep developers on the standalone service; (c) keep the current hybrid and document it.
**Recommendation:** (a) if the developer audience is real; otherwise (b) with an explicit product statement. Do not leave the current ambiguity.

### D-06 — Dual control for high-risk writes (security/product, P2)

**Context:** owner self-approval only (`proposals.py:2185-2193`).
**Options:** (a) optional second approver per DocType; (b) keep single-owner approval for all drafts.
**Recommendation:** (a) for payments/GL/payroll/high-value DocTypes; keep single approval for low-risk drafts.

## What not to decide yet

- Physical tenancy (U1) and Docker topology — need cost/isolation data.
- MCP and Developer Workbench — deferred; no consumer/trust model.
- Reranker or alternate vector store — need a held-out retrieval set and measured need.
- Production-write approval — separate decision, not implied by any roadmap item.

## Evidence limits

- This register reflects the repository's own status plus this audit's code inspection; it is not a legal or compliance opinion.
- No owner approval is recorded for D-01–D-06. They are proposals.
