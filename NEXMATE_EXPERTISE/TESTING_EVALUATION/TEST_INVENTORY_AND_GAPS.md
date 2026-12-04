# Test Inventory and Coverage Gaps

**Date:** 2026-12-04
**Scope:** `tests/`, `frappe_app/erpnext_ai_copilot/tests/`, `frappe_app/frontend/tests/`, CI.
**Status:** V for static counts, source inspection and the local offline runs of 2026-12-04. No live Frappe/model/Docker run was executed.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Inventory

- **Python:** 872 `def test_` methods under `tests/` + 11 in `test_live_write_lifecycle.py` = **883 static tests** (V: regex count). The runtime on 2026-12-04 reports **992 tests, OK, 4 skipped** (Python 3.12.3, `.venv`); the static regex counts definitions, while `unittest` discovers per-class/inherited cases, so the two numbers are not a discrepancy. Quote the runtime count with its environment.
- **Frontend:** 16 Vitest spec files, **161 direct `it(` call sites** (V; 150 use a literal string description, 11 are parameterized/other forms); **177 including expanded cases** (reviewer static count). The recorded run reports 178/178, which is the expanded count; the direct count is not comparable.
- **Legacy harness:** 116 static `check(` call sites; the recorded run reports 134 checks (dynamically expanded).

### Grouping (V)

| Area | Files / static tests |
|---|---|
| Orchestration/routing | `test_orchestrator` 33, `test_conversation` 19, `test_routing_precision` 10, `test_post_live_regressions` 8, `test_employee_mode` 6, `test_routing_eval` 1 driver over 29 cases |
| Retrieval/RAG | `test_acl` 12, `test_acl_retrieval` 7, `test_generations` 17, `test_generator` 12, `test_search_explain` 21 |
| Egress | `test_egress` 16 |
| Auth/capability | `test_service_auth` 5, `test_capability_and_policy_surface` 42, `test_chat_boundary` 24 |
| Frappe gateway/control plane | `test_frappe_gateway` 61, `test_gateway_metadata_dispatch` 49, `test_u5_read_boundary` 27, `test_erpnext_read_adapter` 42, `test_doctype_schema_policy` 71, `test_frappe_isolation` 4 |
| Writes | `test_write_proposals` 50, `test_write_policy` 39, `test_write_executor` 39, `test_write_intent` 32, `test_policy_limits` 32, `test_hardening` 27, `test_write_schema` 18, `test_write_api` 15, `test_durable` 13, `test_write_audit` 10, `test_legacy_replacement` 9, `test_contracts` 8, `test_audit_ledger` 8, `test_debug_transparency` 5 |
| Code tools | `test_edit` 14 (real throwaway Git repo), `test_pathsafe` 15, `test_memory` 6, `test_erpnext` 7 |
| Providers/streaming | `test_streaming` 15, `test_providers` 13, `test_provider_config` 10 |
| Live-only | `test_live_write_lifecycle` 11 (skip unless `NEXMATE_LIVE_FRAPPE=1` + `NEXMATE_LIVE_SITE`) |

## What the tests actually prove

### Strong offline logic coverage

- Write policy decision order, protected fields, allowlists, bounds, idempotency, locks, proposal hashing, decision transitions, executor outcomes and audit behavior have deep unit coverage.
- Gateway envelope, scope validation, metadata dispatch, read adapter refusal collapse and capability derivation are tested against fakes.
- The frontend race matrix (streaming vs final, stale starts, interruption, retry) is unusually thorough for a UI widget.
- `test_edit.py` uses a real throwaway Git repository; `test_pathsafe.py` uses temp dirs; `test_acl_retrieval.py` layer 1 uses a real Chroma collection with fake vectors. These are the most "real" offline tests.

### Structural limits

