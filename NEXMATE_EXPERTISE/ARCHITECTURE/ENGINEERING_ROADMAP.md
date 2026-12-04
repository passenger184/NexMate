# Engineering Roadmap

**Date:** 2026-12-04
**Scope:** Prioritized engineering work after the read-only takeover audit.
**Baseline:** `a2c7a0e`
**Status:** Proposal (R). No item below is implemented or authorized. The first item requires owner approval before implementation, per the takeover assignment.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.
**Evidence:** See `RESEARCH/TAKEOVER_AUDIT.md` and the topic notes. Severity and acceptance criteria are engineering judgements, not production approvals.

## How to read this roadmap

- **P0** — security or policy integrity; do before feature work.
- **P1** — correctness or a product invariant; do next.
- **P2** — quality, reliability and evaluation; enables credible claims.
- **P3** — release engineering and longer-horizon decisions.
- Each item names its **dependency**, **acceptance criteria**, **risks**, **approval need** and **non-goals**.
- "Approval" means a genuine architecture/security/scope/cloud decision, not routine implementation approval.
- No item authorizes production writes, cloud consent, a new model, a dependency download or a deployment.

## Priority summary

| ID | Item | Priority | Depends on | Approval |
|---|---|---|---|---|
| P0-1 | Retire or gate the legacy M5 code-edit API | P0 | — | Owner (removes API surface) |
| P0-2 | Make egress deny-by-default with explicit grants | P0 | Owner decision U6 | Owner (cloud consent) |
| P0-3 | Define BYOK cloud-consent scope | P0 | Owner decision | Owner (cloud consent) |
| P1-1 | Fix confidence's wrong BM25 generation | P1 | — | None (routine) |
| P1-2 | Restore version-aware answers on Desk | P1 | — | Owner (product invariant) |
| P1-3 | Decide the Desk developer code capability | P1 | — | Owner (scope/security) |
| P1-4 | Remove content from default telemetry; expand secret redaction | P1 | — | None (security hardening) |
| P1-5 | Reconcile OpenSpec/ADR records | P1 | — | None (docs) |
| P2-1 | Held-out evaluation set + retrieval metrics + CI gate | P2 | P1-1 | None (test work) |
| P2-2 | Ingestion tests, forced staged rebuild, embedding revision, incremental updates | P2 | P2-1 (for quality) | None |
| P2-3 | Claim-level citation verification | P2 | P2-1 | None |
| P2-4 | Tracing, metrics, budgets, cancellation | P2 | — | None |
| P2-5 | Write decision UI + live suite in CI + multi-process/restart tests | P2 | P0-1, live env | None (product scope already approved in Phase 1B) |
| P2-6 | Evaluate reranker/parent-document retrieval | P2 | P2-1 | Owner if a new dependency/model |
| P3-1 | CI billing fix, lint/typecheck/coverage, frontend bug fixes | P3 | — | Owner for billing |
| P3-2 | Docker/Bench parity, upgrade/backup/rollback | P3 | P3-1 | Owner for release scope |
| P3-3 | Resolve U1/U2/U4/U7/U8 decisions | P3 | Security/quality evidence | Owner |
| P3-4 | MCP/Developer Workbench | P3 | Separate approved change | Owner |

---

## P0-1 — Retire or gate the legacy M5 code-edit API

**Why.** A session-authenticated user without a developer role can reach `create_tool_proposal` / `approve_tool_proposal` / `execute_tool_proposal`; approval is owner-only, the executor writes and commits under a root that defaults to the NexMate app root (`apps/erpnext_ai_copilot`), and the methods are GET/POST (`api.py:1240-1452`, `proposals.py:561-565`, `api.py:1325-1347`). The `frappe.has_permission(doc.doctype, doc.name, ...)` call is malformed (`proposals.py:959-972`); against Frappe v16.63.1 it returns `False` for an unknown ptype for non-Administrators and `True` for `Administrator`, so a normal user's execution is blocked. Execution is also owner-bound (`actor == proposal.actor`), so a normal user cannot create a proposal owned by an Administrator, and an Administrator cannot execute someone else's. The residual risks are proposal spam/DoS, state-changing GET/CSRF exposure, and an Administrator-only tracked-file overwrite under the app root if that root is a Git checkout (or `nexmate_code_root` points to one). The missing role gate and GET surface are real; the issue is HIGH (design), not demonstrated normal-user RCE.

