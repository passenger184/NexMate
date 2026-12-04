# Takeover Audit — Read-Only Engineering Assessment

**Date:** 2026-12-04
**Baseline:** `a2c7a0e` (`docs: record the cleanup commit and CI account block`), branch `main`, remote `origin/main` at the same commit.
**Scope:** Repository `/home/nexmate/NexMate`, WSL host `NexMate (WSL)`.
**Status:** Verified audit; historical live evidence is reported, not rerun; offline suites were rerun on 2026-12-04.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.
**Mode:** Read-only. No product code, runtime configuration, dependency, database, Docker container or external account was changed. Only `NEXMATE_EXPERTISE/` notes were created and `progress/CURRENT.md`/`progress/JOURNAL.md` updated (all uncommitted).
**Auditor:** NexMate Architect.

## 1. Executive summary

NexMate is a real, carefully documented ERPNext assistant with a sound control-plane direction, a strong normalized write lifecycle, a defensible Frappe authorization boundary and an unusually honest evidence culture. It is not production-ready, and the repository says so.

The audit found six issues that matter more than feature gaps:

1. **A legacy code-edit API is session-reachable without a developer-role gate** and defaults to the NexMate app root. The malformed permission call blocks non-Administrators at execution, and execution is owner-bound, so no normal-user escalation is demonstrated. The unguarded API and GET-able state changes are still defects (proposal spam, CSRF exposure, an Administrator-only write primitive). It should be retired or gated; do not describe it as active normal-user RCE.
2. **Egress policy is not enforced as written.** Selecting a cloud provider in `.env` automatically grants prompts, history, company content and live results. `SECURITY.md` says configuration is not consent.
3. **Confidence classification reads the legacy BM25 generation** while retrieval uses the active generation. This is a latent runtime failure and a quality bug.
4. **Two product invariants are not met on the supported Desk path:** version-aware answers are suppressed, and the developer code route is denied despite the primary persona being a developer.
5. **Evaluation cannot support a quality claim:** no held-out set, self-judged RAGAS with 8/15 valid rows, mocked routing, gitignored artifacts.
6. **Release evidence is unproven:** CI is written but blocked by a GitHub billing lock; no Docker build; no upgrade/backup/rollback; no live suite in CI.

The normalized write path, read boundary, metadata gate and frontend HTML boundary are the parts to protect and build on.

## 2. What was verified

### 2.1 Repository and architecture (V)

- Branch, HEAD and remote are `main`/`a2c7a0e`; no divergence. Nine Dependabot PRs are open; no human PR is open.
- Two request paths exist: the supported Desk path (browser → Frappe → private inference) and the standalone `/ui` preview (service credential or explicit dev opt-in).
- Frappe owns conversations, proposals, decisions, execution and audit; inference is stateless for user/workflow data.
- The seven response routes and six NLU kinds are implemented as documented; `troubleshoot` is not an eighth route.
- The gateway envelope is frozen, site-bound, and validates every server-derived block before routing.
- Business reads run as `frappe.session.user` with native permissions, explicit field projection, field-level enforcement, one audit event and anti-oracle denial.
- Metadata is capability-gated before existence/policy, with a five-field projection and bounds.
- The normalized write lifecycle implements staging-only policy, protected fields, allowlists, immutable payload/approval hashes, owner/site binding, expiry, idempotency, target locks, uncertain-outcome reconciliation and fail-closed audit.
- The Vue frontend has one `v-html` sink, an escape-first renderer, same-origin Frappe calls with CSRF, no browser secrets, a fail-closed proposal projection and a read-only proposal card.
- Active OpenSpec changes: `desk-business-write-proposals` (Phase 1B; 9.4 is intentionally open for a pre-existing site, 10.4–10.5 for deferred UI) and `migrate-desk-ui-to-vue` (delivered; legacy removal deferred).

### 2.2 Inventory and runtime verification (V)