- **`tests/write_fakes.py`** is a synthetic Frappe module: `FakeDoc.save/insert` only bump counters; `get_all` returns `[]`; permissions are modeled by the test author. The entire write stack proves decision logic and call ordering, not ORM/transaction behavior (`write_fakes.py:1-7`; V).
- **Durable store tests use the JSON-file fallback** (`NEXMATE_DURABLE_FALLBACK=1`), not Frappe tables. Request-rollback durability is structurally untestable offline.
- **LLM calls are mocked** almost everywhere; `test_routing_eval.py` scripts the NLU verdict. The 29-case dataset measures routing wiring, not model behavior.
- **Transport is mocked** for ERPNext, providers and most HTTP boundaries.
- **Realtime is stubbed** in jsdom; real socket behavior is not tested.
- **No real browser/Bench** in CI.

## Coverage gaps

| ID | Gap | Evidence | Impact |
|---|---|---|---|
| TG-01 | No held-out evaluation set | `progress/BLOCKERS.md:156` | Quality acceptance cannot be evidenced |
| TG-02 | No live NLU/generation matrix | `EVALUATION.md:97-101`; mocked routing | Model behavior unproven |
| TG-03 | No ingestion tests | repository search | ACL stamping/chunking untested |
| TG-04 | No realtime/reconnect tests | jsdom stub | Delivery failure modes untested |
| TG-05 | No request-rollback audit durability test | offline fallback only | Audit guarantee unproven |
| TG-06 | No multi-process/restart proposal test | documented open | Concurrency/durability unproven |
| TG-07 | No live `permlevel`, forged-site, oversized-list test | offline only | Read boundary partially proven |
| TG-08 | No Bench/Docker/upgrade/backup test | no CI job | Release gate unproven |
| TG-09 | No retrieval-quality regression gate | manual probe | Quality can regress silently |
| TG-10 | No Python lint/typecheck/coverage | CI | Defects and dead code can merge |
| TG-11 | Live suite not in CI | skip-gated | Most valuable tests are least run |
| TG-12 | Test-count reporting | 883 static vs 992 runtime | Resolved: quote the runtime count; static count is a lower bound |

## CI state

Three jobs as described in `FRAPPE_ERPNext/PACKAGING_AND_RELEASE.md`. The latest `main` run (46289164850) failed in 5 seconds with no steps; the recorded annotation is an account billing lock. Nine Dependabot PRs are open with failing runs. CI is written but unproven.

## Recommendations (R, ordered)

1. **Build a committed held-out set** (≥100–300 questions with gold pages, positives, negatives and insufficient-evidence cases). This unlocks TG-01, TG-09 and credible quality claims.
2. **Fix and run the evaluation harness in CI** (see `EVALUATION_HARNESS_ASSESSMENT.md`); upload artifacts instead of leaving them in gitignored `data/`.
3. **Add ingestion tests** with a tiny fixture corpus; assert ACL stamps on every chunk and that a missing stamp fails.
4. **Add a real-Frappe CI job** (`workflow_dispatch` or scheduled) for the 11 live tests, plus multi-process and restart cases.
5. **Make the ACL embedding layer deterministic in CI** (tiny hash-based embedding or cached model) so the end-to-end candidate-exclusion test never skips.
6. **Add `ruff` and coverage with a floor**; resolve the dead `run_ragas` code the linter would catch.
7. **Add a real-browser smoke test** (Playwright) for Desk assets, history restore and streaming fallback.
8. **Reconcile the test-count evidence**: print the count in CI and quote the same number in docs.

## Runtime evidence (2026-12-04)

- Python: `Ran 992 tests in 27.362s`, `OK (skipped=4)`, exit 0. Skips: three `test_acl_retrieval` tests (offline, embedding model not cached) and one `test_legacy_replacement` test (dirty tree from the uncommitted audit notes).
- Frontend: 16 files / 178 tests passed; `vue-tsc --noEmit` exit 0; Vite build 44 modules (JS 145.53 kB, CSS 26.58 kB); legacy harness 134 PASS / 0 FAIL.
- OpenSpec: 2 changes / 0 failed; 18 specs / 0 failed; long-requirement INFO notices only.

## Evidence limits

- The three ACL full-retrieval tests and the dirty-tree legacy test skipped; no Chroma store, live Frappe, model, Docker build or CI run was available.
- Historical pass counts are reported evidence; the local run above is current for this checkout.
- Static counts are exact for the checked-out baseline but do not expand per-class/inherited or parameterized cases.