**Scope (recommended).**
- Remove the Desk-facing M5 code-edit methods and their executor, **or** gate them behind an explicit developer capability, an app-scoped configured root, POST-only methods and a fresh approval separate from the normalized write path.
- Keep the standalone `tools/edit.py` preview flow (root-scoped, clean-tree, tracked-not-ignored, confirmed one-file commit); it is a different trust boundary.
- Remove the `force_uncertain` test hook from any production-reachable path.
- Add an ADR for the chosen privilege model, or record the retirement.

**Acceptance criteria.**
1. A non-developer session receives a permission denial for create/approve/execute (integration test on a disposable Frappe site).
2. A developer session cannot target a path outside the configured NexMate app root (negative tests: `../`, absolute, symlink escape, another installed app).
3. All state-changing methods reject GET.
4. No `force_uncertain` branch is reachable in production.
5. The normalized write lifecycle tests still pass; no behavior change there.
6. Independent security review returns PASS with the exploit path re-tested.

**Dependencies:** none. **Risks:** removing an API used by an undocumented preview flow; breaking the standalone edit card if it shares code (it should not). **Non-goals:** redesigning the code tools, enabling code edits in Desk, or changing the normalized write path.

**Size:** small-to-medium (one module/API removal + tests + ADR). **Approval:** owner, because it removes an existing API surface (D-01).

---

## P0-2 — Make egress deny-by-default with explicit grants

**Why.** `default_generation_grants()` grants every data class and purpose to the configured `GENERATION_PROVIDER` (`rag/egress.py:57-78`), contradicting `SECURITY.md:188-209` ("provider configuration alone is not consent") and the M7 NO GRANT posture. A `.env` edit is currently sufficient to send company content to a cloud provider.

**Scope.**
- Remove the automatic per-provider grant. Require an explicit, recorded grant (data class, provider, purpose, approver, expiry) from a source separate from provider selection.
- Fail closed for any non-local provider without a grant.
- Add revocation that applies to the next call.
- Keep local embeddings and the local eval judge granted as today.
- Update `SECURITY.md`, `ARCHITECTURE.md`, `DECISIONS.md` and `README.md` to match the code.

**Acceptance criteria.**
1. With `GENERATION_PROVIDER=openai` and no grant, a generation/NLU/condensation call raises `EgressDenied` and makes zero HTTP requests (mock transport).
2. A grant for `prompt` does not permit `company_content` or `live_result`.
3. A grant for provider A does not permit provider B.
4. Revocation takes effect on the next call; an in-flight call is not retroactively blocked but is logged.
5. The grant record includes approver and expiry and is visible in audit.
6. The full existing egress test suite passes with the new table.
7. `SECURITY.md` and the ADR no longer claim a behavior the code does not have.

**Dependencies:** owner decision on grant source/approval (U6). **Risks:** breaking a deployment that relies on `.env`-only cloud; the fix must ship with a clear migration note, not silently. **Non-goals:** enabling cloud consent, adding a new provider, or changing the local embedding path.

**Size:** medium. **Approval:** owner (cloud-data consent).

---

## P0-3 — Define BYOK cloud-consent scope

**Why.** A user can create a cloud BYOK connection with `cloud_consent=1` and then send company content and live results without an administrator approving that provider/data-class combination (`provider_config.py:302-344`, `rag/model_config.py:45-53`). The BYOK ADR describes per-request consent but does not reconcile it with `SECURITY.md`'s exact-scope policy.

**Scope (choose one, then implement).**
- (a) Administrator-only cloud BYOK; users may use local providers.
- (b) Per-user consent recorded as an auditable grant with provider/data-class/purpose scope and expiry, plus an administrator allowlist.
- (c) Provider allowlist only.

**Acceptance criteria.**
1. The chosen model is documented in `DECISIONS.md` with approver and date.
2. A user cannot enable a provider outside the allowlist.
3. The consent record names the provider and data classes; it is revocable.
4. Company content/live results are refused when the grant does not cover them.
5. Audit records the grant id for each provider call.
6. UI text states what will be sent and to whom, in plain language.

**Dependencies:** P0-2 (shared grant mechanism). **Risks:** product friction; user confusion. **Non-goals:** enabling cloud by default or supporting a new provider.

**Size:** medium. **Approval:** owner.

---

## P1-1 — Fix confidence's wrong BM25 generation