- 872 `def test_` methods under `tests/`, 11 live-only tests, 161 direct frontend `it(` call sites (177 including expanded cases), 16 frontend specs.
- **Runtime on 2026-12-04 (local `.venv`, Python 3.12.3):** `PYTHON_DOTENV_DISABLED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 LITELLM_LOCAL_MODEL_COST_MAP=True .venv/bin/python -m unittest discover -s tests` → **`Ran 992 tests in 27.362s`, `OK (skipped=4)`**, exit 0.
- **Skips (4):** three `test_acl_retrieval.FullRetrieveScopeTest` tests skipped because the `bge-small-en-v1.5` embedding model is not cached and the host is offline; one `test_legacy_replacement.LegacyReplacementTest.test_legacy_ram_proposal_not_honored_for_execute` skipped because the working tree is dirty (this audit's uncommitted notes). The recorded 2026-11-29 run had 1 skip; the difference is environmental, not a regression.
- **Frontend (Node 22.23.5, Yarn 1.22.22, `yarn install --frozen-lockfile`):** Vitest **178/178 passed in 16 files** (4.44s), `vue-tsc --noEmit` exit 0 (2.10s), Vite 8.4.0 build 44 modules (JS 145.53 kB, CSS 26.58 kB), legacy harness **134 PASS / 0 FAIL**. `node_modules` and `public/dist` are gitignored; no lockfile change.
- **OpenSpec:** `npx @fission-ai/openspec@1.13.0 validate --changes --strict` → 2 passed / 0 failed; `--specs --strict` → 18 passed / 0 failed (long-requirement INFO notices only).
- Dependencies are pinned in `requirements.txt`: LlamaIndex 0.14.24, Chroma 1.5.9, sentence-transformers 6.0.0, LiteLLM 1.98.0, FastAPI 0.141.1, torch 2.13.0 (CPU install).
- All 144 Python and JSON files parse under `ast.parse`/`json.load`; no syntax errors.
- **Still absent:** a Chroma index, a live Frappe Bench/MariaDB, a Docker build and a model/provider. No live read/write, realtime, NLU or RAGAS run was performed.
- **Test-count reconciliation:** the 992 dynamic tests and 883 static `def test_` count are both correct; the static regex counts definitions, while test discovery expands per-class/inherited cases. There is no test-count defect; the earlier "unexplained discrepancy" is resolved.

### 2.3 Claims checked against code (V)

| Claim | Verdict | Evidence |
|---|---|---|
| Browser never holds the service key on Desk | True | `gateway.ts:110-125`; only same-origin `api.*` |
| Frappe derives user/site/persona | True | `api.py:865-910`, `service/auth.py:405-439` |
| Inference cannot authorize a read | True | `erpnext_read.py:344-550`; reads run in Frappe |
| Writes are draft-only and human-approved | True for the normalized path | `write_policy.py`, `proposals.py`, `erpnext_write.py` |
| Legacy write routes are retired | True for inference `/tools/erpnext_write/*` | `service/main.py:588-593` |
| Legacy M5 code-edit API is retired | **False** | `api.py:1240-1452` still reachable |
| Provider configuration is not consent | **False in code** | `rag/egress.py:57-78` grants configured provider |
| Version-aware on Desk | **False** | `service/main.py:941-942`, `orchestrator.py:1287-1289` |
| Developer code route on Desk | **Denied** | `orchestrator.py:1187-1194` |
| Realtime verified on the last site | **No** | buffered fallback; docs say so |
| CI proves the suite | **No** | billing-locked, no steps run |
| Docker packaging verified | **No** | no Dockerfile/Compose; never built |
| Production writes authorized | **No** | M7 DENIED/PENDING |
| Cloud consent granted | **No** | M7 NO GRANT; code default contradicts |

## 3. What could not be verified

| Item | Why | Consequence |
|---|---|---|
| Python unit suite | Ran locally: 992 OK, 4 skipped (3 offline embedding tests, 1 dirty-tree test) | Core offline logic is current; retrieval ACL layer 2 and the dirty-tree legacy test were skipped |
| Frontend tests/typecheck/build | Ran locally: 178/178, typecheck clean, build clean | jsdom only; real browser/Desk still unverified |
| Live Frappe reads/writes/permissions | No Bench/MariaDB; no disposable site provisioned for this audit | Permission/transaction claims are source-inspected + reported |
| Real-time delivery | No Frappe socket/browser | Buffered fallback only |
| Model quality / NLU / RAGAS | No model, corpus or embedding model | Quality findings are structural, not measured |
| Docker build/parity | No Dockerfile/Compose; no image build | Release gate unproven |
| CI result | GitHub account billing lock; jobs never started | No CI evidence |
| Content of `.env`/site config | Deliberately not read | Deployment-specific provider/site state unknown |
| `frappe.has_permission` behavior in the legacy executor | Checked against Frappe v16.63.1 source; target 16.31/16.33 not run | Administrator-only and owner-bound execution; no normal-user escalation demonstrated |
| Current corpus counts | `data/` absent | Historical counts are not a present inventory |
| List-path field-level `permlevel` enforcement | No live Frappe; `_list_read` calls `frappe.get_list` without an explicit `apply_fieldlevel_read_permissions` step | The document path applies it; list behavior must be verified on the target v16 patch level |
| 992 vs 883 test count | Resolved: 992 dynamic (discovered cases), 883 static regex | Not a defect; quote the runtime count with environment |

## 4. Findings

Severity is based on potential impact and current evidence. "Potential" means the code path exists but live exploitability was not tested.

### F-01 — HIGH (potential): legacy code-edit API lacks a developer-role gate

**Evidence:** `api.py:1240-1250` (`create_tool_proposal`), `:1280-1308` (approve/reject), `:1380-1452` (execute); all require `_gateway_context` (site `nexmate_service_key` + inference URL configured) and an authenticated non-Guest session; `proposals.py:561-565` (only `code_edit` accepted); `api.py:1325-1347` (default root = the NexMate app root `apps/erpnext_ai_copilot`; git works only if that root is a checkout); `api.py:1430-1439` (write + git commit); `proposals.py:959-972` (malformed `has_permission` call).

**Impact (verified against Frappe v16.63.1, 2026-12-04):** any authenticated user can create and self-approve a code-edit proposal without a developer role. Execution is narrower: the malformed `has_permission(doc.doctype, doc.name, ...)` call returns `False` for an unknown ptype for every non-Administrator, so only an **Administrator** can execute, and execution is owner-bound (`actor == proposal.actor`). A normal user cannot create a proposal owned by an Administrator; an Administrator cannot execute someone else's proposal. The residual risks are proposal spam/DoS, state-changing GET/CSRF exposure, and an Administrator being able to execute their own tracked-file overwrite under the app root. A full CSRF chain needs the Administrator to own the proposal and the attacker to know its random id; "one-click normal-user RCE" is **not demonstrated**. The missing role gate and GET surface are still defects; severity HIGH (design), not an active escalation. Re-verify on the target 16.31/16.33 patch level.

**Recommendation:** retire the M5 code-edit session API (keep the standalone preview's `tools/edit.py`), or gate it behind a developer capability and an app-scoped root with POST-only methods. Add negative tests for a non-developer session. See roadmap P0-1.

### F-02 — HIGH: egress default grants the configured provider everything

**Evidence:** `rag/egress.py:57-78` grants all four data classes for all five purposes to `GENERATION_PROVIDER`; `SECURITY.md:188-209` says configuration is not consent.

**Impact:** a cloud provider can receive company content without a recorded grant, data-class scope or revocation. This is the largest policy/enforcement contradiction.

**Recommendation:** explicit grant source separate from provider selection; fail closed for non-local providers without one; record grants and revocation; test that selecting a provider alone transmits nothing. Roadmap P0-2; owner decision U6.

### F-03 — HIGH: BYOK cloud consent is broader than the policy

**Evidence:** `provider_config.py:302-344` (when `allow_user_model_configs` is enabled, a user can create a cloud connection and self-consent); `rag/model_config.py:45-53` (all four data classes, any purpose); `rag/providers.py:18`; `provider_config.py:128-130` (the setting defaults false).

**Impact:** a user can send company documents and live results to a provider of their choice without an administrator approving that provider/data-class combination. This may be a product decision, but it is not recorded as one.

**Recommendation:** administrator allowlist or auditable per-user grant with scope/expiry; decide and record. Roadmap P0-3; D-03.

### F-04 — HIGH: confidence uses the wrong BM25 generation

**Evidence:** `rag/retriever.py:256` uses `get_keyword_index(generation)`; `:366` calls `get_keyword_index()` → legacy collection (`rag/keyword_index.py:233-259`).

**Impact:** if the legacy collection is gone, every RAG turn fails at confidence; if present, gating uses stale corpus statistics.

**Recommendation:** pass the active generation explicitly and test legacy/managed-only stores. Roadmap P1-1.

### F-05 — HIGH (product): version-aware invariant unmet on Desk

**Evidence:** `service/main.py:941-942` returns `unavailable_versions()` for attributed requests; `orchestrator.py:1287-1289` adds no version preamble on Desk; `PROJECT.md:66-74` makes version awareness non-negotiable.

**Recommendation:** Frappe sends installed Frappe/ERPNext versions in the envelope; inference injects them into generation; add tests. Roadmap P1-2; D-04.

### F-06 — HIGH (product): Desk denies the code route

**Evidence:** `orchestrator.py:1187-1194`; primary persona in `PROJECT.md:42-54`.

**Impact:** the supported Desk path cannot answer code-location/hook/controller questions that route to `code`.

**Recommendation:** decide whether Desk is developer-capable (read-only code search/explain under a role) or employee-only. Roadmap P1-3; D-05.

### F-07 — MEDIUM: grounding is prompt-level, not verified

**Evidence:** `rag/generator.py:281-393` checks `[n]` presence and backticked identifiers only; no claim-level entailment; `[n]` indices are not validated against the source count.

**Impact:** plausible unsupported answers can pass every check.

**Recommendation:** claim→chunk→quote structure with quote verification; validate indices; independent judging. Roadmap P2-3.

### F-08 — MEDIUM: evaluation cannot support a quality claim

**Evidence:** 15 questions, self-judge, 8/15 valid faithfulness rows, no held-out set (`progress/BLOCKERS.md:156`), mocked routing, dead `run_ragas` with missing `import os` (`evaluation/ragas_eval.py:91-130`), gitignored artifacts.

**Recommendation:** held-out set, retrieval metrics, independent judge, CI artifact, pass^k. Roadmap P2-1/2-2.

### F-09 — MEDIUM: release engineering unproven

**Evidence:** CI billing-blocked with no steps; no Dockerfile/Compose; no upgrade/backup/rollback; live suite not in CI; dynamic 0.1.0 and `Frappe >=16`.

**Recommendation:** fix CI, add lint/coverage, build Docker, run install/update/backup/rollback gates. Roadmap P3-1/3-2.

### F-10 — MEDIUM: frontend correctness bugs

**Evidence:** duplicate error message ids (`chatStore.ts:946-961`); delete-while-streaming can resurrect a deleted thread (`chatStore.ts:1127-1145`); settings error detail (`:1211-1301`); no focus trap; no `aria-live`; IME Enter.

**Recommendation:** fix the two data bugs, then accessibility. Roadmap P3-4.

### F-11 — MEDIUM: observability and limits absent

**Evidence:** one JSON log line, no trace/metrics/rate limit; content fields were removed from default logs on 2026-12-04; daemon-thread streaming without cancellation (`service/main.py:669-706`).

**Recommendation:** trace id, metrics, content-free logs, budgets, cancellation. Roadmap P2-4.

### F-12 — LOW: OpenSpec/ADR record inconsistencies

**Evidence:** `migrate-desk-ui-to-vue` delivered but active; no ADR for the old code-edit privilege model (now retired). Task 9.4 is intentionally open for a pre-existing site; the 2026-11-29 run used a new disposable site, so it is not an inconsistency.

**Recommendation:** reconcile before archive; add the missing ADR or retire the path. Roadmap P1-1/P3-3.

## 5. Daily status at audit time

- `main` and `origin/main`: `a2c7a0e`, no divergence.
- Open PRs at audit time (2026-12-04): 9 Dependabot PRs, all with failing CI runs (account billing lock). No human PR.
- CI: written, three jobs, never started on `main` due to the billing lock; latest run 46289164850 failed in 5s with no steps.
- Active changes: two; no implementation milestone active; M7 closed with release NOT READY, production writes DENIED/PENDING, cloud consent NO GRANT.
- Local verification: 992 Python tests OK / 4 skipped; Vitest 178/178; typecheck/build clean; legacy harness 134/0; strict OpenSpec 2/0 + 18/0.
- Working tree: untracked `.opencode/agents/nexmate-*.md` and `NEXMATE_EXPERTISE/`; modified `progress/CURRENT.md` and `progress/JOURNAL.md`. No product code, runtime config or data change.

## 6. Audit confidence

**High confidence:** code-level authorization, envelope, read/metadata boundaries, write lifecycle logic, frontend HTML sink, offline Python/frontend suites, OpenSpec status, CI state.
**Medium confidence:** runtime behavior of the write lifecycle (historical live evidence, not rerun), egress deployment impact (no env), frontend race impact (tests, no real browser), SEC-01 exploitability (Frappe source checked; target patch level not run).
**Low/unverified:** model/NLU quality, retrieval quality (no corpus/embeddings), realtime, Docker/Bench parity, actual corpus state, performance.

### Independent review disposition

Two independent read-only reviews were run (general subagents, model `opencode-go/glm-5.3-flash`, 2026-12-04).

**Security review — PASS with corrections.** It checked the security findings against Frappe v16.63.1 source. Adopted:

1. SEC-01 was over-severe. The malformed `has_permission` call returns `False` for an unknown ptype for non-Administrators, so execution is Administrator-only; the finding is **HIGH**, not arbitrary-employee RCE.
2. Execution is also owner-bound (`actor == proposal.actor`); a normal user cannot create a proposal owned by an Administrator. The "one-click CSRF" characterization overstates the chain; the residual risks are proposal spam/DoS, state-changing GET/CSRF exposure, and an Administrator-only write primitive.
3. SEC-04 was incomplete: the BYOK save/delete/set-active methods are also GET-able and state-changing; they are now included.

**Fact-check review — PASS with corrections.** It re-checked the nine core claims and the supporting notes. Adopted:

1. The default code root is the **NexMate app root** (`apps/erpnext_ai_copilot`), not the Bench `apps/` directory. `frappe.get_app_path` resolves to the package directory, whose parent is the app root; the earlier "Bench apps/" gloss was wrong. If the app root is a Git checkout, the executor can run there; the documented manual copy may omit `.git`. The target is limited to the app's tracked files, not other installed apps.
2. The frontend count is **161 direct `it(` call sites**, not 150; 150 use a literal description and 11 are parameterized/other forms.
3. The code-edit path requires a configured gateway (`_gateway_context`); an unconfigured site throws before creating a proposal.
4. The Dependabot-PR count is time-sensitive and is dated 2026-12-04.

Both reviewers returned **PASS** on the audit and roadmap after these corrections. No reviewer edited files.

## 7. Recommended next task

**P0-1: retire or gate the legacy M5 code-edit API.** It combines a missing role gate, a GET-able state-changing surface and an Administrator-executable write-to-disk primitive. It should precede feature work. It needs owner approval because it removes an API surface; the recommended shape is to delete the Desk-facing M5 methods and keep the standalone `tools/edit.py` preview flow.

The full prioritized roadmap, acceptance criteria, dependencies, risks and non-goals is in `ARCHITECTURE/ENGINEERING_ROADMAP.md`.

## 8. Evidence index

- Repository map: `RESEARCH/REPOSITORY_MAP.md`
- Sources: `RESEARCH/SOURCE_REGISTER.md`
- Architecture assessment: `ARCHITECTURE/CURRENT_STATE_ASSESSMENT.md`
- Security: `AI_SECURITY/SECURITY_ASSESSMENT.md`, `AI_SECURITY/EGRESS_AND_PRIVACY.md`
- Retrieval/index: `RAG_ENGINEERING/RETRIEVAL_ASSESSMENT.md`, `RAG_ENGINEERING/INDEX_LIFECYCLE.md`
- Chatbot: `CHATBOT_ENGINEERING/CONVERSATIONAL_ROUTING.md`, `CHATBOT_ENGINEERING/GROUNDING_AND_ABSTENTION.md`
- Frappe: `FRAPPE_ERPNext/CONTROL_PLANE_AND_PERMISSIONS.md`, `FRAPPE_ERPNext/WRITE_LIFECYCLE_ASSESSMENT.md`, `FRAPPE_ERPNext/PACKAGING_AND_RELEASE.md`
- Frontend: `FRONTEND_UX/FRONTEND_ASSESSMENT.md`, `FRONTEND_UX/ACCESSIBILITY_AND_SECURITY.md`
- Tests/eval: `TESTING_EVALUATION/TEST_INVENTORY_AND_GAPS.md`, `TESTING_EVALUATION/EVALUATION_HARNESS_ASSESSMENT.md`
- Decisions: `DECISIONS/OPEN_QUESTIONS.md`, `DECISIONS/ADR_REVIEW.md`
