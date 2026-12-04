# Current-State Architecture Assessment

**Date:** 2026-12-04
**Scope:** Architecture, technical debt and missing capabilities at `a2c7a0e`.
**Status:** V for source facts; R for recommendations. External practice is cited in the relevant notes.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## What is genuinely strong

1. **Control/inference split is real.** Frappe owns identity, site, policy, conversations, proposals, decisions and audit; inference holds no durable user or workflow state (`ARCHITECTURE.md:186-205`, verified in `api.py`, `proposals.py`, `conversations.py`). This is the correct direction for an ERP assistant.
2. **The normalized write lifecycle is the best-engineered part.** Policy is fail-closed and staging-only (`write_policy.py:222-481`); proposals bind an immutable payload hash and approval snapshot (`proposals.py:1602-1852`); execution rechecks policy, ownership, approval, expiry, target version and permission before writing (`proposals.py:2196-2356`); the executor uses native ORM as the session user with `permlevel` and field checks (`erpnext_write.py:327-610`); audit is fail-closed and append-only (`audit.py:230-330`). The 2026-11-29 disposable-site evidence is credible and bounded.
3. **The Frappe envelope is defensive.** Frozen key sets, exact site binding, no browser-supplied user/site/persona, bounded conversation and authorized-context shapes, anti-oracle denial collapse (`service/auth.py`, `erpnext_read.py`). This is materially better than a forwarding proxy.
4. **The frontend has one HTML sink and a coherent race model.** A single audited `MarkdownBody.vue` boundary, escape-first renderer, fail-closed proposal projection, streaming/final reconciliation with explicit interruption states (see `FRONTEND_UX/FRONTEND_ASSESSMENT.md`).
5. **Documentation discipline is exceptional.** The repository distinguishes current implementation, target direction, unresolved decisions, evidence state and approval provenance. Most projects do not.
6. **Offline test depth is high.** 872 Python tests + 11 live-only tests and 150+ frontend cases statically counted; routing is dataset-driven; write fakes model the Frappe surface. See `TESTING_EVALUATION/TEST_INVENTORY_AND_GAPS.md`.

## Architectural weaknesses

### W1 — Two authority models coexist

The normalized write path is strict, but the legacy M5 code-edit lifecycle still exists beside it with a weaker authority model: `create_tool_proposal`, `approve_tool_proposal` and `execute_tool_proposal` are session-whitelisted without a developer-role check, and the default code root is the installed app root (not a narrow code subtree) (`api.py:1240-1250`, `api.py:1325-1347`, `api.py:1380-1452`). This is not merely debt; it is an unguarded legacy write surface. Execution is Administrator-only and owner-bound, so no normal-user escalation is demonstrated, but the API and GET surface should be retired or gated. See `AI_SECURITY/SECURITY_ASSESSMENT.md` SEC-01.

### W2 — Policy is stated more strictly than it is enforced

`SECURITY.md` says provider configuration is not cloud consent and that cloud transmission needs explicit approved policy. In code, `default_generation_grants()` grants every data class to whatever `GENERATION_PROVIDER` is configured, for every purpose (`rag/egress.py:57-78`). A `.env` edit therefore becomes consent in practice. This is a policy/enforcement contradiction, not a documentation nuance.

### W3 — Retrieval confidence reads the wrong index generation

`retrieve()` builds/uses the active generation's BM25 index (`rag/retriever.py:256`), but `classify_confidence()` calls `get_keyword_index()` with no generation (`rag/retriever.py:366`). That resolves to the legacy collection. If the legacy collection is absent after a managed migration, every RAG turn raises; if it is present, confidence is computed against stale corpus statistics. This is a correctness/reliability defect.

### W4 — Product invariants are not met on the supported path

- **Version-aware:** Desk-attributed requests suppress the live version lookup and return `unavailable_versions()` (`service/main.py:941-942`); generation adds no version preamble on Desk (`orchestrator.py:1287-1289`). `PROJECT.md` makes version-awareness non-negotiable.
- **Developer audience:** Desk chat denies the entire `code` route before dispatch (`orchestrator.py:1187-1194`), while the primary persona is a developer whose representative questions are code-location and hook questions (`PROJECT.md:42-54`). RAG over `our_code` is a partial substitute only when project-scope hints appear.

### W5 — Grounding is prompt-level, not verified

The generator instructs citations and retries when `[n]` markers are absent or a backticked identifier is absent from context (`rag/generator.py:281-393`). There is no claim-to-passage entailment check, no structured citation output, and no detection of a plausible-but-wrong sentence that cites a real passage. `RAGAS` faithfulness is self-judged and has only 8/15 valid rows in the recorded baseline.

### W6 — Index lifecycle is improved but not complete