**Why.** `classify_confidence()` calls `get_keyword_index()` with no generation (`rag/retriever.py:366`), while retrieval uses the active generation (`:256`). This is a latent `RuntimeError` after legacy retirement and a stale-statistics bug today.

**Scope.** Pass the active generation (or the generation recorded on the retrieved chunks) into `classify_confidence`; build/use the matching BM25 snapshot; keep the legacy path working until migration.

**Acceptance criteria.**
1. A unit test with an active managed generation and no legacy collection returns a confidence without raising.
2. A test asserts the BM25 snapshot used for confidence is the same generation as the retrieved chunks.
3. A test with legacy-only storage still works.
4. The existing ACL/retrieval tests pass.
5. No retrieval ranking change beyond the intended confidence statistics.

**Dependencies:** none. **Risks:** low; touching a hot path. **Non-goals:** adding a reranker or changing thresholds.

**Size:** small. **Approval:** none (routine correctness fix).

---

## P1-2 — Restore version-aware answers on Desk

**Why.** `PROJECT.md` makes version awareness non-negotiable, but Desk-attributed requests suppress the version lookup and return `unavailable_versions()` (`service/main.py:941-942`); generation adds no version preamble (`orchestrator.py:1287-1289`). The corpus is not version-pinned either.

**Scope (phase 1).**
- Frappe reads the installed Frappe/ERPNext versions (it already has the read-only client) and includes them in the envelope as a bounded `version_info` block.
- Inference validates the block and injects a concise version preamble into generation for Desk.
- Response metadata carries the same versions; the UI displays them.
- Do not fetch versions from inference on Desk (avoids the shared credential).

**Acceptance criteria.**
1. A Desk `ask()` sends `version_info` derived from the site; a forged browser value is impossible (server-derived).
2. The generated prompt contains the installed versions; a test asserts the preamble for Desk and its absence for legacy direct calls (unchanged).
3. The response `version_info` matches the envelope, not a cached global.
4. A missing/unreadable version yields an explicit "version unavailable" answer behavior, not a silent guess.
5. The version read is bounded and cached with a documented TTL.

**Dependencies:** none. **Risks:** version lookup failure must not block chat; cache staleness. **Non-goals:** building a fully versioned corpus (phase 2, larger) or changing the retrieval index in this item.

**Size:** medium. **Approval:** owner (product invariant; behavior change).

---

## P1-3 — Decide the Desk developer code capability

**Why.** Desk denies the entire `code` route (`orchestrator.py:1187-1194`), while the primary persona is a developer whose representative questions are code-location/hook/controller questions (`PROJECT.md:42-54`). RAG over `our_code` is a partial substitute only with project-scope hints.

**Options.**
- (a) Allow a **read-only** code search/explain route on Desk under a developer capability, with no edit and no Git executor. The request goes through Frappe; inference returns citations; no file write.
- (b) Declare Desk employee-only and document that developers use the standalone service.
- (c) Keep the current hybrid and document the limitation.

**Acceptance criteria for (a).**
1. A developer-role session can search/explain a file in the configured project root; an employee session cannot.
2. No write/edit/commit path is reachable from Desk.
3. Path containment and sensitive-file denials are tested.
4. The route returns citations with path/line.
5. The capability is derived from Frappe roles, not a mode field.

**Dependencies:** owner decision. **Risks:** expanding the Desk attack surface; path leakage. **Non-goals:** code editing in Desk, an autonomous code agent, or the Developer Workbench.

**Size:** medium. **Approval:** owner (scope/security).

---

## P1-4 — Remove content from default telemetry; expand secret redaction

**Why (implemented 2026-12-04).** The orchestrate log previously included `refined_question` and `intent_topic`; both were removed. Egress/audit secret detection now covers the active BYOK key and all provider key environment names.

**Scope.**
- Default logs: IDs, route, confidence, latency, token counts, error code; omit raw/derived question text.
- Redaction: carry the active BYOK key and all provider env names into egress/audit; add tests per provider shape.
- Keep a redacted debug mode behind an explicit flag.

**Acceptance criteria.**
1. A log-capture test asserts no question/refined text in default logs.
2. A test for each provider key shape asserts redaction in egress and audit.
3. A 64-hex hash false positive is documented or narrowed to credential contexts.
4. Debug mode is off by default and access-controlled.

**Dependencies:** none. **Risks:** reduced debuggability; add structured fields instead of content. **Non-goals:** full DLP.

**Size:** small. **Approval:** none.

---

## P1-5 — Reconcile OpenSpec/ADR records

**Why.** The Vue change is delivered but active; the old code-edit privilege model lacked an ADR until it was retired; task 9.4 is intentionally open for a pre-existing site.

**Acceptance criteria.**
1. Every checked task has an evidence link; every claimed live result maps to a task.
2. `migrate-desk-ui-to-vue` is archived or has a clearly scoped residual item.
3. The code-edit decision is recorded or the path is retired under P0-1.
4. Strict OpenSpec validation passes.

**Dependencies:** P0-1 for the ADR outcome. **Risks:** none. **Non-goals:** rewriting history.

**Size:** small. **Approval:** none.

---

## P2-1 — Held-out evaluation set + retrieval metrics + CI gate

**Why.** There is no held-out set (`progress/BLOCKERS.md:156`); the 15 questions and 29 routing cases are used for tuning; RAGAS is self-judged with 8/15 valid rows; the probe exits 0 regardless.

**Scope.**
- Add ≥100–300 held-out questions with gold pages, positives, negatives and insufficient-evidence cases, disjoint from the dev sets.
- Metrics: Recall@50 (candidate), nDCG@10 (final), false-answer/false-refusal rates.
- A runner that exits nonzero on a regression budget.
- CI job with deterministic embeddings or a cached index; upload artifacts.
- Record index generation, model, embedding revision and judge.

**Acceptance criteria.**
1. The held-out set is committed and versioned; no question overlaps the dev set (a test asserts disjointness).
2. The runner measures Recall@50 and nDCG@10 and stores per-question rows.
3. A deliberately broken retrieval change fails the gate.
4. The CI job runs on every PR and uploads the artifact.
5. The RAGAS baseline is regenerated with valid-row counts and an independent judge; no self-judged mean is quoted without them.
6. The retrieval probe becomes pass/fail for the positives/negatives.

**Dependencies:** P1-1. **Risks:** labelling effort; overfitting the held-out set if reused; keep a final unseen set. **Non-goals:** model fine-tuning or a new vector store.

**Size:** large. **Approval:** none for test work; owner for any new paid judge/model.

---

## P2-2 — Ingestion tests, forced staged rebuild, embedding revision, incremental updates

**Why.** No ingestion tests exist; the default public ingest deletes the live collection (`ingestion/chunk_and_embed.py:155-166`); embedding revision is `"unknown"` (`rag/retriever.py:62-73`); code edits do not refresh `our_code`.

**Acceptance criteria.**
1. Unit tests cover chunk boundaries, ACL stamping, source discovery and staged publication with a fixture corpus.
2. A chunk missing valid ACL metadata fails the build.
3. The default ingest command refuses to touch the live collection; a `--bootstrap` flag is required for an empty store.
4. The manifest records the embedding model revision; a mismatch refuses.
5. A code edit queues an incremental `our_code` update or marks the generation stale.
6. A rebuild of public docs preserves company/resolved corpora.
7. The generation publication/rollback test covers the new path.

**Dependencies:** P2-1 for quality verification. **Risks:** migration complexity; a bad incremental path can corrupt the index. **Non-goals:** adding a new vector store or remote embeddings.

**Size:** medium-to-large. **Approval:** none.

---

## P2-3 — Claim-level citation verification

**Why.** Grounding checks only citation presence and backticked identifiers; a plausible wrong sentence with a valid `[2]` passes (`rag/generator.py:281-393`).

**Scope.**
- Require a structured citation per claim (or per sentence): chunk id + quote.
- Deterministically verify the quote is a substring of the cited chunk and the claim's key entities appear in it.
- Validate `[n]` indices against the source count.
- Surface unsupported claims to the user instead of silently returning them.
- Add injection cases (a document instructing the model) to the evaluation set.

**Acceptance criteria.**
1. An answer with a valid marker but an unsupported quote is flagged/rejected in tests.
2. An out-of-range `[n]` is rejected or rewritten.
3. A fabricated identifier still triggers the existing retry.
4. The held-out grounding set measures unsupported-claim rate; it does not regress.
5. The UI shows a clear "unsupported claim" state without breaking the answer.