Generations, manifests and rollback exist (`rag/generations.py`). Residual gaps: the default public ingestion path is still destructive (`ingestion/chunk_and_embed.py:155-166`), BM25 is process-scoped, code edits index a resolution rather than refreshing `our_code`, embedding revision is recorded as `"unknown"`, and there is no incremental update path. See `RAG_ENGINEERING/INDEX_LIFECYCLE.md`.

### W7 — No operational budgets or observability

Telemetry is one JSON log line per successful orchestrated turn (`service/main.py:914-933`). There is no trace, metric, rate limit, queue, cancellation propagation or cost budget. Error paths may emit no telemetry. `refined_question` and `intent_topic` were removed on 2026-12-04; the default line is decision metadata only. See `ENGINEERING_STANDARDS/OBSERVABILITY_AND_RELIABILITY.md`.

### W8 — Release engineering is unproven

CI exists but has never executed a job because the GitHub account is billing-locked (verified 2026-12-04). There is no Docker build, no backup/restore, no upgrade/rollback, no supported version matrix, and no live suite in CI. `apps.json` image build and Bench↔Docker parity are declared, not demonstrated.

### W9 — Self-approval and coarse ACLs

The normalized write path requires the owner to approve their own proposal (`proposals.py:2185-2193`). That satisfies "human-approved" in the narrow sense but not dual control or separation of duties for high-value writes. Retrieval ACLs are coarse tiers, not Frappe permission parity (`rag/acl.py:1-20`); a developer sees the whole site corpus, and role matching is a flat intersection.

## Technical debt inventory

| ID | Debt | Evidence | Impact |
|---|---|---|---|
| TD-01 | Legacy M5 code executor beside the normalized path | `api.py:1240-1452` | Critical security surface |
| TD-02 | Config-as-consent egress default | `rag/egress.py:57-78` | Policy violation, data exposure |
| TD-03 | Wrong BM25 generation in confidence | `rag/retriever.py:366` | Runtime errors or stale gating |
| TD-04 | Desk denies code route | `orchestrator.py:1187-1194` | Primary persona unserved |
| TD-05 | Desk suppresses version lookup | `service/main.py:941` | Version-aware invariant unmet |
| TD-06 | Prompt-only grounding | `rag/generator.py:281-393` | Plausible unsupported answers |
| TD-07 | One chunk per document by default | `rag/retriever.py:319-343` | Long pages lose the right section |
| TD-08 | No reranker | `rag/retriever.py:298-344` | Ranking quality ceiling |
| TD-09 | Confidence thresholds from 15 questions | `config.py:188-225` | Brittle calibration |
| TD-10 | No token/context budget for passages | `rag/generator.py:303-318` | Cost/latency/context overflow |
| TD-11 | Duplicate frontend error message ids | `chatStore.ts:946-961` | Vue patch anomalies |
| TD-12 | Delete-while-streaming resurrection | `chatStore.ts:1127-1145` | Deleted thread reappears |
| TD-13 | Settings raw error leakage | `chatStore.ts:1211-1301` | Operator detail exposure |
| TD-14 | No focus trap / menu keyboard nav | `App.vue`, `HeaderActions.vue` | WCAG 2.2 gaps |
| TD-15 | No Python lint/typecheck/coverage in CI | `.github/workflows/ci.yml` | Quality regressions |
| TD-16 | No ingestion tests | `tests/` | ACL stamping origin untested |
| TD-17 | No held-out quality set | `progress/BLOCKERS.md:156` | Acceptance cannot be evidenced |
| TD-18 | RAGAS dead duplicate + missing `import os` | `evaluation/ragas_eval.py:91-130` | Harness bug |
| TD-19 | Static vs runtime test-count reporting | 883 static vs 992 runtime (discovered per class) | Quote the runtime count; not a defect |
| TD-20 | ~~Active change task inconsistency~~ resolved: 9.4 is open only for a pre-existing site | `openspec/changes/desk-business-write-proposals/tasks.md` | Not a defect |

## Missing capabilities

- Authorized page/DocType/document context (`cur_frm` and route hints) — deferred (R11).
- Decision/execution UI and proposal list — deferred (R17 UI).
- Real-time parity across deployments; reconnect/cancellation semantics (R10).
- Full intra-site ACL parity and site isolation (R13/R18; U1/U5).
- Cloud grant/revocation mechanism (R19; U6).
- Audit retention, redaction policy and access model (U7).
- Versioned corpus and installed-version-aware answers (product invariant).
- MCP and Developer Workbench (explicitly deferred; not missing work).

## Bottom line

The architecture is directionally correct and the new write path is careful. The repository's main risk is **asymmetry**: a hardened new path coexisting with a legacy privileged path, and a policy document that is stricter than the egress implementation. Fix those before adding features. Then close the product-invariant gaps (version awareness, developer Desk capability), then invest in retrieval quality and evaluation infrastructure.