**Dependencies:** P2-1. **Risks:** model compliance with a structured format; over-rejection. **Non-goals:** a full entailment model in phase 1; prompt-only claims of grounding.

**Size:** medium. **Approval:** none.

---

## P2-4 — Tracing, metrics, budgets, cancellation

**Why.** One JSON log line, no trace/metrics/rate limit, daemon-thread streaming without cancellation (`service/main.py`). Content was removed from default logs on 2026-12-04.

**Acceptance criteria.**
1. A trace id flows Frappe → inference → provider and is persisted with the turn and audit.
2. Metrics cover latency, route/confidence, provider errors, tokens/cost, retrieval candidates and write outcomes.
3. Per-user/site token and request budgets reject over-budget turns with a clear message.
4. Client disconnect cancels the provider call within a bounded time.
5. A provider circuit breaker opens after repeated failures and half-opens.
6. Default logs contain no question/content fields.
7. A load test demonstrates bounded concurrent embedding/BM25 behavior.

**Dependencies:** none. **Risks:** metric cardinality; budget false positives. **Non-goals:** a full observability platform.

**Size:** medium. **Approval:** owner for budgets/SLOs (U9/O2).

---

## P2-5 — Write decision UI, live suite in CI, multi-process/restart tests

**Why.** The backend write lifecycle is ready but there is no decision/execution UI (tasks 10.4–10.5); the live suite is skip-gated and not in CI; multi-process/restart/migration remain unverified.

**Acceptance criteria.**
1. Desk can list pending proposals, show the exact payload/diff, approve/edit/reject, and execute an approved proposal; all calls are POST and owner-bound.
2. A non-owner cannot see or decide another user's proposal (UI + API test).
3. The live suite runs on a disposable site in a `workflow_dispatch`/scheduled job and uploads results.
4. Multi-process concurrency: two workers/processes, one winner for a conflicting target; no double audit.
5. Process restart: proposals/conversations/audit retrievable with the same state.
6. Pre-existing-site migration and rollback are tested on a disposable copy.
7. The read-only card remains read-only; execution is a separate explicit action.

**Dependencies:** P0-1 (remove the legacy path), live environment, P3-1 (CI). **Risks:** UI complexity; accidental execution; test flakiness. **Non-goals:** submit/cancel/delete, child-table writes, auto-approval, production writes.

**Size:** large. **Approval:** product scope already approved in Phase 1B; confirm UI scope.

---

## P2-6 — Evaluate reranker/parent-document retrieval

**Why.** No reranker; one chunk per document by default; long pages can lose the answering section (`rag/retriever.py:319-343`). Modern practice supports reranking and parent-document retrieval (P: BEIR 2021; Anthropic 2024; LlamaIndex docs).

**Scope.** Only after P2-1: measure Recall@50 and nDCG@10; evaluate a cross-encoder reranker and parent-document expansion against the held-out set; compare latency and cost.

**Acceptance criteria.**
1. A baseline is recorded on the held-out set.
2. Each candidate change is measured against the baseline with a stated regression budget.
3. The chosen option has a latency/cost budget and a rollback path.
4. No production dependency is added without a license/security review.
5. If no option clears the budget, record a no-change decision.

**Dependencies:** P2-1. **Risks:** latency, new model download, calibration drift. **Non-goals:** installing Qdrant/pgvector or a second vector store.

**Size:** medium. **Approval:** owner if a new model/dependency is added.

---

## P3-1 — CI billing fix, lint/typecheck/coverage, frontend bugs

**Why.** CI never ran due to a GitHub billing lock; no Python lint/typecheck/coverage; two frontend data bugs.

**Acceptance criteria.**
1. CI runs green on a real runner; all three jobs execute.
2. `ruff` (or equivalent) and a coverage floor are enforced for Python.
3. `vue-tsc` remains; Vitest/build run.
4. FE-01 (duplicate ids) and FE-02 (delete-while-streaming) are fixed with regression tests.
5. The legacy harness and OpenSpec validation run.
6. Test counts are printed and quoted consistently.

**Dependencies:** owner resolves the GitHub billing block. **Risks:** CI flakiness; coverage floor too high initially. **Non-goals:** a full test rewrite.

**Size:** small-to-medium. **Approval:** owner for billing/account.

---

## P3-2 — Docker/Bench parity, upgrade/backup/rollback

**Why.** No Dockerfile/Compose; `apps.json` image never built; no upgrade/backup/restore; version matrix is a declaration.

**Acceptance criteria.**
1. A Docker image builds from the same source and installs the app on a fresh site.
2. Bench and Docker show identical application behavior for `ask`, reads, proposals and the Desk card.
3. A versioned upgrade from the prior release runs `bench migrate` exit 0; a rollback restores the prior state.
4. Backup/restore is tested with a site copy.
5. The supported Frappe/ERPNext/Python/service/index matrix is documented and tested.
6. Real Desk assets/boot/realtime are verified in both deployment forms.

**Dependencies:** P3-1, P2-5. **Risks:** environment drift; migration data loss. **Non-goals:** production deployment or a release approval.

**Size:** large. **Approval:** owner for release scope.

---

## P3-3 — Resolve U1/U2/U4/U7/U8

**Scope.** User-reviewed ADRs for physical tenancy/repository binding, index ownership, service/tool/provider contracts, audit retention/access, and version/packaging policy. Use the evidence from P0–P2.

**Acceptance criteria.**
1. Each ADR states the decision, alternatives, consequences, approver and date.
2. Each decision maps to a code anchor and a test.
3. No decision silently selects a topology or grants consent.
4. The HLD's U-table is updated; no item is marked resolved by documentation alone.

**Dependencies:** P0–P2 evidence. **Risks:** decision paralysis; premature topology choice. **Non-goals:** selecting a vendor or signing a contract.

**Size:** medium. **Approval:** owner for each decision.

---

## P3-4 — MCP and Developer Workbench

**Status:** deferred. No implementation item is authorized. Reopen only with a concrete consumer, trust model, authorization/audit design and an approved OpenSpec change. Do not build MCP as a generic integration surface.

---

## Recommended sequence

```text
P0-1 (legacy code API)  ──┬──> P2-5 (write UI, live CI)
P0-2 (egress grants)  ────┼──> P0-3 (BYOK scope)
P1-1 (confidence bug)  ───┴──> P2-1 (held-out eval) ──> P2-3, P2-6
P1-2 (version-aware)  ──> P1-3 (Desk developer decision)
P1-4 (telemetry)  ──> P2-4 (observability)
P1-5 (records)  ──> P3-1 (CI) ──> P3-2 (release)
```

## Risks to the roadmap

| Risk | Mitigation |
|---|---|
| Security fix breaks a preview workflow | Separate Desk API removal from standalone `tools/edit.py`; document the migration |
| Egress tightening blocks a legitimate deployment | Explicit grants + migration note; no silent fallback |
| Product decisions stall P1 | Time-box the decision; keep P1-1/P2-1 moving independently |
| Evaluation work is under-resourced | Treat the held-out set as a release gate, not optional |
| New dependency creep (reranker, vector store) | Require a measured baseline and owner approval |
| Historical evidence is mistaken for current | Re-run the affected suites in a named environment before quoting |
| Scope creep into MCP/agent loops | Keep the non-goals explicit; fixed router is a feature |

## Non-goals

- Production business writes or production-write approval.
- Cloud/private-data consent or enabling a cloud provider by default.
- An autonomous agent loop or MCP integration.
- Shared multi-workspace routing, Qdrant/pgvector, or a vector-store swap.
- A Developer Workbench.
- ERPNext submit/cancel/delete/workflow transitions or child-table writes.
- A SQL-generation tool.
- A UI redesign or a new frontend framework.
- Model downloads, fine-tuning or a new embedding model without a measured need and approval.
- Treating documentation changes as runtime acceptance.

## Definition of roadmap success

The roadmap succeeds when:

1. No session-reachable privileged code path exists outside an explicit role and root.
2. Egress behavior matches `SECURITY.md` and is testable.
3. Desk answers are version-aware and the developer audience has a decided path.
4. A held-out set and retrieval/grounding metrics gate changes in CI.
5. The live write suite runs repeatably and covers concurrency, restart and migration.
6. A fresh Bench/Docker install, upgrade and rollback are demonstrated.
7. The remaining U-items have recorded decisions with evidence.

## First recommendation

**P0-1.** It combines an unguarded privilege boundary, a GET-able state-changing surface and an Administrator-executable write-to-disk primitive. Approve retiring the Desk-facing M5 code-edit API (or gating it behind a developer capability + app-scoped root + POST-only), and I will implement it on an isolated branch with tests, an ADR, and independent security review.
