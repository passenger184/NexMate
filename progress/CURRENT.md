## 2026-12-09 — RAG generation moves to Muse Ember 1.1 Free (max)

Owner directive. `GENERATION_MODEL`, the generation allowlist, tests and binding spec now use proxy `muse-ember-1.1-free` (OpenCode Go `opencode-go/muse-ember-1.1-free`). The LiteLLM proxy config gained the model and the proxy was restarted; its authenticated model list reports 32 models including `muse-ember-1.1-free`; a minimal completion returned `OK` (cost 0). The code/gate judge is also Muse Ember; the RAGAS judge remains GLM-5.3. Existing DeepSeek-era dev metrics need a fresh baseline. No production-write, cloud-consent or release approval.

## 2026-12-09 — RAG code/gate judge moves to Muse Ember 1.1 Free (max)

Owner directive. `rag-judge` now uses `opencode-go/muse-ember-1.1-free#max`; the bot main stays SubQ, the bot small/fast model and RAG generation stay DeepSeek V4.1 Flash, and the RAGAS judge stays GLM-5.3. No production-write, cloud-consent or release approval.

## 2026-12-08 — model policy: GLM-5.3 replaces GLM-5.3-Flash

Owner directive: every active GLM role now uses `opencode-go/glm-5.3` (variant `max` where the config selects one; LiteLLM proxy model `glm-5.3`), replacing `glm-5.3-flash`. Applied to the Architect small model and its reviewer/researcher/security agents, the RAG bot's RAGAS judge, and the RAG spec/config/allowlist/tests. Historical evidence retains the old id. No production-write, cloud-consent or release approval.

## 2026-12-08 — P3-3 decision evidence (partial; U1/U7/U8 tests, U8 policy)

Worktree `/home/nexmate/NexMate-p3-3`, branch `p3-3-decision-evidence`
(base `main` `642ce02`). The local slice did not push, merge or deploy; after
review, `48bb9c7` was fast-forwarded to `main` and deployed (below). No RAG
branch or RAG/LanceDB/knowledge code was touched. **No U-item is marked fully
verified**; U2/U4 are RAG-branch evidence, and retention/RPO/RTO plus Docker
Python parity remain P3-2 gaps.

**Added tests.** `tests/test_p3_3_decisions.py` (13 tests): U1 public-doc
global metadata, private per-site (same company), restricted role overlap,
fail-closed unstamped/invalid metadata, and the gateway form surface excludes
`site`/`user`/`scope`; U7 persistent-key replay never executes twice,
uncertain→confirmed read-back→no duplicate, and audit append-only/redacted/
actor+site bounded; U8 Python/Frappe bounds, SemVer 0.x, `apps.json`, pinned
`frappe/erpnext:v16.33.0`, normal `bench migrate`. Added
`tests/test_write_proposals.py::test_uncertain_write_blocks_replay_until_reconciled`
for the normalized business-write path.

**Narrow fix found by the new U7 audit test.** The fallback
`audit.query_by_correlation` filter let a caller with a matching `actor` read
entries from another `site`; it now requires actor **and** site (the explicit
`NEXMATE_TEST_IS_MANAGER=1` test override is unchanged). The Frappe-side
per-correlation owner visibility was not changed.

**U8 metadata.** `frappe_app/pyproject.toml` now declares
`requires-python = ">=3.12"` and `frappe = ">=16,<17"`; `__version__` stays
`0.1.0`. The live v16.33.0 image's Python 3.14 is not silently capped with
`<3.13`; exact Python-3.12 Docker parity is P3-2.

**Evidence report.**
`NEXMATE_EXPERTISE/ARCHITECTURE/P3-3_DECISION_EVIDENCE.md` maps U1/U2/U4/U7/U8
to decisions, anchors, existing/new tests, status and gaps. `ARCHITECTURE.md`
and `DECISIONS.md` were not edited (shared documentation; decisions already
recorded).

**Verification (local only, no GitHub Actions/CI):**
- First `scripts/local-checks.sh` run stopped at frontend typecheck:
  `vue-tsc: not found` (fresh worktree had no `frappe_app/node_modules`).
  Fixed with `cd frappe_app && corepack yarn install --frozen-lockfile`
  ("Done in 2.18s"); no tracked file changed.
- `scripts/local-checks.sh` → exit `0`: ruff "All checks passed!";
  `Ran 1096 tests in 44.809s`, coverage `TOTAL 7965 1933 76%` (floor 75);
  frontend typecheck passed, vitest `17 files / 200 tests passed`, vite build
  emitted `copilot.bundle.B6sglrHQ.js` / `copilot.bundle.DegyEauP.css`;
  OpenSpec strict `18 passed, 0 failed (18 items)`.
- `git diff --check` → exit `0`.

**Remaining gaps reported, not claimed:** U1 Knowledge Sources repository
registry/repository→site mapping and v16 public-index filtering; U2
generation/publish/rollback/deletion evidence; U4 `/api/v1/`/`contract_version`,
signed context, deadlines/cancellation, provider conformance, realtime;
U7 one-year retention, RPO 15m/RTO 24h, and the legacy `code_edit` fallback's
`succeeded`/`reconciled`-only dedup (same-key `pending`/`approved`/`uncertain`
retries can create a new proposal; the Frappe branch has no creation-time
dedup; dormant today with no non-test callers or product-API path, not fixed);
U8 Python-3.12 Docker parity, Docker matrix, backup/restore/rollback.

**Review and live deployment (2026-12-08).** Independent code and security
reviews returned PASS. The security review confirmed the fallback audit
actor+site fix is strictly narrower and fail-closed, and that the legacy
`code_edit` dedup gap is dormant (no non-test callers, not whitelisted); the
evidence wording was widened to `pending`/`approved`/`uncertain` and the
Frappe branch's lack of creation-time dedup. `48bb9c7` was fast-forwarded to
`main`; the watcher reported
`deploy ok 48bb9c774b8255161c2b75c7dfa010764136afd0`; `http://localhost:8099`
returned HTTP 200. P3-3 changes are tests/docs/audit/packaging only; no
frontend bundle change, no U-item marked verified, no production write or
Administrator password change.

## 2026-12-08 — P3-3 owner decisions recorded

The product owner approved U1/U2/U4/U7/U8 (see `DECISIONS.md`): U1 v1 single-site, future shared inference with strict site isolation, public docs shared read-only, private knowledge per site, explicit repository mapping; U2 Option A AI-owned rebuildable index with Frappe authorization and complete deletion; U4 HTTP+JSON, M2 service auth, versioned `/api/v1/`, signed user context, tools through Frappe, Frappe realtime, provider adapters, no message bus v1; U7 at-least-once idempotent execution with reconcile-before-retry, append-only audit/RBAC/redaction, default 1-year retention, RPO 15m/RTO 24h verified by restore tests; U8 v16-only first, Python 3.12, SemVer 0.x, Bench + Docker, bench migrate, tested backup/restore/rollback. The U-table is updated; implementation and test evidence remain pending. No production-write, cloud-consent or release approval is granted. P3-3 code/test anchors follow; the RAG branch is untouched.
## 2026-12-08 — P3-1 local-only quality: FE-01/FE-02 + local lint/coverage

Local-only slice of P3-1 on branch `p3-1-local-quality` (base `main` `10d3cc3`)
in the isolated worktree `/home/nexmate/NexMate-p3-1`. No CI, no push/merge,
no live stack, no production writes, and no change to the proposal inbox/card
or `requirements.txt`/RAG code.

**FE-01 — duplicate message ids after consecutive errors (fixed).**
`appendError` in `frappe_app/frontend/src/services/chatStore.ts` previously
allocated `id: last?.id || nextMessageId++`, so a pushed error reused the
trailing non-assistant id. It now reuses an id only when replacing the trailing
assistant turn (`last && last.role === "assistant" ? last.id :
nextMessageId++`); every pushed error gets a fresh id. Regression test
`Desk consecutive failed loads allocate unique message ids (FE-01)` in
`frappe_app/frontend/tests/conversation.spec.ts` puts two failing
`selectConversation` loads in flight so the second failure lands while the
first error is the trailing non-assistant message, then asserts all
`state.messages` ids are unique and both errors render
(`.cp-msg` length 2). Verified the test **fails on the pre-fix
`chatStore.ts`** (duplicate id) and passes with the fix.

**FE-02 — delete-while-streaming (fixed).** `deleteConversation` now returns
immediately when `state.busy || state.streaming`, before `window.confirm` and
before any `reset_conversation` call (matching `selectConversation`). This
prevents a pending response from rewriting `conversationId` and resurrecting a
deleted thread. Regression test `Desk refuses to delete the active thread while
streaming (FE-02)` starts a pending `ask`, calls `deleteConversation`, and
asserts `confirm` is not called, no `reset_conversation` request is issued, and
the thread/messages remain; it then resolves the stream. Verified it **fails on
the pre-fix store**. Existing non-streaming delete tests still pass.

**Local tooling (no CI).** Added `requirements-dev.txt` pinning the tools
installed into the shared host venv `/home/nexmate/NexMate/.venv`:
`ruff==0.17.6`, `coverage==7.18.0` (`ruff 0.17.6`, `coverage 7.18.0`). Added
`ruff.toml` with a deliberately minimal scope — `select = ["E9", "F63", "F7",
"F82"]` (syntax + undefined names) — and excludes for `.venv*`, `node_modules`,
`public/dist`, `build`, caches, and `evaluation/`. `evaluation/` is excluded
because it is the parked P2-1 RAGAS evaluation owned by the RAG Architect; its
two pre-existing `F821` (`os` undefined in `evaluation/ragas_eval.py`) were
left untouched per the boundary. Added `.coveragerc` measuring `capabilities`,
`config`, `orchestrator`, `ingestion`, `rag`, `service`, `tools`, `frappe_app`
(omitting tests/frontend/evaluation/venv) with `fail_under = 75`. Added
`scripts/local-checks.sh` (ruff → coverage+unittest → frontend
typecheck/test/build → OpenSpec strict).

**Tool output stays outside the checkout.** `.gitignore` is a likely shared
file with the RAG branch, so it was **not modified** (the earlier addition was
reverted). `local-checks.sh` creates a private cache root
`${XDG_CACHE_HOME:-$HOME/.cache}/nexmate` (mode 700) and exports
`RUFF_CACHE_DIR`/`COVERAGE_FILE` beneath it; `ruff.toml`/`.coveragerc` carry no
absolute paths. The script fails if `.coverage`, `.ruff_cache` or `htmlcov`
appears in the worktree, and `git status` is clean after a full run.

**No-network mode.** `SKIP_OPENSPEC=1` skips only the OpenSpec step with
`SKIP: SKIP_OPENSPEC=1 (no network fetch)` and still runs everything else. The
default `npx --yes @fission-ai/openspec@1.13.0` fallback fetches and executes
that exactly pinned third-party CLI from the npm registry as the local user; it
is manual-only and not a project/runtime dependency.

**Coverage floor derivation.** Measured `coverage report --format=total` =
**75.71%** (6030/7965 statements; a clean run measured 75.73%, 6032/7965 — the
small variance is a conditionally skipped line). Floor = round down to **75**.

**Evidence (exact, from `./scripts/local-checks.sh`, exit 0).**
- Default run: full checks plus OpenSpec strict (`--changes` 5/0,
  `--specs` 18/0); `git status` clean.
- `SKIP_OPENSPEC=1` run: same suite, OpenSpec skipped with the message above;
  a shim `npx` on `PATH` was **not** invoked; `git status` clean.
- `ruff check .` → `All checks passed!` (cache under the private root)
- `PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m coverage run -m unittest discover -s tests`
  → `Ran 1082 tests`, `OK (skipped=1)` on a dirty tree; clean-tree runs show
  plain `OK` (the one skip is the dirty-tree legacy test). `coverage report`
  `TOTAL 7965 1933 76%`,
  `fail_under=75` satisfied
- `corepack yarn typecheck` → clean (`vue-tsc --noEmit`)
- `corepack yarn test` → `Test Files 17 passed (17)`, `Tests 200 passed (200)`
- `corepack yarn build` → 47 modules, JS 162.25 kB / CSS 30.44 kB (output under
  the pre-existing ignored `frappe_app/erpnext_ai_copilot/public/dist/`)

**Scope notes / blockers.** GitHub Actions is retired: nothing under
`.github/workflows` was edited and no CI was run. The legacy vanilla IIFE
harness was retired 2026-12-05 and was not reintroduced. No live verification
was claimed by the local slice.

**Independent review and live deployment (2026-12-08).** Code review PASS:
both regression tests fail on the pre-fix store and pass at the tip; the diff
stays within P3-1, `.gitignore` is unchanged from base, and no RAG/CI/P2-5
surface moved. Security review PASS; its non-blocking npx-fetch and `/tmp`
findings were hardened in `3eaa1ac` with a private `~/.cache/nexmate` cache root
(mode 700) and a `SKIP_OPENSPEC=1` no-network path. `3eaa1ac` was fast-forwarded
to `main` and the watcher reported
`deploy ok 3eaa1ac8286314f11cdbe8a81de5d2c9b8332e58`; `http://localhost:8099`
returned HTTP 200 and Desk loaded `copilot.bundle.B6sglrHQ.js` /
`copilot.bundle.DegyEauP.css` — a new JS hash versus P2-5's `ClaVWtuI.js`. No
backend/API change, proposal decision/execution, business write or
Administrator password change occurred.

Review notes carried forward: bare `ruff`/`coverage` runs outside
`scripts/local-checks.sh` can create cache files in the checkout, so the script
is the gate; FE-02 refuses every delete while busy/streaming, including a
non-active thread (conservative, silent no-op, documented); the default
OpenSpec fallback is version-pinned but has no tarball integrity hash and is
manual-only.

## 2026-12-07 — P2-5 write-decision UI (owner-narrowed: UI + local tests)

Implemented the Desk proposal inbox and its owner-bound list API on
`p2-5-write-decision-ui` (based on `main` `84ee77a`), in the isolated worktree
`/home/nexmate/NexMate-p2-5`. No live stack, production write, migration, RAG
change or legacy `ERPNEXT_WRITE_ENABLED` switch was touched; proposal-first
human approval is unchanged.

**Backend.** `list_write_proposals()` is a new POST-only Frappe method in
`frappe_app/erpnext_ai_copilot/api.py`. It accepts exactly `{cmd}`, derives the
actor/site from the session, calls `proposals.list_proposals(actor=user,
site=site)`, keeps only records owned by that actor/site, maps each through the
existing bounded `write_proposal_projection`, filters to `pending`/`approved`
(documenting that every other state is terminal for the inbox), sorts newest
first (expiry is creation plus the policy TTL) and caps at 50. It returns
exactly `{"proposals": [...]}` and never creates, decides or executes. An
unreadable row is skipped with a log, and a store failure is refused with
"Proposals are unavailable right now." `get_write_proposal`,
`decide_write_proposal` and `execute_write_proposal` are unchanged.

**Frontend.** `src/services/proposals.ts` is the Desk-only transport: all four
calls use `frappeCall` (POST, CSRF, same-origin), every response is validated
against the exact projection/decision/execution shapes, and request bodies are
exactly `{proposal_id}` or `{proposal_id, decision, reason}` — approve sends no
reason; edit/reject require a 1–500 character reason. The new
`ProposalInbox.vue` (opened from `#cp-proposals-btn`, hidden on the preview
page) lists status/action/target/reason/expiry/can flags, restores the full
projection, renders the unchanged read-only `WriteProposalCard` for the
payload/diff, and keeps Approve, Request changes, Reject and Execute outside
it. Execute is offered only for `status="approved"` with `can_execute=true`
and needs a second explicit confirmation; expired/non-decidable proposals show
no controls; a stale/foreign/missing proposal collapses to "Proposal not
found." with its detail cleared and the list re-read. State lives in
`chatStore.ts`; every decision or execution re-reads the proposal and list
from the server (no optimistic terminal state) and shows success, result and
audit correlation. `humanizeError` now turns Frappe's `_server_messages`
(when present) into bounded plain text, still rendered with interpolation
only. `DEVELOPMENT.md` no longer claims the Desk UI lacks decision controls.

**Evidence (offline only).** `/home/nexmate/NexMate/.venv/bin/python -m
unittest tests.test_write_api` → 26 OK (10 new list tests, plus the existing
suite updated for the new whitelist count in `tests/test_frappe_gateway.py`);
full `python -m unittest discover -s tests` → 1077 OK, 1 skipped. From
`frappe_app`: `corepack yarn test` → 196/196 in 17 files, `corepack yarn
typecheck` clean, `corepack yarn build` → 47 modules, JS 162.20 kB / CSS
30.44 kB. Strict OpenSpec validation passes 5 changes / 18 specs. `git diff
--check` and the secret scan are recorded in the commit report. `node_modules`
was symlinked from the canonical checkout for the frontend runs and is not
committed; generated `public/dist` stays ignored.

**Limitations.** Per the owner's narrowed scope, the live suite in CI,
multi-process/restart tests, migration/rollback and every RAG change are
skipped. No real Frappe decision/execution was performed, and the branch was
not pushed until the reviews below passed. The live-Frappe gate (task 9.4 and
the live write lifecycle) remains open.

**Review follow-ups (same branch).** Both independent reviews of the first
commit returned PASS with non-blocking findings, now fixed. The inbox list
skips any record that is not a normalized business-write proposal
(`operation == "business_write"` and `proposal_schema_version == 1`), so legacy
M5 rows never appear even when their status/actor/site match. `list_proposals`
takes bounded `statuses`/`limit` arguments, applies them in the Frappe query
(`status in`, `order_by "expiry desc"`, `limit_page_length`) and the fallback
slice, and no longer swallows a Frappe query failure: it logs
`proposal_list_query_failed` and re-raises so the API's bounded "Proposals are
unavailable right now." message is reachable instead of an empty inbox. The
inbox's compensating list re-read now reports its own failure text rather than
the original read error, and the row status label trusts the server's
`can_decide` over a skewed client clock. Refreshed offline evidence after the
fixes: focused `tests.test_write_api` 28 OK, full Python 1082 OK (1 skipped),
Vitest 198/198 in 17 files, `vue-tsc` clean, Vite build 47 modules (JS 162.20
kB / CSS 30.44 kB), strict OpenSpec 5/0 changes and 18/0 specs,
`git diff --check` clean. The branch was then reviewed, merged and deployed as
recorded below.

**Live deployment (2026-12-07).** `main` is `b951794`; the systemd watcher
reported `deploy ok b9517943de422b382c1d7fb26fd49203cf88fa43` and
`http://localhost:8099` returned HTTP 200. Desk loads
`copilot.bundle.ClaVWtuI.js` / `copilot.bundle.DegyEauP.css`; the served
bundle contains `cp-proposals-btn`, `list_write_proposals`, "No pending or
approved proposals" and "Proposal not found", and the CSS contains the
`cp-proposals*` classes. With the existing Administrator session, the
`list_write_proposals` POST returned 200 `{"proposals": []}`; a session GET
returned 403 (POST-only) and a guest POST returned 403. No proposal was
decided or executed and no business document was touched. The live suite,
multi-process restart, migration/rollback and real decision/execution remain
unverified.

**Next.** Owner review of the live proposal inbox. Live decision/execution,
multi-process/restart, migration/rollback and the live suite remain deferred;
no further P2-5 scope is claimed.

## 2026-12-05 — Vue-only UI and GitHub-driven live deploys

Merged the owner-directed header restyle onto `main`: expand releases the inline width so `.cp-expanded` applies (and a width drag releases expansion); pin is an accent-filled chip with a slashed glyph and accurate `aria-pressed`/label; the gear is a standard settings icon; theme and settings are direct header buttons with the `⋯` menu removed; New chat moved to the composer. Removed the legacy vanilla IIFE and its 138-check harness so only the Vue UI ships — `public/legacy/` is deleted, `preview.html` loads the Vue bundle, the packaging tests pin the absence, and the deploy script purges stale bare and `legacy/` copies from the shared assets volume. Added `scripts/live/auto-deploy.sh` and parameterized the compose app mount with `NEXMATE_APP_DIR`: a systemd watcher in the NexMate WSL distro polls `origin/main` every 60 seconds, fast-forwards the watcher-owned `/home/nexmate/nexmate-deploy` checkout, and runs `scripts/deploy-live.sh`, so 8099 follows GitHub without manual deploys. Offline evidence: Vitest 186/186, `vue-tsc` clean, Vite build 44 modules, 1066 Python OK (1 skipped), strict OpenSpec 23/23, `git diff --check` and `bash -n` clean. The deploy script's HTTP 200 gate is the live acceptance check. Live verification (2026-12-05): Desk loads `copilot.bundle.CsNM1b8Q.js` / `vL-CbO1a.css`; the retired `legacy/` and bare bundle paths return 404; the served bundle contains the consent UI; `allow_user_model_configs` is enabled on the disposable site; `Administrator` login works; the `nexmate-live-deploy` service is active and enabled.

## 2026-12-05 — Permanent local live environment at 127.0.0.1:8099

Built the owner-facing disposable live site (`nexmate-live.localhost`, Frappe 16.31.0 / ERPNext 16.33.0, MariaDB 11.8, Redis 6.2-alpine) in the private Docker Engine inside the NexMate WSL distro, and committed its definition and deploy procedure.

**Stack:** `scripts/live/compose.yaml` uses stable `nexmate_live` volumes and `restart: unless-stopped` for backend/frontend/websocket/db/redis. The only published port is `127.0.0.1:8099:8080` (loopback; WSL is in mirrored networking mode, so the Windows browser reaches `http://localhost:8099` without LAN exposure). The one-shot `create-site` installs `erpnext_ai_copilot`, creates the site, migrates, clears cache and writes a marker so later starts skip setup. It sources the untracked mode-600 `/home/nexmate/nexmate-live/.env` from a compose secret instead of carrying passwords in its command line or environment. Backend and websocket run with the app bind mount and `PYTHONPATH` because the image cannot install the app into its own venv.

**Deploy:** `scripts/deploy-live.sh` brings the stack up, builds the Vue bundle on the host, replaces `public/dist` and `public/preview` in the shared assets volume (removing stale hashed bundles), rewrites only the two `copilot.bundle.*` keys in `assets.json`, migrates, clears cache, restarts frontend/backend/websocket, and fails unless `/` and both bundle URLs return HTTP 200. Two consecutive runs exited 0 with HTTP 200 for the page and both bundles; the second run skipped site provisioning via the marker.

**Defects found and fixed during provisioning:** backend workers failed with `ModuleNotFoundError` because create-site's editable install does not reach the backend image (added `PYTHONPATH`); `bench build` is unavailable in the image (no Node) and bare `copilot.bundle.*` names had no `assets.json` entry (host build/copy plus the two-key merge); the first nginx start served 502 until restarted; the initial admin password did not match `.env` (reset with `bench set-admin-password`); the first compose file published `8099:8080` on every interface (now loopback-only). The independent security review returned PASS after fixes, with no high/critical issues: it verified loopback-only binding, no Windows mounts, no privileged/host networking, untracked mode-600 secrets and pinned version tags. The independent code review also returned PASS; its documentation and stale-copy findings were fixed, and deploys no longer migrate twice.

**Evidence:** 1063 Python tests OK (1 skipped), including 9 new static contracts for the live artifacts; `bash -n scripts/deploy-live.sh`; `docker compose config`; live HTTP 200 on `/` and both hashed bundles; `ss` shows only `127.0.0.1:8099`. Frontend and OpenSpec are unchanged. **Not verified:** generated answers (the stack does not start the FastAPI inference service and no provider is enabled), realtime delivery, and restore/rollback of a pre-existing site. No production or external data was touched; production writes remain disabled.

**Next:** P2-1 held-out evaluation, which still needs a real held-out corpus and index.

## 2026-12-04 — Per-class cloud consent, legacy code-edit retirement and P1 batch

Implemented and merged the first owner-approved roadmap batch.

**P0-2/P0-3 (PR #10, merge `b2955bc`):** cloud BYOK connections now have a master consent switch plus four independent class switches (prompt, history, company docs/code, live ERP), all default off. The key is not consent; saving with the master off is valid but chat refuses until the needed class is enabled. Local providers require no consent; the server-default cloud provider has no implicit grant. The gateway sends only selected classes; inference enforces at the single egress boundary, provider-scoped and next-call revocable; the active BYOK key is secret-scanned. UI adds the consent section, connection badge and compact chat label. Existing connections migrate all-off. Docs/ADR/OpenSpec updated.

**P0-1 (PR #11, merge `dcfb345`):** removed the Desk-facing M5 code-edit methods and executor/root/Git helpers, including `force_uncertain`. The standalone preview uses `tools/edit.py` directly (root scope, clean tree, tracked-not-ignored, explicit confirmation, one-file commit). Negative tests cover absent methods, GET rejection, path escape and no test hook. Spec deltas reconciled the retired surface.

**P1 batch (PR #12, merge `a82dd93`):** confidence reads the active BM25 generation; default telemetry removes `refined_question`/`intent_topic` and audit redaction covers provider key env names; Desk turns receive installed Frappe/ERPNext versions from the control plane with a live-only preamble and no shared lookup; role-derived developers get read-only code search/explain on Desk while employees are denied and no edit/commit path exists; code excerpts require `company_content` consent; credential/auth-store paths are refused by file reads; OpenSpec 9.4 and code-route records reconciled.

**Evidence:** final local main (`a82dd93`) Python **1054 OK / 1 skipped**; frontend **184/184**; `vue-tsc` clean; Vite build clean; legacy harness **134/0**; OpenSpec **5/0 changes, 18/0 specs** strict. Independent code and security reviews PASS after fixes (history-bearing classifier consent, spec drift, shared version lookup, fail-closed legacy recheck). GitHub Actions remains account-billing-blocked, so PR checks fail with zero steps; merges used local suites plus independent review. No live Frappe/Docker environment was available for the DocType migration or real Desk consent UI; that remains a gated verification step. No production write or organizational cloud grant.

**Next:** P2 batch in dependency order; P2-1 held-out evaluation requires a real held-out set before any quality claim.

## 2026-12-04 — Read-only engineering takeover audit

Created the `NEXMATE_EXPERTISE/` knowledge base (23 notes + index) from a read-only source audit at `a2c7a0e`. No product code, runtime configuration, dependency, data, Docker resource or external account was changed. Required deliverables: `RESEARCH/TAKEOVER_AUDIT.md` and `ARCHITECTURE/ENGINEERING_ROADMAP.md`.

**Verified by inspection:** Desk → Frappe → private-inference path, frozen gateway envelope, Frappe-native business reads, capability/policy-gated metadata, normalized proposal policy/executor/audit, Vue single `v-html` sink and fail-closed proposal projection, active OpenSpec state, CI definition, 883 static Python tests and 161 direct frontend `it(` call sites (177 including expanded cases).

**Headline findings (detail in the audit):** (1) the legacy M5 code-edit API is session-reachable without a developer-role gate, is GET-able and defaults to the NexMate app repository — P0 (Administrator-only, owner-bound execution; no normal-user escalation demonstrated; GET/CSRF hardening); (2) `GENERATION_PROVIDER` automatically grants all data classes, contradicting `SECURITY.md` — P0; (3) confidence reads the legacy BM25 generation, not the active one — P1; (4) Desk suppresses version lookup and denies the code route, so two product invariants are unmet — P1; (5) no held-out evaluation set and self-judged RAGAS with 8/15 valid rows; (6) CI has never run because of a GitHub account billing lock.

**Runtime evidence (2026-12-04):** with the local `.venv` (Python 3.12.3), `python -m unittest discover -s tests` → **992 tests, OK, 4 skipped** (3 offline embedding-dependent ACL tests; 1 dirty-tree legacy test), 27.362s, exit 0. Frontend: Vitest **178/178** in 16 files, `vue-tsc` clean, Vite build 44 modules (JS 145.53 kB/CSS 26.58 kB), legacy harness **134/0**. OpenSpec strict: 2/0 changes, 18/0 specs. The 883 static count is a lower bound; 992 is the dynamic count (per-class/inherited cases), so the earlier discrepancy is resolved.

**Could not verify:** no Chroma index, no live Frappe Bench/MariaDB, no model/provider, no Docker build, no CI run (GitHub billing lock). No live read/write, realtime, NLU or RAGAS run was performed. All 144 Python/JSON files parse under `ast`/`json`.
Independent security and fact-check reviews returned PASS with corrections (adopted): the code-edit path is Administrator-only and owner-bound (not normal-user RCE); the default code root is the NexMate app repository, not the Bench `apps/`; frontend direct call sites are 161, not 150. Runtime: 992 Python OK / 4 skipped, 178/178 frontend, 134/0 legacy, 2/0 + 18/0 OpenSpec.

**Next:** owner approval of roadmap P0-1 (retire or gate the legacy M5 code-edit API) before implementation.

**Last updated:** 2026-12-04 — read-only takeover audit and knowledge base; no product/runtime change.

## 2026-11-29 — Open-source readiness cleanup (repository-only)

Prepared the repository for public collaboration: README homepage, architecture
diagrams and live screenshots, CI, contribution/conduct/security/issue/PR
templates, Dependabot, a `frappe_app` README, and reconciled
ARCHITECTURE/SECURITY/DEVELOPMENT/ROADMAP/EVALUATION/CHANGELOG statements. Two
accidental tracked `ragas` wheels were removed and `.gitignore` now covers env
variants, wheels, local tooling and root screenshots. Two independent
read-only reviews drove corrections before commit: portable external-directory
denial restored in `opencode.json`, the working-tree personal email redacted,
the frontend build path corrected to the app root, verified manual Bench
installation separated from the unbuilt `apps.json` image path, current-state
architecture/roadmap/development/security/evaluation claims reconciled,
remaining stale confirmation/version/account claims corrected, and corrupted
historical evidence placeholders repaired. Evidence:
992 Python OK (1 skipped), Vitest 178/178, typecheck clean, warning-free build,
legacy harness 134/0, strict OpenSpec 2/0 changes and 18/0 specs, relative links
and YAML valid, `git diff --check` clean. No runtime, dependency, migration or
deployment change. CI has not run on GitHub until pushed. The published history
still contains the personal email and two obsolete wheel blobs; removing them
needs a separate owner-approved history rewrite.

Committed as `a6ade4a` (cleanup) and `a5cd47b` (launch-checklist file mode),
then fast-forwarded to `main` and pushed with the `chore/open-source-readiness`
branch. `main` and `origin/main` now match. The first GitHub Actions run did
not execute any job: all three jobs carry the annotation "The job was not
started because your account is locked due to a billing issue." This is an
account-billing block, not a workflow defect, and CI remains unverified until
the owner resolves it. Dependabot opened its own dependency PR after the push.

## 2026-11-29 — Live Frappe verification on disposable site 8099

Ran the durable proposal lifecycle against a dedicated disposable site (`nexmate_live_verify`, `nexmate-live.localhost`, Frappe 16.31.0 / ERPNext 16.33.0 / MariaDB 11.8, port 8099, isolated volumes/network/credentials). Two real defects were found and fixed: (1) the write field rules were a child table inside a child table, which Frappe 16 forbids, so the policy never saw them — field rules are now a direct child of `NexMate Settings` (`business_write_field_rules`) with `target_doctype`, with policy/validation/schema/tests updated; (2) `erpnext_write` called `frappe.has_permission(..., docname=...)` instead of `doc=`, so every update precheck denied; Frappe 16 also checks `get_doc` read permission only when `check_permission` is supplied — all three update paths now use `get_doc(..., check_permission="read")` and check write with `doc=`, and the fake models the opt-in, with read-denied/write-allowed regressions. Live evidence: `bench --site nexmate-live.localhost migrate` exit 0; the real-Frappe suite **11/11 PASS** (owner/site binding, role denial, read-denied/write-allowed denial, permlevel denial, audit-failure rollback, post-write rollback, idempotent replay, two-thread concurrency with one Customer and one execution_attempt, target-lock serialization, uncertain reconciliation, audit append-only); HTTP boundary **22/22** (CSRF refusal, GET refusal, foreign-user denial, approve/replay/reject); real Desk browser on the built bundle rendered pending and approved cards with zero controls, hostile `<img>` escaped with no execution, and the answer visible. The disposable site's default home page was `setup-wizard`, which looped `/desk`; set to `desk` (environment fix). The inference side was a deterministic stub (Ollama unreachable, LiteLLM 401), so this proves the Frappe gateway/control plane/policy/executor/proposal/card, not NLU quality. Not verified: realtime delivery on 8099 (socket.io origin/auth error; buffered fallback used) and the fresh-site `/undefined` image request (Frappe Desk cosmetic). No production/staging site was touched; the existing 8081 test Bench was not migrated. Offline after the fixes: 992 Python OK (1 skipped), 455 focused OK, Vitest 178/178, typecheck clean, warning-free build, harness 134/0, strict OpenSpec 2/0 changes and 18/0 specs, `git diff --check` clean.

## 2026-11-29 — Phase 1B-UI read-only proposal card, build and OpenSpec close-out

Implemented the durable proposal **visibility** UI on top of Gate A/B: `WriteProposalCard.vue` renders exactly the `ask()` `write_proposal` projection (status, action, target, reason, expiry, fields, update diff, validation warnings, decision, id) with no decision/execution controls; `writeProposal.ts` guards the shape and derives expiry; `chatStore.ts` attaches the card only for a well-formed server projection. Code-edit cards are untouched. Frontend: Vitest **178/178** across 16 files, `vue-tsc` clean, production build warning-free with Yarn 1.22.22/Vite 8.4.0 (`copilot.bundle.B1i12-wg.js` 145.53 kB + CSS 26.52 kB, preview copies identical, hook assertion passed, retired strings absent; output gitignored). Real-Frappe lifecycle suite prepared at `frappe_app/erpnext_ai_copilot/tests/test_live_write_lifecycle.py` (owner/site binding, real permissions, audit-failure rollback, post-write rollback, idempotent replay, concurrency, target lock, uncertain reconciliation, audit append-only); **skipped and not run** because migration/restart are not authorized and no disposable migrated site is pre-configured. OpenSpec: `fix-metadata-projection-null-contract` archived (189 focused tests: `test_doctype_schema_policy`, `test_gateway_metadata_dispatch`, `test_u5_read_boundary`, `test_erpnext_read_adapter`), `migrate-desk-ui-to-vue` 0.13 annotated as superseded, and `desk-business-write-proposals` 8.x, 9.1–9.3, 9.7, 10.1–10.3 closed with evidence; 9.4–9.6 remain blocked. Backend suite re-run green; no backend behavior change in this milestone. M7 remains closed; production writes DENIED/PENDING; no migration, deployment, staging access or live write.

## 2026-11-29 — desk-business-write-proposals Phase 1B Gate A + Gate B (committed)

Gate A (`b4519df`, parent `57c19a6`) added the server-derived `write_scope`, the bounded non-executing `write_intent`, the `ask()` proposal bridge and the truthful capability entry, after seven independent judge rounds (PASS WITH NON-BLOCKING FINDINGS). Gate B retired the legacy paths it superseded: deleted the inference `/tools/erpnext_write/propose|apply` routes and their models/helpers, deleted `tools/erpnext_write.py` (RAM `_PROPOSALS`, `propose_write`, `execute_approved_write`, `apply_write`, `_send`, legacy credential/audit/payload code), removed the five dead legacy write settings from `config.py`, and added `RETIRED_LEGACY_WRITE_ROUTES` beside the read-route retirement tuple. Removed the Vue `/newdoc`/`/editdoc` commands, `WriteCard.vue` and the write message kind, and the same commands/card from the legacy preview bundle and harness (Option B: six assertions retired, two replacement negatives added). Reconciled `proposal.md` (owner-approved UI exception), `SECURITY.md`, `ARCHITECTURE.md` and `README.md` so no document claims the removed `ERPNEXT_WRITE_ENABLED` safeguard or RAM executor. Evidence: 318 focused tests OK, 989 full OK (1 skipped; 14 tests deleted with their subject, 5 replacements), legacy harness 134 PASS/0 FAIL, `node --check` clean, strict OpenSpec 3/0 changes and 18/0 specs, `git diff --check` and secret scan clean. **Not verified:** live Frappe permissions/transactions/rollback, audit durability, concurrent locking, migration, and the rendered Vue build (Vitest skipped — `frappe_app/node_modules` absent; no install authorized). Production writes remain DENIED/PENDING; M7 closed; no M8.

## 2026-11-29 — desk-business-write-proposals Phase 1A implementation (offline)

Phase 1A is implemented in `/home/passenger/nexmate-write-capability`; nothing committed, pushed, installed, migrated or deployed. Added `write_policy.py`, `erpnext_write.py`, the DocType/field-rule and target-lock DocTypes, the normalized proposal lifecycle/snapshot/idempotency/locks/uncertainty/repair, the POST-only session API (`get_write_proposal`, `decide_write_proposal`, `execute_write_proposal`, `repair_audit_pending`), and fail-closed/archive-only audit changes. The unconditional protected-field policy rejects system/workflow/naming/accounting/stock/GL fields before the field allowlist. The session-reachable legacy Frappe M5 write path is now closed as a Phase 1A security prerequisite: `create_tool_proposal` refuses `business_write`, approve/reject refuse retired business-write proposals, `execute_tool_proposal`’s business branch is deleted, and `execute_proposal` refuses the retired operation. The first judge round then FAILED with 13 blocking findings (patch column, Datetime hashing, swallowed row locks, unconditional stale-lock delete, missing approved transitions, state-changing GET, audit fallback and transaction boundary, missing audit recheck metadata, whitespace/malformed policy, idempotency ordering, post-mutation uncertainty classification, approval evidence). All 13 were fixed and covered by regressions. A second judge round kept five open (audit Datetime query, `count_entries` durable gate, malformed write bounds widening policy, target-lock release race, post-mutation hook/permission/submitted classification); all five are now fixed with regressions. A third round kept two open: unreadable write-bound fields widening to defaults, and a known non-draft postcondition returning ordinary `uncertain`; both now fail closed (`_strict_field_value`, `rollback_required` → API throw/rollback). A fourth round found submit-then-raise still classified `uncertain`; the post-mutation path now checks the in-memory/read-back `docstatus` first and returns `rollback_required` for a known non-draft state, keeping genuine unknown outcomes `uncertain`. Evidence: 955 Python tests OK / 1 skipped, focused write/durable run 180 OK, strict OpenSpec valid (2/0 changes, 18/0 specs), `git diff --check` and whitespace clean. **Not done:** live Bench/migrate, Phase 1B (`write_scope`, intent, inference route removal, preview cards), manual create reconciliation, archive job. Owner ADR is appended to `DECISIONS.md`; M7 remains closed.

**Last updated:** 2026-11-29 — `desk-business-write-proposals` Phase 1B includes **Gate A, Gate B, the read-only durable proposal card and live Frappe verification on a disposable site**, verified (Python 992 OK / 1 skipped, 455 focused OK / 1 skipped, Vitest 178/178, legacy harness 134/0, warning-free production build, strict OpenSpec) and prepared for final commit/merge/push. Live Frappe verification passed on the disposable site 8099 (11/11 lifecycle, 22/22 HTTP, real Desk cards); the existing 8081 site was not migrated. Realtime and NLU remain unverified. Production writes remain DENIED/PENDING; M7 closed; no M8. Gate A is `b4519df` (parent `57c19a6`); Gate B is the follow-up commit on the same branch. Gate B removes the legacy inference business-write routes and RAM executor, the `/newdoc`/`/editdoc` UI affordances and their harness assertions, and reconciles the security/architecture/README claims. Offline evidence: 318 focused OK, 989 full OK (1 skipped), legacy harness 134/0, strict OpenSpec 3/0 changes and 18/0 specs. **Superseded by the live entry above:** live permissions, permlevel, rollback, concurrency, locks, audit durability, migration on the disposable site, and the real Desk/browser render are now verified there. **Still unverified:** realtime delivery on 8099 (socket.io), NLU/generation (deterministic stub), and migration/rollback of any pre-existing site. Production writes remain DENIED/PENDING; M7 remains closed; no M8.

## 2026-11-29 — Phase 5 service-credential rotation and log scrub

Rotated the test site `nexmate_service_key`, restarted backend and the host inference process from the rotated credential, scrubbed the shared `bench.log`, and re-scanned backend/frontend logs. Evidence: backend/frontend scans have 0 `nexmate_service_key`/`x-nexmate-key` hits and 0 64-hex hits after scrub; the inference process env matches the rotated site credential.

## 2026-11-29 — Phase 5 overflow-menu correction

Corrected the overflow-menu hit-target defect found by the Phase 5 judge: `#cp-root #cp-header .cp-moreitem` now overrides the compact header-button rule so theme/settings rows are full-width clickable. Rebuilt and deployed with `bench build --app erpnext_ai_copilot --hard-link`; the site cache was cleared. Evidence: `copilot.bundle.DbGZZ_yh.css` HTTP 200, current `assets.json` SHA-256 `c833e4ec…f57bd` at inode `830:2667239`.

## 2026-11-29 — Phase 2/3 second judge findings corrected

Corrected the retained legacy-harness command/header to the `.cjs` path and updated `DEVELOPMENT.md`; replaced the synthetic Markdown benchmark with a store-path spy fixture measuring 120 deltas → 0 `renderMarkdown` calls and final response → 1. Evidence: 167 Vitest tests, build 43 modules / one IIFE, legacy harness 138/0, strict OpenSpec valid, whitespace clean.

## 2026-11-29 — frontend workspace type and legacy harness fix

`frappe_app/package.json` is now an ES module workspace to avoid Vite config-loader warnings; the retained legacy harness was renamed to `erpnext_ai_copilot/public/legacy/copilot.legacy.test.cjs` so it remains CommonJS-compatible. Evidence: legacy harness 138/0, 15 Vitest files / 167 tests passed, strict OpenSpec valid, whitespace clean.

## 2026-11-29 — Phase 2/3 judge correction pass

Five frontend judge findings were corrected: active deltas render as
display-only text until `replace`/final Markdown (with a 100 ms flush
fallback); drawer-close focus waits for `nextTick` and launcher visibility;
`onErrorCaptured` and `app.config.errorHandler` share one bounded Retry/Reset
error UI; literal NUL/sentinel text is neutralized without throwing; and stale
`ARCHITECTURE.md`/`README.md` anchors now resolve to current Vue files or the
retained legacy bundle. Verification: **15 Vitest files / 167 tests passed**,
`vue-tsc` exit 0, Vite build 43 modules / one IIFE, legacy harness **138/0**,
strict OpenSpec valid, whitespace clean. No live Desk/browser check, commit,
push, archive, Python rerun or production-readiness claim.

## 2026-11-29 — Phase 5 judge PASS (partial under task 5.10)

The Phase 5 judge accepted the live packet as an explicitly partial gate:
no blocking findings, no commit/push/archive, no production-write or release
claim. It reproduced 167 Vitest tests, `vue-tsc` clean, `FCFE4q5r.js` /
`DbGZZ_yh.css` byte-identical in the shared volume and host build, 45 manifest
keys, same inode both containers, 138/0 legacy parity, 789 Python OK, strict
OpenSpec and clean diffs; it also reproduced the `Invalid origin` realtime
blocker and confirmed the second-user prerequisite is real.

Documentation advisories from that verdict are applied: the deployment command
and its distinction from the product `bench build --hard-link` path are
recorded; the Frappe per-worker `ClientCache` TTL and the
`xKUMcz3q`→`FCFE4q5r` convergence are documented; and the correction-pass
section is labelled pre-Phase-5 history with the stale “Phase 5 remains
gated” line removed.

**Status: awaiting owner direction for closure / commit / archive.** Task 2.15
(legacy removal) remains deliberately open. Tasks 5.7 (realtime deltas/
reconcile/replace/retry) and 5.8 (second-user negative) remain blocked with
exact prerequisites.

## 2026-11-29 — Phase 5 live verification (partial: realtime/second-user blocked)

Phase 5 ran against the test Bench (`frappe_docker_copilot_test`, site
`frontend`, Frappe 16.31.0 / ERPNext 16.33.0) in real Chrome. The final
artifact is `FCFE4q5r.js` / `DbGZZ_yh.css`, byte-identical in the shared assets
volume and at the host build, 45 manifest keys, backend/frontend
`assets.json` inode `2096:2667239` and SHA-256 `c833e4ec…f57bd`. Verified live: launcher on `/desk` and
`/desk/assets`; panel geometry/resize (446×615, right/bottom 12, z 1040);
pin/outside-click; `Alt+/`; capability pill; BYOK key field empty and
write-only; 31 grouped models; theme scoping; owner history restore/delete
confirm/new-chat preservation; stop control with stable accessible name; and
buffered answers with zero direct `:8000` traffic and no key in DOM/logs.

**Blocked:** socket.io rejects `http://localhost:8081` with `Invalid origin`,
so realtime deltas/reconcile/replace/retry are not live-verified (buffered
fallback is). Second-user negative is blocked — no owner-approved probe user
was created. Both have exact prerequisites in `tasks.md` 5.7/5.8.

Ownership note: a concurrent agent changed `App.vue`/`main.ts`/Markdown after
the Phase 4 gate. Phase 5 froze edits, revalidated the combined tree (**167
Vitest tests, 15 files**, `vue-tsc` exit 0), and deployed that exact build; the
Phase 4 “161 tests” count is historical. No commit, push, archive, migration
or production-write claim.

## 2026-11-29 — Phase 3 judge PASS; Phase 4 complete (historical; superseded by the Phase 5 entry above)

Phase 3 passed its independent re-review after the `effectScope` and
`shallowRef` adoption-record fixes: the scope now registers the realtime
disposer with `onScopeDispose`, `shallowRef` is documented as evaluated and
rejected, 138/138 parity remains, and 154 tests passed at that gate.

Phase 4 closed the last two automated-coverage gaps. `iife-load.spec.ts` runs
a real Vite lib build to a temp directory, asserts one classic IIFE JS + one
CSS, compiles and executes it in jsdom, and proves the duplicate-script guard.
`assets-plugin.spec.ts` covers manifest merge/preserve, legacy-path rejection,
atomic `assets.json`, targeted cache flush, `clear-cache` fallback and the
skip flag. The helpers moved to `build/frappe-assets.ts` so build and tests
share one implementation; production output is unchanged
(`yHisTPcL.js` 139.53 kB, `3BM6CHOk.css` 25.03 kB). Evidence: **15 files /
161 Vitest tests**, `vue-tsc` exit 0, legacy 138/0, 789 Python OK / 1 skipped,
strict OpenSpec (1 change, 2 changes, 18 specs), `git diff --check` clean.
Task 4.6 is checked; task 2.15 (legacy removal) remains deliberately open.
No live Desk/browser, commit, push, archive, migration or container action.

## 2026-11-29 — Phase 2 judge PASS; Phase 3 complete (historical; superseded by the Phase 4 entry above)

Phase 2 passed the independent judge: 138/138 parity rows ported, 13 Vitest
files / **151 tests** passing, `vue-tsc --noEmit` clean, single-IIFE Vite build
reproduced byte-for-byte in an isolated copy, legacy harness 138/0, **789
Python tests OK (1 skipped)**, strict OpenSpec valid, `git diff --check` clean,
and no prohibited dependency or scope. The judge’s advisories were
documentation drift, not behavior gaps.

Phase 3 (Vue-native quality) is implemented and offline-verified:
`useId` names the composer hint + `aria-describedby`; capability/more menus use
an enter-only, reduced-motion-aware `Transition`; `effectScope` now registers
the realtime disposer with `onScopeDispose`; `useTemplateRef`, `Teleport`,
`v-memo`, `onErrorCaptured` and `strict: true` were already present.
`shallowRef` was evaluated and deliberately rejected — the stream buffer is a
plain string and `v-memo` protects completed messages, with no equivalence
claim. The long-answer fixture measured **120 → 1 `renderMarkdown` calls**
(10,720-char source / 21,040-char rendered HTML; jsdom 14.54 ms vs 0.20 ms,
indicative). Evidence: **13 files / 154 Vitest tests**, `vue-tsc` exit 0,
build `yHisTPcL.js` (139.53 kB) + `3BM6CHOk.css` (25.03 kB), Python 789 OK / 1
skipped, strict OpenSpec (1 change, 2 changes, 18 specs), `git diff --check`
clean. No live Desk/browser verification; no commit, push, archive, migration
or container action. Task 2.15 and 4.6 remain open.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 2 implementation (historical intermediate; superseded by the Phase 2 PASS entry above)

The Desk UI now has a Vue 3.5 + TypeScript source under
`frappe_app/frontend/` and a Vite single-IIFE build that replaces the
legacy Vanilla IIFE while retaining `?legacy=1` as a preview-only rollback
flag. The authoritative CSS moved to `frontend/src/styles/copilot.css`; the
legacy bundle and its VM harness moved under `public/legacy/`. The Frappe
asset plugin emits hashed JS/CSS, stable preview copies, merges/preserves
`assets.json`, avoids symlink self-copy, copies in real-directory mode, and
best-effort clears the `assets_json` cache. Escape-first Markdown, chat,
drawer, history, streaming/reconcile/stop/retry, capability/BYOK settings,
diff cards and write previews are ported; write previews are text
interpolation with a hostile payload test.

Evidence: `corepack yarn typecheck` PASS; `corepack yarn test` 9/9 PASS;
`corepack yarn build` PASS; legacy harness 138/0; jsdom smoke checks for
preview/Desk, streaming, stop, stale-response isolation, history, settings
and inert write previews. No Docker/Compose, backend/API logic or live Bench
verification was performed. Python tests were not run because `fastapi`,
`pytest` and `frappe` are absent from this host; updated test files passed
`py_compile` and static gateway assertions. No commit or push was made.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 1 judge PASS

Independent judge session `ses_ddb4b1a43ffesOZrMvYuWd8CKk` returned **PASS** for Phase 1 packaging. Verified: runtime `assets.json` inode `2096:1151936` in backend/frontend; final authenticated Desk artifact at `/tmp/opencode/nexmate-phase1-desk-final.html` (SHA-256 `45c80c36e488e3dca70903ff28e93b05acb2d41ca96d6a9bb1c5b4b57023a953`) referencing `SJH7SAD2.js`/`2WAY3LEM.css`/RTL `HIV2AMGB.css`; final assets 200, superseded `6DNZQMFI.css` 404; frontend has no app-source mount; moved JS/renamed CSS byte-identical to `56566c4`; Node harness 138/0; Python 789 OK/1 skipped; strict OpenSpec 2/0 and 18/0; whitespace clean. Owner standing instruction: continue to Phase 2 on PASS without another approval prompt. Phase 2 is authorized; Phase 1 PASS is packaging-only, not Vue migration or production readiness.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 1 packaging clean

Phase 1 packaging is implemented and live-verified on the test Bench without UI behavior changes. `frappe_app/public/` moved to the standard `frappe_app/erpnext_ai_copilot/public/` package layout, `copilot.css` became `copilot.bundle.css`, hooks use bare manifest-resolved names, the FastAPI `/ui` mount points at the package public tree, and tests/docs now assert that layout. A one-off `frappe/erpnext:v16.33.0` builder using `--volumes-from` backend and `bench build --app erpnext_ai_copilot --hard-link` completed exit 0 and produced hashed JS/CSS. Backend and frontend now resolve the same shared `assets.json` runtime inode `2096:1151936`/content, with Frappe/ERPNext keys preserved and NexMate keys pointing to the build hashes. Fresh authenticated `/desk` returns 200 with the final `2WAY3LEM` CSS and `SJH7SAD2` JS; final assets return 200. `/ui/preview.html` was verified only in a temporary development-exempt FastAPI on localhost:8010 (HTML/CSS/JS 200); that is **not** an authenticated preview run, and the normal service-auth `/ui` path remains protected. The pre-topology backend/frontend asset trees were backed up at `/tmp/opencode/nexmate-phase1-assets-backup-20261129T031837`. Offline evidence after Phase 1 code changes: 789 Python OK / 1 skipped, 138 Node checks / 0 FAIL, strict OpenSpec valid, changes 2/0, specs 18/0, whitespace clean. This is not Vue migration evidence and not a production-readiness claim.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 1 judge PASS

A second independent DeepSeek V4.1 Flash (OpenCode Go) re-review after the first judge's evidence corrections returned **PASS** for Phase 1. It verified the standard package layout, bare manifest hooks, live Desk/asset hashes, shared manifest preservation, frontend mount absence, Node harness 138/0, strict OpenSpec, whitespace, and focused packaging/gateway tests. It did not verify Phase 2 authorization/dependency decisions; those remain separate gates requiring provenance and an ADR before Phase 2.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 1 judge findings corrected

The independent Phase 1 judge returned **FAIL** on two evidence-integrity issues and two provenance/documenting issues. The lead removed the stale trailing blank line from `progress/JOURNAL.md`, consolidated the duplicate Phase 1 evidence section into one final accepted build record, marked the separate workflow commit task complete at `d5f199b`, and updated the shared-assets ADR to record that Phase 1 implementation happened. Final whitespace evidence now reflects `git diff --check` and untracked-file whitespace clean. The packaging state itself was already correct: shared assets, hashed build output, shared manifest, Desk/assets/preview HTTP evidence.

## 2026-11-29 — migrate-desk-ui-to-vue Phase 0 judge PASS and Phase 1 start

The independent DeepSeek V4.1 Flash (OpenCode Go) judge returned **PASS** for the revised Phase 0 plan after correcting task 4.2's stale Node 24.12 wording. Verified: 138/138 parity exact, strict OpenSpec valid (2/0 changes, 18/0 specs), all pre-existing scenarios preserved, documentation-only scope, corrected Node 24.19 builder consistent across design/tasks, and clean whitespace. The same judge identified three non-blocking evidence/documentation findings; one canonical shared-assets/`--hard-link` ADR was added, the owner-decision record was reconciled, and the design now names the app-root `package.json` build command plus `assetFileNames`-derived CSS hash naming for the Phase 2 spike. The owner then approved starting Phase 1.

Open gates: task 0.11 (separate workflow commit) was completed at `d5f199b` and the Phase 2 decisions for Option A, the exact dependency set/Yarn 1 `yarn.lock`, and no-polish scope remain. Phase 1 packaging/build/topology work followed and is recorded above.

## 2026-11-29 — phase-gated lead/judge agent workflow

OpenCode 2.4 is configured with `lead` as the default primary agent and an independent read-only `judge` subagent. The lead executes one approved phase, records evidence, invokes the judge (`opencode-go/deepseek-v4.1-flash`), fixes any FAIL, and advances only after PASS. `/phase` runs the gated loop; `/judge` runs an independent review. Judge permissions allow broad shell/test inspection but deny edits, nested subagents, direct container mutation, commits, and pushes; broad shell access is a known residual limitation rather than a literal read-only guarantee. The Phase 0 migration plan passed independent review and Phase 1 is approved to start; the remaining migration phases remain gated.

**Last updated:** 2026-11-28 (second visual-check round, pre-commit fixes) — two owner-reported fixes applied inside Change A `drawer-ui-upgrade`, harness-updated, and redeployed to the test Bench; **still UNCOMMITTED for the owner's confirmation**. (1) Bottom-anchored vertical resizing: `#cp-panel` now anchors with `top: auto; right: 12px; bottom: 12px; height: calc(100vh - 24px)` so resizing shorter keeps the drawer pinned to the bottom-right corner instead of growing downward off-screen. (2) Capability indicator legible again: the header drops the capability control entirely (pin/history/expand/new-chat/⊯/close remain) and the composer footer now carries a visible text pill (`Developer` / `Employee` + chevron) opening the same truthful explainer upward; the pin glyph was replaced with a clean Lucide-style pin at the uniform 2px stroke weight and the stale duplicate header-capability CSS block was removed. Governance: the spec delta now MODIFIES the archived “Capability indicator is truthful” requirement (header → composer pill) restating every existing scenario name (merge-order safe), tasks §12 records the round, and design.md carries the addendum with the rejected alternative. Offline after the fixes: 789 Python OK (1 skipped), Node harness exit 0 (**138 checks** — the pre-commit count audit found the header rework had also silently dropped 17 live checks (streaming display, stop semantics, mid-stream failure + Retry, gate-off, buffered fallback, per-channel hostile-markup inertness); all restored from the committed baseline and passing; the vertical-resize checks lost during the header rework were also restored, plus `clampDrawerHeight` unit bounds with a fixed stub viewport and boot restore/clamp of a stored height), `node --check` clean, strict/changes/specs openspec all green, `git diff --check` clean. No Python files changed in this round. M7 remains closed and authoritative; no M8.

**Prior:** 2026-11-28 (owner visual-check round) — three fixes from the owner's visual review applied to Change A, redeployed, and live-verified on the test Bench; **still UNCOMMITTED for the owner's second visual check**. (1) Header overlap: capability is now an icon-only header dropdown (accessible name carries the capability), Theme/Model-settings moved into a `⋯` overflow menu, every header button a fixed 30×30 hit target with gap 6 — no overlap 360–560 (live-measured); the old compact-mode logic removed. (2) Vertical resize: top-edge and top-left-corner handles; height 420px–(viewport−24px), persisted, window-resize re-clamp. (3) Critical: the launcher now persists on **every Frappe route** as a body-level floating button (`bottom: 20px; right: 20px; z 1039`) — the navbar-placement logic is removed entirely (it vanished on sub-pages where Frappe v16 replaces the navbar with a breadcrumb bar); verified live on `/desk` and `/desk/assets` with screenshots. The unused layout symlink was removed. Offline: 789 Python OK (1 skipped), harness exit 0 (117 checks — navbar-placement cases replaced by persistent-launcher cases; BYOK regression unchanged). Deploy: docker cp + clear-cache + Redis assets-key clears; HTTP 200 verified. M7 remains closed and authoritative; no M8.

**Prior:** 2026-11-28 (live session) — `x-style-desk-chat-ui` is **committed at `b9981cd` (implementation) and `3c3ad8e` (launcher fix), not pushed**. The owner's six-point review round was applied first; then the **live Desk verification ran on the test Bench** (owner-started `frappe_docker_copilot_test`, site `frontend`, Frappe 16.31.0 / ERPNext 16.33.0 / app 0.1.0, authenticated as Administrator in a real browser). The live session found the Desk launcher falling back to a body-fixed button (the v16 navbar renders after DOMContentLoaded) — fixed by navbar-wait retries, placement inside `header.desktop-navbar` before the avatar/bell flex, and a MutationObserver re-add; also fixed live: the capability pill renders at build (no blank pill), history dates render human-readable, and the test Bench now serves the committed bundle/CSS (deployed via `docker cp` per the runbook; the demo's container-only patches were overwritten and are not committed). **Live 9.2 PASSED** with dated evidence and screenshots: launcher in-viewport/uncovered, five header actions, both themes with zero Desk leakage, Frappe dialog above the drawer (z 2000 vs 1061), owner-only history with formatted dates and keyboard focusability, transcript switching, a live **12-turn thread restoring exactly the 6-turn bounded window**, new-chat-preserves-history (7→8 threads, all prior listed), confirmed delete (decline blocks; delete-active ensures a new owned thread). **Realtime socket CONNECTED** (`frappe.realtime.socket.connected === true`) with the `nexmate_chat_delta` subscription registered. **9.3 and 9.4 remain BLOCKED/unchecked**: Ollama is unreachable at its configured `OLLAMA_BASE_URL` (http=000 from WSL and inside the container), so streamed delivery and the generation-dependent U5/metadata/employee checks cannot be verified live; the second-user negative was not performed (probe user requires owner go-ahead, none created). The close-phase gate (9.2–9.5 passed) is therefore **not met — nothing pushed or archived**; the exact remaining steps are recorded in the change's verification notes. Offline suites re-run green after the fix (761 Python OK / 1 skipped, Node harness exit 0 with 103 checks, `node --check` clean, strict validation valid, `git diff --check` clean). M7 remains closed and authoritative; no M8; no production-readiness, write or cloud-consent implication.
**Prior:** 2026-11-28 — `x-style-desk-chat-ui` **implemented offline and uncommitted** (no commit was requested; nothing pushed). The Desk chat surface is now the full-height X-style drawer: navbar/chrome entry (floating toggle kept only in the preview fixture), header actions (history, expand, new chat, NexMate-only theme toggle, close), owner-bounded conversation history via the new whitelisted `api.list_conversations` (most recent 50, snippet from the first user turn, no DocType change and no migration), conversation switching, and explicit confirmed per-conversation delete. **New chat starts a new owned conversation and never deletes** (supersedes the start-fresh-resets wording via the gateway spec delta in this change). Answers stream: inference streams the RAG answer leg through a single `completion(stream=...)` call site, `/orchestrate` emits NDJSON events only when the server-constructed `Accept: application/x-ndjson` header is present (no new route, no envelope change), and the gateway relays deltas over Frappe realtime (`nexmate_chat_delta`) to the session user's room, with the validated final response authoritative and a buffered re-request (plus reconcile event) on any stream failure. Message actions: copy + regenerate (re-issues the stored question through the normal path); stop discards the in-flight view (server may still persist). Visual identity: Midnight Signal tokens, canonical in the updated `docs/UI_VISUAL_SPEC_updated.md`, scoped under the NexMate root. Evidence (offline): **761 Python tests OK (1 skipped, 0 failures)** — baseline 698 before this change, +63 additive — and the **Node harness fully green** (Desk + preview fixtures, including history, streaming display-only rules, reconcile, stop, hostile-input inertness for snippet/delta/restored channels, static CSS-scoping assertions); `node --check` clean. No runtime verification was performed: no Bench is running and no browser exists here — the change's task 9 (drawer in real Desk, themes/stacking live, second-user realtime negatives, buffered fallback with the websocket container stopped, U5/metadata regression live) is **gated and unchecked**, as is the standing Task 16.3. Deliberately deferred (recorded, not mocked): voice, attachments, share links, voting, model switching, history pagination, reconnect robustness, server-side cancellation, R11 page context. M7 remains closed and authoritative; no M8; no production-readiness, write or cloud-consent implication.
**Prior:** 2026-09-29 — `fix-metadata-projection-null-contract` implemented, verified and **committed and pushed at `458e601`** (parent `54dc291`; `main` and `origin/main` both at `458e601`). **CLOSED.** A producer/consumer representation-contract gap: the Frappe metadata projection passed a nullable `label` through unchanged, and the strictly-validating inference consumer refused the whole payload with HTTP 422, so metadata for any DocType containing an unlabelled field failed closed at the consumer. The producer now emits a **total** projection — exactly the same five attributes `fieldname`, `fieldtype`, `label`, `reqd`, `read_only`, none ever `null`: nullable string attributes normalize to `""`, nullable boolean flags to `false`, and integer `reqd`/`read_only` normalize to `bool`, with all other already-valid values preserved unchanged and **no arbitrary blanket scalar coercion introduced**. The consumer was deliberately left strict; `service/auth.py` is byte-identical. No key was dropped, no fieldtype special-cased, and audit vocabulary, authorization, policy, ceilings and business-read behavior are unchanged; `audit.py` is byte-identical to the prior baseline. Measured before the fix on test site `frontend`: 270 of 398 metadata-eligible DocTypes produced a projection the consumer refused, 128 were clean; after the fix **398/398 pass**. Only `label` was ever observed null — the other four attributes had zero nulls across the eligible population, and the contract is stated as an invariant rather than as an observation. Evidence: 657 Python tests OK (1 skipped, 0 failures), 189 focused metadata/gateway tests OK, `openspec validate --strict` valid for the change, changes 2 passed / 0 failed, specs 14 passed / 0 failed, `git diff --check` clean, live `Customer` and `DocShare` round trips HTTP 200, employee and child-table/Single/nonexistent/wildcard denials preserved, zero `erpnext_read` calls on the metadata path, exactly one committed `doctype_schema` audit event per successful resolution. **Still open:** Task 16.3 (browser-rendered Desk hop) is **not** satisfied and remains unchecked — no browser is available in this environment and none was installed to work around that; and audit durability under Frappe request rollback is recorded as a **separate future hardening item**, explicitly not part of this fix. M7 remains closed and authoritative; no M8.
**Prior:** 2026-09-29 — `retire-chat-only-developer-capability-model` implemented and offline-verified (568 Python tests OK / 1 skipped), migrated on test Bench site `frontend` under migration approval subject to the backup gate, and live-verified for the control-plane metadata path. The fixed `chat-only` scope is replaced by a generic authenticated scope; Developer capability is derived live from Frappe roles; DocType metadata is served in-process under capability plus the administrator-controlled `NexMate Settings` policy (`all | allowlist`, fail-closed, uncached); the three legacy `/tools/erpnext/*` routes are removed. `audit.py` unchanged; `erpnext_read.py` changed only in three operational bound constants, aligned to the approved service ceilings (100 rows / 50 fields / 131072 bytes). The metadata field bound is configurable: default 300 fields, immutable ceiling 500, byte ceiling 131072; at the default every DocType observed live on the test site is served, the widest being Sales Invoice at 233 fields. M7 remains closed and authoritative; no M8.
**Prior:** 2026-09-27 — U5 `frappe-native-authorized-erpnext-reads` implemented and verified (457 Python tests OK / 1 skipped, Node harness passing), then live-verified on test Bench site `frontend` (Frappe 16.31.0 / ERPNext 16.33.0) under explicit project-owner approval: migration exit 0 with all four NexMate DocTypes persisting and no orphan deletion, the two-user authorization matrix, byte-identical anti-oracle output, and a credential-absent authorized read. ERPNext business-record reads are now authorized in the Frappe request process against `frappe.session.user`. Still not obtained: adapter-level field-level `permlevel` (L-7), and forged-`site` and oversized-list rejection, which are offline-verified only. M7 remains closed and authoritative; no M8.
**Prior:** 2026-09-26 — documentation reconciliation of post-M7 project state completed under the documentation-only OpenSpec change `reconcile-post-m7-project-state`. M7 **CLOSED** with final decisions: release NOT READY, production writes DENIED/PENDING (none authorized), cloud consent NO GRANT. No active implementation milestone and no M8. `ARCHITECTURE.md` reconciled forward to delivered M2–M6 plus the two post-M7 routing changes.
**Current phase:** Historical Phases 1–8 functionally accepted 2026-08-24 with recorded exceptions; M2–M7 closed; no new phase or production-readiness acceptance.
**Current task:** Phase 1B Gate A/B and the read-only proposal card are complete; the remaining write-path gates are the decision/execution UI, `cur_frm` proposal integration and real-Frappe verification on a disposable migrated site. Archiving `desk-business-write-proposals` remains a separate owner decision.

**Open items carried forward, do not read as closed:** (1) **Task 16.3 remains unchecked** — the browser-rendered Desk hop has still not been tested, because no browser binary or playwright/puppeteer cache is available in this environment; this change adds its own gated live-verification tasks (9.1–9.5) on top of it. (2) **Audit durability under Frappe request rollback is a separate future hardening item** — a request that fails after its audit write leaves no trace of the attempt, because the ordinary request rollback destroys the row; recorded only, with no compensating write, no `flags.commit()`, no new audit vocabulary and no rollback handling introduced by the metadata fix. (3) Still unproven from the earlier U5 pass: adapter-level field-level `permlevel` enforcement (L-7), plus forged-`site` and oversized-list rejection, which remain offline-verified only.

## 2026-11-28 byok-model-configuration — provider upgrade, offline only

OpenSpec change `byok-model-configuration` in the `feat/nexmate-chat-ui`
worktree. The user can open the drawer gear, save provider connections, run
Test & Sync Models, choose an enabled model or Server default, and bring a
local or hosted provider key.

**What changed.** New `NexMate Provider Connection` parent (owner/site, label,
provider, Password key, cloud consent/time, active model, test/sync metadata)
and `NexMate Provider Model` child (`model_id`, label, enabled, source). New
`NexMate Settings` fields `lm_studio_base_url` and
`custom_openai_base_url` beside the gate and existing endpoints. New
`provider_config.py` helper and eight whitelisted methods (list, save/delete
connection, save/delete model, set active, test, sync). `rag/providers.py` is
the single registry/adapter (10 presets, base-URL normalization, `/models`
parsing, error map, one `completion()` site). `/provider/test` and
`/provider/models` replace `/model/test`; discovery merges into the child
catalog and a manual model ID is always available. The gateway loads the
active connection/model server-side; the browser form allowlist is unchanged.
Egress remains per request (local presets local; cloud presets require
consent for prompt/history/company/live result). The drawer has provider
cards, connection status, a searchable model list, a grouped selector and
partial+Retry; keys are write-only. An idempotent patch removes the
superseded empty flat table.

**Evidence (offline).** 789 Python tests OK (1 skipped), including
`tests/test_providers.py` (routes, `/v1`/trailing-slash, Anthropic headers,
Gemini prefix, error codes) and `tests/test_provider_config.py` (owner
isolation, one key/many models, consent, clear key, one active model,
discovery merge). Node harness 123 PASS (provider cards, connection save,
key only to Frappe, Test & Sync, grouped selector, partial+Retry); `node
--check`; strict OpenSpec valid (one info: the `nexmate-chat-ui` MODIFIED
delta requires `x-style-desk-chat-ui` to be archived first); `git diff
--check`; no new dependency.

**Test Bench (2026-11-28).** DB+files backup; `bench --site frontend
migrate` exit 0; `NexMate Provider Connection`/`NexMate Provider Model`
tables created and the old empty `tabNexMate Model Config` removed by the
patch; Settings retains allow=1 and LiteLLM `http://localhost:4000`. New
bundle/CSS copied to the frontend assets (HTTP 200), backend restarted,
FastAPI restarted from the worktree (`/health` 200, `/provider/test` 401
without the service key). A live Ollama connection test through the gateway
returned sanitized `unreachable` (Ollama down) and was deleted; no provider
key was entered. No browser was available for a rendered UI run.

**Desk asset fix (2026-11-28).** Desk requested `/copilot.bundle.js` (404,
HTML MIME) because the monorepo keeps `public/` at the app root, so Frappe's
manifest lookup could not resolve the bare filename. `hooks.py` now uses
explicit `/assets/erpnext_ai_copilot/copilot.bundle.js` and `copilot.css`
URLs; the frontend manifest was synchronized, the site cache and shared
`assets_json` key cleared, and the backend restarted. Rendered Desk HTML now
requests both `/assets/...` paths, which return HTTP 200 with the correct
MIME types; the root path remains 404. `tests/test_frappe_isolation.py` pins
the hook values.

**Live owner test (2026-11-28).** LiteLLM Proxy at
`http://localhost:49015` tested `connected`, synced 31 models, and activated
`deepseek-v4.1-flash`; LiteLLM maps it to
`opencode_go/deepseek-v4.1-flash`. FastAPI telemetry records
`litellm_proxy`/`deepseek-v4.1-flash`, route `rag`, retrieval used,
confidence high, 16.3 s, no error. The Selling answer matched
`data/raw_docs/erpnext/selling.md`; key handling is the encrypted `__Auth`
row and no key appeared in responses/logs.

**Pending.** Local Ollama/LM Studio generation, the other hosted presets,
manual model fallback, a second-user owner negative, and a rendered-browser
settings run. No commit, push or archive yet. No commit, push or archive. M7 remains CLOSED; no production
migration/write, system cloud consent or release approval; U1–U10
unchanged.

## 2026-11-28 x-style-desk-chat-ui — implemented offline, uncommitted

OpenSpec change `x-style-desk-chat-ui`, applied under the owner's explicit
"Apply the change" instruction. All offline tasks (sections 1–8) are done;
live verification (section 9) is gated and unchecked.

**What changed.** Backend: `conversations.list_for_user` (owner+site-bounded
listing, pure `conversation_snippet` helper, defensive re-check through
`get_owned_doc` per row), whitelisted `api.list_conversations` (envelope
discipline unchanged; whitelist inventory now 12), streaming in
`rag/generator.py` (a ContextVar sink consulted only by the answer leg's
first pass; corrective retries stay buffered and mark a replacement; ONE
`completion(stream=...)` call site preserving the NoSwitchingGuard), the
`/orchestrate` NDJSON branch in `service/main.py` (worker thread + queue;
`delta`/`replace`/`final` events plus `read_request`/`error` control
events; 512-delta/1MiB bounds; read-request turns never stream), and the
gateway relay in `api.py` (server-set Accept header on conversation turns
only; `_parse_turn_json`/`_validate_final` extraction byte-identical for
buffered behavior; `_consume_stream` relays deltas via
`frappe.publish_realtime`, validates the final payload against the
unchanged allowlist, persists once, emits `done` only after validation; a
contract violation after deltas emits `error` and persists nothing; an
unterminated final line is still honored). Frontend: full bundle rebuild —
drawer, navbar/chrome entry with recorded fallback, history
surface/list/search/confirmed delete, new-chat-never-deletes, streaming
display-only rendering with reconcile, send↔stop, capability pill, action
rows (copy/regenerate), Midnight Signal CSS scoped under `#cp-root` with
static scoping assertions in the harness. Docs: canonical visual spec
updated, UI_SPEC updated, README/DEVELOPMENT updated, ADR recorded.

**Evidence (offline).** 761 Python tests OK (1 skipped, 0 failures) —
baseline 698, +63 additive tests across `tests/test_streaming.py` (13),
gateway listing/relay/bound classes, updated whitelist count and two
consciously-retired bundle assertions (start-fresh-reset behavior, mode
select) — zero tests weakened, each retired assertion asserts the new
required behavior. Node harness green (exit 0) including the new Desk
checks. `node --check` clean. Egress single-transmission guard intact
(one `completion(` site at `generator.py:239`, test updated to the new
line). Secret scan over the diff recorded in the final validation step.

**Not done here.** No commit (the owner has not instructed one). No
migration, no DocType change, no dependency added. Live tasks 9.1–9.5
unchecked: the `frappe_docker_copilot_test-*` stack is stopped and no
browser exists in this environment. `erpnext_read.py`, `audit.py`,
`doctype_meta.py` byte-identical; the worktree's pre-existing uncommitted
`AGENTS.md`/`.agents/`/`skills-lock.json` edits untouched. No
production-readiness, write or cloud-consent implication.

## 2026-09-29 fix-metadata-projection-null-contract — CLOSED, committed and pushed (`458e601`)

OpenSpec change `fix-metadata-projection-null-contract`, committed `458e601`
(parent `54dc291`) and pushed to `origin/main`; `main` and `origin/main` are both
at `458e601`. **CLOSED.** Source change is limited to the value-normalization
block of `doctype_meta.project_meta`; no other source file, test, configuration
or DocType was modified.

The defect was a producer/consumer **representation-contract** gap rather than
an authorization, policy or capability failure. `retire-chat-only-developer-capability-model`
specified the projected attribute *set* and the *bounds* but never the *value
representation*, so the consumer enforced a scalar guarantee the producer had
never made. Frappe stores `DocField.label` as NULL when a field is saved without
one — normal for every Section Break, Column Break and HTML field, and also
occurring on ordinary data fields — and the old producer passed that NULL
through verbatim, so the strict consumer refused the entire payload with HTTP
422.

**What the producer now guarantees (design D22).** The projection is *total*:
for every projected field, exactly the five declared attributes, each present
once and each a concrete scalar.

| attribute | representation | null mapping |
|---|---|---|
| `fieldname` | `str` | `None` → `""` |
| `fieldtype` | `str` | `None` → `""` |
| `label` | `str` | `None` → `""` |
| `reqd` | `bool` | `None` → `false`; integer → `bool` |
| `read_only` | `bool` | `None` → `false`; integer → `bool` |

No other value is coerced; a value that is already a `str` or a `bool` crosses
unchanged. The pre-existing blanket `str(value)` conversion was removed, because
it was precisely the arbitrary scalar coercion the approved decision forbids; it
is observationally equivalent on this site (Frappe's `fieldname`/`fieldtype`/
`label` are `varchar`, therefore always `str` or NULL) and is pinned by test.

**The consumer remains strict, intentionally.** `service/auth.py` is
byte-identical to the prior baseline; its `str`/`bool`/`int` assertion is the
enforcement point that makes the producer's guarantee observable, and it still
refuses a deliberately malformed payload. Relaxing it was considered and
rejected: it would remove the second of two independent layers, would only fix
`label` while leaving any future nullable attribute exposed, and would make the
metadata validator more permissive than its business-read sibling, whose
producer already guarantees `as_dict(no_nulls=True)`. No key is dropped, no
fieldtype is special-cased, and the representation is not administrator-
configurable — that matches D21, which fixes the attribute set as a hardcoded
invariant. D21 itself was not edited; the D21/D22 relationship is recorded in
this change's `design.md`, and D22 is stated once.

**Evidence.** 657 Python tests OK (1 skipped, 0 failures; baseline was 633, so
+24 new tests across 13 producer and 11 integration/regression tests, all
additive with zero removed lines). 189 focused tests OK across
`test_doctype_schema_policy`, `test_gateway_metadata_dispatch`,
`test_u5_read_boundary` and `test_erpnext_read_adapter`. `openspec validate
fix-metadata-projection-null-contract --strict` valid; `--changes` 2 passed /
0 failed; `--specs` 14 passed / 0 failed; `git diff --check` clean. Controlled
sweep over all 398 metadata-eligible DocTypes, each projected by the real control
plane and validated by the real consumer: **270 previously failing / 128 clean
before the fix → 0 failing / 398 clean after**, with no unrelated failures.
"Eligible" is structural (`istable=0`, `issingle=0`, non-NexMate) and independent
of the metadata access policy; the sweep ran under `metadata_access_mode: all`
with a developer session and is not a claim about authorization. Live on test
site `frontend` (Frappe 16.31.0 / ERPNext 16.33.0): `Customer` and `DocShare`
round trips HTTP 200 with `mode: developer`, `confidence: high` and the correct
`tools.erpnext://` source; `Customer` projects 87 fields with exactly five keys
per entry, no `None`, strings as `str`, flags as `bool`, 21 empty labels;
employee metadata refused with the metadata-specific collapse and no sources;
child table, Single, nonexistent and wildcard DocTypes all denied; the metadata
path makes zero `erpnext_read.attempt_read` calls; no business value, `options`
or `permissions` enters metadata context; no shared ERPNext credential is
introduced or referenced; exactly one committed `doctype_schema` audit event per
successful resolution, with the ordinary vocabulary. Business-read
authorization is unchanged — the 6/6 baseline (3 users × 2 fixture customers,
matching native `frappe.has_permission`) remains authoritative, and the 4/4
rerun performed here is a strict subset that omitted the `Administrator` row,
not a replacement for it; `erpnext_read.py` is byte-identical to `54dc291`.

**Scope boundaries held.** `audit.py` byte-identical to the prior baseline
(`7b6b135a9a90a5113b7c5fd630bacba1`); `service/auth.py`, `erpnext_read.py`,
`api.py`, `orchestrator.py`, `policy_limits.py`, `hooks.py` and the NexMate
Settings DocType all byte-identical. Audit vocabulary and authorization behavior
unchanged. No compensating audit write, no `flags.commit()`, no out-of-band
write, no new audit vocabulary, no duplicate audit event and no special
rollback handling were introduced.

**Runtime note, not a product defect.** The first post-change live `Customer`
request still returned HTTP 417 while the sweep in the same container reported
398/398 clean, because the long-running Frappe web process had imported
`doctype_meta` before the edit and kept the old module in memory; the file on
disk and the rebuilt `.pyc` were already correct. After a backend container
restart, with no file edited, the identical request returned HTTP 200. This is
module-lifetime behaviour of the dev deployment, recorded so the run is
reproducible.

**Not closed by this change.** **Task 16.3 remains OPEN** — the browser-rendered
Desk hop is still untested, no browser was installed to work around that, and
Task 16.3 is deliberately left unchecked in the change's `tasks.md`. **Audit
durability is out of scope** and remains a separate future hardening item: the
investigation established that the audit row for the previously failing request
was genuinely written and then destroyed by the ordinary Frappe request
rollback after the consumer's 422, leaving no trace of the attempt. The observed
effect is now moot for that scenario, because the successful `Customer` request
commits its single `doctype_schema` event as normal. Both items require their
own separately approved OpenSpec change; no production-readiness, write, cloud
consent or threshold implication is carried by this fix.

## 2026-09-27 U5 frappe-native-authorized-erpnext-reads — implementation and offline evidence

OpenSpec change `frappe-native-authorized-erpnext-reads`. The authenticated
Frappe request process is now the authorization enforcement point for ERPNext
business-data reads (`document`, `list`).

- New `frappe_app/erpnext_ai_copilot/erpnext_read.py`: sole subject
  `frappe.session.user`; no `user`/`actor`/`username`/`site`/`mode` parameter;
  strict operation/doctype/name/field/filter/limit validation (no wildcard, no
  nested filter objects, no unsafe field refs, adapter list bound 20 vs the
  contract's 100); permission-aware ORM only; field-level read permissions
  applied before serialization with explicit projection and null-pruning;
  minimized result; one metadata-only `erpnext_read` audit event per read;
  fail-closed audit; not-found/permission-denied collapsed to one
  caller-indistinguishable outcome.
- Read seam: inference emits an untrusted read REQUEST; the gateway performs
  the authorized read in-process and returns a bounded Frappe-produced
  `authorized_context`. Bounded round trips, inbound-only, never relayed to the
  browser (response allowlist unchanged). Browser-supplied
  `authorized_context`/`read_request` refused.
- Orchestrator cutover: the user business-read path no longer calls
  `tools/erpnext.py`. Model-proposed `fields`/`filters` are constrained to a
  mirrored allowlist before the request leaves inference.
- Audit DocType gained `erpnext_read` plus `not_found`/`permission_denied`/
  `invalid_request` outcomes; `retrieval` and the existing outcomes preserved.
  This was a DocType option change requiring a migration. The migration was
  subsequently approved and run on 2026-09-27: `bench --site frontend migrate`
  exited 0, all four NexMate DocTypes persisted, there was no orphan deletion,
  the new action and outcomes are live, and `record_audit` persistence to the
  database was verified. See the INCIDENT record in the archived U5
  `verification-notes.md` for the pre-existing app-registration root cause and
  repair.
- Legacy `/tools/erpnext/{schema,document,list}` retained and marked deprecated
  with an explicit non-authorizing access policy; not removed.
- Mode is orthogonal: the same user gets the same authorized result in either
  mode (tested).

**Offline evidence:** 457 Python tests OK (1 skipped), Node harness passing,
`node --check` clean. Two test suites added: `tests/test_erpnext_read_adapter.py`
(40) and `tests/test_u5_read_boundary.py` (25), plus a gateway read-seam class.

**Live evidence obtained 2026-09-27** on test Bench site `frontend` (Frappe
16.31.0 / ERPNext 16.33.0) under explicit project-owner approval: the two-user
allowed/denied authorization matrix; the User Permission, owner (`if_owner`)
and DocShare cases; the audit DocType migration; an authorized read with the
ERPNEXT credential absent; and byte-identical caller output for not-found
versus permission-denied. Source: the archived U5 `verification-notes.md`,
"Live evidence" section. **Still unproven:** adapter-level field-level
`permlevel` enforcement (L-7), forged-`site` rejection live evidence, and
oversized-list rejection live evidence — the latter two are offline-verified
only. `schema` reads remain on the retained legacy client per Decision 12. The
shared credential is **not** eliminated: it is retained for the version
lookup, the DocType schema read, the write path and the deprecated legacy
`/tools/erpnext/*` routes, so inference-side ERPNext risk is reduced, not
eliminated. U1,
knowledge-corpus retrieval ACL parity, and the M7 production-readiness decision
are unchanged.

## 2026-09-26 Post-M7 routing stabilization — DEMONSTRATED (28/29 live)

Two documentation-scoped OpenSpec changes fixed the four live route defects M7 had recorded, then contained the three regressions the first fix introduced. No milestone was opened; no architecture, governance or scope decision changed.

| Change | Implementation | Archive | Live result |
|---|---|---|---|
| `fix-routing-precision-after-m7` | `9f274ed` | `ba51b47` → `archive/2026-09-25-fix-routing-precision-after-m7/` | 26/29 (surfaced 3 regressions) |
| `fix-post-live-routing-regressions` | `ee8b0de` | `4ec4463` → `archive/2026-09-23-fix-post-live-routing-regressions/` | **28 passed, 1 failed, 0 harness errors** |

Final live evaluation 2026-09-23: model `qwen2.5-coder:7b` digest `dae161e27b0e`; `evaluation/routing_cases.json` deliberately unmodified to preserve the M7 baseline. Staging ERPNext was unreachable during that run, so the ERPNext read branch returned lookup-failure; the archived evidence records this as a read-branch/lookup-availability condition, **not** a routing failure, and the routing verdicts stand. Resolved: code-location → `code`; ambiguous "payments" → `clarify`; unrelated new topic → `rag`; a knowledge question no longer becoming `clarify`; follow-up purchase → `rag`; dead-port degraded path → safe degraded `clarify` without entering generation.

**Not fixed:** the sole remaining non-pass, `bye` ("see you later"), is repeated unparseable small-model NLU output — recorded as **model-output variance, not a demonstrated routing regression, and deliberately not relabeled fixed**.

**Do not confuse the two figures.** M7's authoritative live matrix was **25/29** and remains the historical M7 record. The 28/29 above is post-M7 stabilization evidence. Both archived changes state verbatim that they carry no production-readiness, write, cloud, U/O or threshold implication, and that **M7 remains authoritative**.

## 2026-09-26 Post-M7 orchestrated populated ERPNext retrieval — DEMONSTRATED

Post-M7 staging evidence (not an M7 re-run; M7's "not demonstrated" record stands as history). Single user-level request through `orchestrator.handle_question` (developer mode) at staging `http://localhost:8081` as normal integration user `nexmate.integration@example.com` (no admin credential, no credentials recorded): "What is the customer name of the Customer named Test?" → NLU `task` 0.8 → route `erpnext` (classifier, `{op: document, doctype: Customer}`) → `GET /api/resource/Customer/Test` 200 in 0.05s (`customer_name = Test`) → payload-grounded local generation (`ollama`/`qwen2.5-coder:7b`, 5 local calls incl. built-in retries, no cloud) → "The customer name of the Customer named Test is Test. [1]" with source `tools.erpnext://Customer/Test`. Total 45.2s (model retries+generation; retrieval fast). No writes, no permission/data changes, no code changes. Raw artifact `/tmp/live29/orchestrated_populated_evidence.json` (outside repo by procedure); run timestamp 2026-09-26T05:32:30Z.

Boundary (unchanged elsewhere): populated business-data retrieval through orchestrator is now demonstrated; administrator-only Customer schema (87 fields) demonstrated separately; Customer schema with the normal integration user remains not demonstrated (previously 403); full Developer Mode, production readiness, production writes, and cloud consent are unchanged; M7 remains authoritative.

**Developer Mode — four separate claims, do not conflate them.** The 2026-09-26 run used `orchestrator.handle_question(..., mode="developer")` with inference-side `chat_only=False`, which **bypasses** the Desk gateway's hard-coded `"execution_scope": "chat-only"` (`frappe_app/erpnext_ai_copilot/api.py:236`).

1. *Inference-side developer capability* — **demonstrated** 2026-09-26 (the ERPNext branch routed a real user question).
2. *Desk-facing Developer Mode experience* — **not demonstrated**; the Desk gateway denies code and ERPNext dispatch in **both** personas.
3. *Permission parity with the incoming Desk identity* — **unresolved**; the ERPNext client uses one configured shared upstream account (`tools/erpnext.py:46`), not the requesting user. M4 shipped coarse retrieval tiers by intent; **U5 remains open**.
4. *Developer Workbench* — **deferred** (R20, no implementation milestone).

No permission change is proposed or implied. The normal integration user's `Customer` schema 403 is an upstream Frappe permission outcome, recorded as still-not-demonstrated.

## 2026-09-19 m6-open-source-packaging — investigation, offline + live verification (packaging, 13/13 tasks)

Change `openspec/changes/m6-open-source-packaging/` (M6, 13 tasks, investigation-first). Offline investigation on this box (no `bench` binary on host PATH): repo root has no `pyproject.toml`/`setup.py`, so plain `bench get-app <repo-url>` is not expected to discover the app — supported path is `apps.json` with `directory: frappe_app` (added, untracked; JSON-validated). `frappe_app/pyproject.toml` name `erpnext_ai_copilot` + `tool.bench.frappe-dependencies`; `hooks.py` has all six `app_*` fields; `modules.txt` + 4 DocType dirs present. Self-containment proven offline: source `grep ^import/from config/tools/service/rag` in `frappe_app/` → 0; hard-coded path scan → 0 runtime hits (1 allowed docstring mention of `~/ERPNext-AI` in `proposals.py:87`); isolated `PYTHONPATH=frappe_app` subprocess imports `proposals`+`audit` OK; `tests/test_frappe_isolation.py` 4/4 OK; fallback `NEXMATE_DURABLE_DIR` → site private → app private (never `config.PROJECT_ROOT`). Decision: **Option A — Preserve monorepo** (recorded in `design.md` Decision Record 2026-09-19); Option B N/A (no move, no shim, no `service`/`rag`/`tools` move). Fresh `git clone file://repo /tmp/m6-fresh` OK: structure + 4 DocType dirs + `py_compile` OK + isolated import OK without `~/ERPNext-AI` on `PYTHONPATH` (`apps.json` untracked so absent from clone, as expected pre-commit). Offline suites 2026-09-19: `330` Python tests `OK (1 skipped)`, `67` Node PASS, `node --check` clean, `openspec validate --specs --strict` 10 pass, `git diff --check` clean. Guardrails held: no `NEXMATE_DURABLE_FALLBACK` in env, zero live business writes, no `~/projects/frappe_docker` access, no `docker restart/rebuild`, no inference calls, nothing staged.

**Live verification 2026-09-19 (user-authorized sync, `test-fresh-clone` only, frontend untouched):** the running test Bench (`frappe_docker_copilot_test-frontend-1`, `bench` 5.31.0, Frappe 16.31.0 / ERPNext 16.33.0 image, app 0.1.0) held a STALE pre-M5 copy with no pip metadata. Negative first: `bench get-app file:///tmp/m6-getapp-test` fails `FileNotFoundError: .../apps/m6-getapp-test/setup.py` (bench 5.31.0 expects root setup.py/pyproject) — plain get-app cannot discover the monorepo, confirming the `apps.json` `directory` path. Then: `rm` stale copy + `docker cp frappe_app` + `chown frappe:frappe` + drop `__pycache__` + `./env/bin/pip install -e apps/erpnext_ai_copilot` (0.1.0 OK) + `bench --site test-fresh-clone migrate` exit `0` (`Updating DocTypes for erpnext_ai_copilot: 100%`, after_migrate hooks). Verified: `frappe.get_all` → 4 DocTypes; `SHOW TABLES LIKE 'tabNexMate%'` → 4; counts `0 0 0 0`; `get_versions` → frappe 16.31.0 + app title/description (no TypeError); installed-context `import erpnext_ai_copilot.proposals` → path `apps/erpnext_ai_copilot/...`; `frappe.get_attr("erpnext_ai_copilot.proposals.TOOL_PROPOSAL_DOCTYPE")` → `NexMate Tool Proposal`. Synthetic `create_tool_proposal` via get_attr → fail-closed `ValidationError: NexMate gateway configuration error` (site key/url unconfigured — correct, no row, no inference call). (Note: bare `execute 'import ...'`/dotted-path expressions are invalid bench `execute` syntax — `execute` evals without the app imported — so valid dotted/get_attr forms were used.) Site has frappe + app only (no ERPNext), so no Customer check applies. Frontend NOT migrated/installed (read-only re-check: 4 DocTypes, 0 rows, apps list unchanged). Temp clones removed on both sides. All 13 M6 tasks complete; archived as `2026-09-19-m6-open-source-packaging`; M6 **CLOSED**.

## 2026-09-18 durable-tool-execution-audit — implementation and offline evidence

Change `openspec/changes/durable-tool-execution-audit/` (M5, 20/20 tasks): durable Frappe-owned `NexMate Tool Proposal` lifecycle (actor/site-bound, immutable payload/diff + SHA256, correlation, expiry 15 min, preconditions, advisory lock per target, idempotency key) with permission recheck at execution, serialized conflicting operations, uncertain-outcome reconciliation without blind replay; separate confined code/Git executor (root-contained, tracked-not-ignored, clean-tree, per-edit atomic commit) — inference never writes directly; correlated audit ledger (`NexMate Audit Entry`, actor/site/correlation/request/action linkage, redacted details, access-controlled, retention-aware, `audit_pending` repair); policy-filtered Debug view (minimized to actually accessed fields/results, never revealing denied sources, each view audited). Frappe envelope now carries durable proposal flows (`frappe-api-gateway` ADDED) and every tool path requires Frappe-authorized durable approval (`endpoint-access-control` ADDED). Contracts frozen in `tools/contracts.py` (bounded inputs/outputs, side-effect class, approval flag, typed errors, timeout, provenance). DocTypes `NexMate Tool Proposal` and `NexMate Audit Entry` plus `data/durable_proposals/` and `data/audit_ledger/` fallback for offline tests. Cutover: legacy RAM proposals become durably expired on first restart after cutover; prior JSONL `data/erpnext_writes.jsonl` remains readable, not authoritative; no production grants changed. Offline verification (dotenv disabled, mocked transports, `NEXMATE_DURABLE_FALLBACK=1`): `tests/test_durable` (durable lifecycle), `tests/test_audit_ledger` (correlated lifecycle, redaction, access, retention), `tests/test_debug_transparency` (authorized disclosure, minimization, audit), `tests/test_legacy_replacement` (direct inference refused, executor not bypassable, G3/G4 regressions), `tests/test_contracts` (explicit schemas) — **35 tests OK (1 skipped due to dirty tree)** for M5, plus 30 hardening + 4 isolation for **330 total (1 skipped)** after hardening (259 existing + 35 M5 + 30 hardening + 4 isolation); Node harness 67 checks pass (64 original + 3 new isolation), `node --check` clean, `openspec validate --specs --strict` 7 specs + 1 change pass, `git diff --check` clean, secret scans clean. Limits: live Bench/Docker verification, concurrent stress, and production-write approval remain future gates; `ARCHITECTURE.md` still describes pre-M5 executor/audit as target (separate HLD reconciliation, not edited here). Test data cleaned (fallback cleared). Deferred: U1 tenancy, U2 ingestion ownership, U5 permission parity beyond tiers, U8 versioning/packaging, U9 budgets, MCP/Workbench, SQL generation — all remain deferred per design.

## 2026-09-18 acl-aware-knowledge-retrieval — implementation and live evidence

Change `openspec/changes/acl-aware-knowledge-retrieval/` (M4, 25/25 tasks):
coarse-grained retrieval ACL (`rag/acl.py`: site/visibility/allowed_roles,
public-global, fail-closed) enforced pre-retrieval on vector pools and BM25
candidates; Frappe-derived envelope scope (`api.py`, persona-preserving);
versioned index generations (`rag/generations.py`: staged builds, atomic
publish, rollback, revocation ledger, fingerprint gate); deny-by-default
egress boundary (`rag/egress.py`) wired into generation/retries/NLU/
condensation/embeddings/judges; ingestion stamping + `--site`/`--collection`
flags; legacy direct calls degrade to public-only (explicit 422/404 for
retired paths). Live migration on the test-Bench corpus: backfilled 7,410
public + 325 project chunks (vectors untouched, metadata backup kept),
published `gen-1-m4` (384-dim fingerprint verified), served live.
Negatives proven live (cross-site/intra-site/unstamped absent from all
candidates; legacy public-only); role grant/revoke effective immediately
(no restart); full deletion→rollback→revocation-refusal cycle live;
15/15 held-out questions non-empty under authorized scope with zero
legacy leaks; G3 boundary regression re-passed. Limits: generation LLM
unreachable here, so chat-path retrieval and cited-RAG-with-history are
unit/operator-probe covered only; Frappe role resolution sits atop
Frappe's own roles cache (a deleted Role left a stale entry until explicit
`hdel` — recorded caveat for revocation timing); `ARCHITECTURE.md` still
describes pre-M4 retrieval (separate HLD reconciliation, not edited here).
Test data cleaned (0 threads, fixtures removed, probe disabled, roles
restored). Suites: 256 Python OK, 67 Node PASS. No commit/push; live Bench
left running with the app installed.

## 2026-09-18 frappe-owned-conversation-state — implementation and live evidence

Change `openspec/changes/frappe-owned-conversation-state/` (G3): Frappe-owned
`NexMate Conversation` records (owner+site, child turn table) replace the
deleted JSON session store; gateway `ask()` takes an optional owned
`conversation_id` (stateless without); new owner-checked
start/transcript/reset methods; inference validates envelope consistency
only and persists nothing; legacy `session_id`/reset paths fail explicitly
(422/404). Desk auto-starts/restores/resets owned threads; preview
stateless. Live Bench (`frappe_docker_copilot_test`, site `frontend`):
migrate created tables; start→ask→transcript→reset verified as
Administrator; System-Manager probe user refused on admin threads and
served on its own; 3-way parallel asks serialized (1 winner + 2 loud
`Conversation is busy` retries, zero lost turns, retry succeeds);
inference-down ask leaves the lone user turn (explicit pre-append commit);
backend restart preserves threads; Task 6.3 boundary checks re-verified
(401s, health, forged-field refusal). Limits: generation LLM unreachable
here (degraded clarify, no tools), so cited-RAG-with-history is
unit-covered only; `ARCHITECTURE.md` still describes the old JSON store
(separate HLD reconciliation, not edited here). Test data cleaned
(0 threads, probe user disabled). Suites: 202 Python OK, 67 Node PASS.
No commit/push; live Bench left running with the app installed.

## 2026-09-18 Task 6.3 verification — live Bench/Desk acceptance (PASSED with noted limits) [SUPERSEDED for sessions: threads are now Frappe-owned; boundary checks re-verified above]

Environment (user-scoped to `~/copilot/frappe_docker_copilot_test`, project
`frappe_docker_copilot_test`): Docker Desktop 4.86.0 recovered from the
2026-09-17 WSL-integration outage on its own; no Bench/Docker repair was
needed. 8 services Up (backend/frontend/websocket/queues/scheduler,
mariadb:11.8 healthy, redis ×2), image `frappe/erpnext:v16.33.0`, single
site `frontend` (default), Frappe 16.31.0 / ERPNext 16.33.0. NexMate
installed live-container style (existing `frappe_app/` copied into
containers, `env/bin/pip install -e`, `install-app`, `bench build`;
frontend serves built `copilot.bundle.7NJBDU3K.js` + css, both HTTP 200).
FastAPI ran from this repo (`.venv` uvicorn :8000) with a strong 64-hex
test key, `NEXMATE_FRAPPE_SITE=frontend`, `ENV=development`,
`DEV_UNAUTHENTICATED=0`; stopped after the run. Site config:
`copilot_api_base=http://host.docker.internal:8000` (resolves in-container),
`nexmate_developer_roles=["System Manager"]` (JSON list via `--parse`),
`nexmate_inference_timeout=30` (JSON number via `--parse`).

| # | Check | Result |
|---|---|---|
| 1 | Desk reachable | PASS — `:8081/desk/home` 200 (442 KB) as Administrator |
| 2 | App loaded | PASS — Desk HTML includes built bundle hash; `bench list-apps`/Module Def/hooks confirm install; `get_versions` lists all 3 apps |
| 3 | Authenticated `ask()` | PASS — session-cookie + CSRF POST → 200 (`smalltalk/high`, `capability/high`) |
| 4 | No direct browser→inference | PASS — Desk flag is `pathname==="/ui/preview.html"`; Desk path fetches same-origin `/api/method/...` only (0 `:8000` fetches); gateway-only key server-side; leak scans (key vs Desk HTML/bundle/logs) clean |
| 5 | Server-side user/site/mode | PASS — mode derived from actual roles; forged `user`/`execution_scope` fields → `unsupported_gateway_fields`; site mismatch → sanitized `gateway_upstream_http_error` |
| 6 | No browser elevation | PASS — mapping `[]` + browser `mode:"developer"` → `employee` (2/2, no implicit admin elevation); `["System Manager"]` → `developer` (3/3); browser `mode:"employee"` ignored (3/3) |
| 7 | Server-side credential forwarding | PASS — end-to-end 200s only possible with valid key (fail-closed service); wrong-key rotation produced safe gateway failure, restored after |
| 8 | FastAPI rejects without key | PASS — no header → 401 `service_credential_required`; wrong key → 401 `invalid_service_credential` (strict even in development) |
| 9 | Minimal `/health` | PASS — exact `{"status":"ok"}`, unauthenticated, incl. from inside the container |
| 10 | Chat-only preserved | PASS — versions suppressed (`unknown/unavailable`); capability text describes chat only |
| 11 | No code/ERPNext/write dispatch | PASS — code + ERPNext probes → deterministic Desk-unavailable denial; write probe → clarify/low; Customer count 0 before and after |
| 12 | Normal chat | PASS (bounded) — `hi`/`help` high-confidence; LLM-backed RAG untested (see limits) |

Limits (unchanged scope, not failures): generation LLM unreachable from
this runner (LiteLLM errors → safe degraded `clarify`, no tools/leak), so
cited-RAG answers were not exercised live; Desk start-fresh button not
clicked live (static code evidence only); transcript restore/streaming/
realtime remain target work. Operational lessons: (a) gunicorn workers
cache site config — `set-config` needs `--parse` for JSON types AND a
backend restart before retest (one false "mode honored" reading was stale-
worker flap, disproven 3/3 after restart); (b) repo app has three
Bench-install gaps, shimmed container-side ONLY (repo untouched):
`env/bin/python` is the frappe runtime (not `/usr/local/bin`), model-sync
needs an (empty) `<app>/<Desk-module>` submodule for the `modules.txt`
entry, `app_description` hook is required by `get_versions()`, and
`public/` must live under `<app>/<pkg>/public` for esbuild discovery;
(c) `sites/assets` symlinks to container-local `bench/assets`, so built
files were mirrored backend→frontend for nginx. Archived change and specs
left untouched (still record 20/21 pending this note); no commit/push;
`frappe-owned-conversation-state` not started.

## 2026-09-17 authenticated boundary — implementation and bounded evidence

Source basis: HEAD `3e060c3` plus the uncommitted boundary implementation,
read on 2026-09-17. The user supplied the offline execution results below;
this documentation pass inspected source/tests, not live services or secrets.

- `config.py:16` and `service/auth.py:30`: production-default credential gate
  on all current direct endpoints, assets, docs, unknown paths and OPTIONS.
  Exact `/health` is fixed public minimal liveness, not readiness. The
  64-hex key must be non-repetitive; this is strength-shape validation, not
  proof of random generation. Only both exact development settings permit
  missing-header requests with valid/unset key. Blank remains invalid,
  including the copied `.env.example` assignment; see DEVELOPMENT.md.
- `frappe_app/erpnext_ai_copilot/api.py:116`: non-guest chat gateway derives
  user/site from Frappe and persona from explicit `nexmate_developer_roles`
  (default `[]`, no implicit admin elevation). Server-only key/destination;
  fixed chat-only envelope, sanitized failures, no redirect or direct-browser
  fallback. Configured read timeout is numeric `(0,900]`, default 300 seconds,
  with a 5-second connect timeout; not total duration, cancellation or retry.
- `service/auth.py:75`, `service/main.py:572`: authenticated complete envelope
  and exact `NEXMATE_FRAPPE_SITE` check precede history/routing/retrieval;
  malformed envelopes cannot downgrade to legacy, even under dev exemption.
- `orchestrator.py:862`, `service/main.py:656`: request-local `chat_only`
  blocks code/ERPNext dispatch before entry in both personas, including
  troubleshooting, rewritten follow-ups and degraded routing. Incidental
  version calls are suppressed; conversational/cited cached RAG remains.
  This is not ACL-aware retrieval or a new corpus permission grant.
- `frappe_app/public/js/copilot.bundle.js:360`: Desk chat uses Frappe only;
  mode override, slash tools and stale approval/rejection controls are
  unavailable. Start-fresh clears locally and replaces the session ID, with
  no JSON deletion request. Old responses are ignored, not cancelled.
  Preview remains a separate dual-opt-in legacy workflow without a key.
- Optional legacy sessions still forward unchanged to JSON storage. Site
  validation is not authenticated history ownership or site-isolated storage.
  Standard Frappe authentication/CSRF integration is not proven by mocked
  Frappe or stub-DOM tests. Do not deploy this as multi-user/production-ready.

| First full-pass evidence supplied for 2026-09-17 (before wording fix) | Result and limitation |
|---|---|
| `.venv` offline `python -m unittest discover -s tests`, dotenv disabled, model/network mocked | 190 tests OK; includes auth matrix, gateway and dispatch negatives. Unit/mock/local fixture evidence, not live model or Bench proof. |
| `node frappe_app/public/js/copilot.bundle.test.js` | 64 checks pass: 26 preview + 38 Desk, stub-DOM/fetch fixtures only. |
| Syntax checks | Reported pass, including bundle syntax; not lint/typecheck. |
| Strict OpenSpec validation and `git diff --check` | Reported pass; structural/documentary checks, not final implementation/security acceptance. |
| Preliminary system `python3` run | 13 import failures with the wrong interpreter; superseded by successful project `.venv` discovery, not hidden or counted as runtime defects. |

Artifacts are the supplied execution report and inspected test sources:
`tests/test_service_auth.py`, `tests/test_chat_boundary.py`,
`tests/test_frappe_gateway.py`, and the Node harness. No new result artifact
or runtime run was created here. Source/test review supports rollback only
by retaining authentication/chat-only enforcement or disabling Desk chat;
synthetic key mismatch and sanitized gateway failures are not a deployed
rotation or rollback exercise.

Latest parent-reported evidence, 2026-09-17: strict validation before runtime
implementation was independently confirmed (task 1.1 checked). Final read-only
security review found no blocking finding. OpenSpec verification mapped
18 requirements and 51 scenarios, retaining incomplete-acceptance warnings.
These bounded reviews are complete, not overall acceptance.

The last clarification/out-of-scope wording warning was fixed with
scope-aware guidance (`orchestrator.py:366`, `:382`, `:406`) and the additional
`tests/test_chat_boundary.py:236` regression test. The parent reports the full
project `.venv` rerun exited OK after that fix and the Node harness passed.
This continuation records a full rerun passed after the additional wording
test, without inferring an exact executed test count from source. The
190 Python / 64 Node counts above remain the historical first full pass.
No runtime suite was rerun by this documentation continuation.

User-supplied 2026-09-17 acceptance-session evidence (this pass reran
nothing): offline command `PYTHON_DOTENV_DISABLED=1 HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1 LITELLM_LOCAL_MODEL_COST_MAP=True .venv/bin/python
-m unittest discover -s tests` returned **191 tests OK in 1.628s**, with a
Starlette/httpx deprecation warning and no dependency changes. The Node
harness passed 64 checks (26 preview + 38 Desk); `node --check` passed for
both bundle and test harness. The user-supplied tooling inspection covered
root/nested pyproject/package metadata, Makefiles, tasks, CI, scripts and
documentation: Python lint/typecheck and JavaScript lint/typecheck are each
**not configured**; nested `frappe_app/pyproject.toml` is packaging only,
and `.opencode` package dependencies are agent tooling, not application
lint/typecheck tooling. Per explicit user acceptance, task 6.1 is complete
on this not-configured basis — reported as not configured, not passed.
Syntax checks are not lint/typecheck. Do not invent or install a tooling
stack for this acceptance.

User-supplied 2026-09-17 Bench-environment inspection: a Bench exists at
`/home/passenger/projects/frappe_docker/development/frappe-bench` with apps
`crm`, `erpnext`, `frappe`, `hrms` and `sites/development.localhost`, but no
`erpnext_ai_copilot` app directory. `bench`, `chromium` and `google-chrome`
were absent from PATH; `ss` showed only DNS listeners, not app listeners;
the bounded no-proxy curl to `http://127.0.0.1:8081` returned exit 7,
connection refused, HTTP 000. `docker ps`/`version`/`compose` could not
execute `/usr/bin/docker` (Input/output error), so container status cannot
be determined from that CLI — this is not evidence of no containers
globally. No install, start, configuration, migration, login, browser,
model or ERP-data action was performed. Task 6.3 therefore remains
unchecked: all real authentication/CSRF, Desk actions, assets, preview and
minimal-health integration checks are unverified; synthetic tests do not
substitute. In the same session the operator shell read the adjacent
`frappe_docker` `.env` through name-filtered output; nonsecret values were
visible and are not reproduced, and the target repository's actual `.env`
was not read. No credentials were used or changed.

Security status: the prior read-only security review found no blocking
finding and is not rerun; the latest independent final scope review found
no out-of-scope runtime/dependency work. Tasks 6.1 and 7.3 are closed by
explicit user authorization in this acceptance session. Task 7.3 is the
authorized handoff ONLY — it creates and implements nothing. The next
milestone requires the separately approved `frappe-owned-conversation-state`
change: Frappe-owned persistent records, authenticated user ownership, site
association, persistence across inference restarts, removal of
caller-controlled session ownership and the JSON store, and an explicit
migration/compatibility strategy. Task status: **20/21 complete; only 6.3
remains open** (unverified real Bench/Desk integration). This handoff is
not full G2/M2, production readiness, owned state, ACL isolation,
release/production-write approval or private-data cloud consent. No live
model/network/test/deployment calls, data mutation, staging, commit or
archive occurred in this documentation pass.

Historical reconciliation was archived under
`openspec/changes/archive/2026-09-17-reconcile-architecture-and-production-hld/`
in commit `10d6c8e`. Earlier unarchived/uncommitted statements below describe
that earlier handoff, not the active boundary. Pre-existing CURRENT evidence
and the September 9 JOURNAL recovery are retained. The prior conversational
redesign (`a7676ec`) used mocked NLU; its full live NLU matrix remains
incomplete and its historical provider outage is not today's health.

## 2026-09-17 documentation reconciliation (Tasks 4.1/4.2) — status and corrections

Docs-only, source-read-only pass under the approved change
`reconcile-architecture-and-production-hld`. No runtime, test, model-call,
network or data activity. At this handoff, independent review (Tasks 5.x)
was pending; it is now complete as recorded in the final acceptance journal entry.
Historical evidence below is retained, with obsolete current-state summaries
corrected and historical limitations annotated. Phase 1–8 tables and checked
DoD items report 2026-08-24 acceptance, not fresh verification. Source basis:
working-tree HLD/ROADMAP/EVALUATION at HEAD a7676ec plus uncommitted
reconciliation; no runtime artifact was regenerated. Per those documents:

- **Live NLU acceptance remains incomplete.** The 29-case routing eval
  used MOCKED NLU; sessions 18–19 report unit/mock Python and stub-DOM
  Node checks (latest aggregate 145 Python + 26 Node, recorded by the
  2026-09-09 status update) and only limited live checks. The full live
  conversational/NLU matrix required by
  `EVALUATION.md` (exact fast paths, non-exact conversation, capability,
  clarify, out-of-scope, troubleshoot, all three task routes, follow-ups,
  mode restrictions, provider timeout/invalid-output paths) has never been
  run live. Session 18's Ollama unreachability is a dated 2026-09-08-era
  observation, NOT a current connectivity measurement.
- **"Troubleshoot route" is shorthand, not architecture.** Troubleshoot is
  an NLU kind (`orchestrator.py:174`), not an eighth response route; the
  seven routes are erpnext/code/rag/smalltalk/capability/clarify/
  out_of_scope (`service/main.py:224`).
- **"BM25 can never drift" was inaccurate.** The lexical snapshot is taken
  once per process (`rag/keyword_index.py:209`) and is not refreshed after
  later ingestion/resolution insertions, so it can go stale relative to the
  vector store; global corpus statistics also feed the confidence gates.
- **RAGAS causality wording corrected.** The 0.992→0.734 faithfulness
  comparison mixes changed valid-row coverage (12→8) with a self-judge; it
  can be neither dismissed as harmless judge noise nor read alone as a
  grounding regression. Means are reported with valid-row counts and
  self-judge limitations; independent judging and per-question review are
  the future evidence requirement (`EVALUATION.md`).
- **Bench/Docker/UI status.** All sidebar/UI verification to date is
  standalone-preview plus stub-DOM harness work on this box. Real Bench
  installation, packaged-asset injection and Desk behavior are unverified;
  Docker is planned, not delivered. "Testable in-browser" always meant the
  service-served `/ui` preview, not Desk. Live API/ERPNext tests
  (2026-08-24) are not Bench deployment evidence.
- **Counts and versions are dated.** Corpus counts (1,000 pages cached,
  7,410 public / +321 project chunks) and Frappe 16.31.0 / ERPNext 16.32.3
  describe the 2026-08-24-era runs, not current inventory or connectivity.
- **Direction vs choice vs consent.** The user-approved 2026-09-17
  production direction (authenticated Frappe control plane + separate
  private inference) is recorded in `DECISIONS.md`; it selects no tenancy,
  executor, protocol or ACL implementation, grants no production-write
  approval and no private-data cloud consent.

## Session 13 — UI completion (docs/UI_SPEC.md)

> 2026-09-17 annotation: dated 2026-08-24 record. "Testable in a browser"
> meant this box's standalone `/ui` preview served by the service; "same
> bundle a bench injects" describes source identity of the asset file, not
> verified Bench packaging. Real Desk injection, transcript restoration,
> streaming/realtime remain unverified target work (ARCHITECTURE.md). The
> Session 15 rebuild to `docs/UI_VISUAL_SPEC_updated.md` (canonical blue)
> supersedes the visual direction of this era.

The Phase-1 sidebar was rebuilt as a self-contained vanilla-JS bundle:
slide-out resizable right panel with header (mode switch developer/
employee, start-fresh, close), markdown answers with fenced-code copy
buttons, citation pills that flash their source row, subtle high-
confidence badge vs prominent amber/red callouts for low/no_match,
typing indicator, service-unreachable banner, empty state with
suggestion chips, Enter/Shift+Enter + autofocus, session continuity via
localStorage + POST /tools/session/reset, route badges and live-version
footer per answer, and inline APPROVAL CARDS: /edit renders the unified
diff with Approve&Commit/Reject (Tier-2), /newdoc//editdoc render exact
ERPNext write previews with the same two-button flow (Tier-2-for-data).
Slash commands expose every tool (/read /search /explain).

Standalone preview served by the service itself at **GET /ui/preview.html**
(same bundle a bench injects), so the entire system is testable in a
browser on this box. Bench-only leftover: verifying injection inside a
real Desk (`app_include_js` + boot settings).

## Phase 7 closure note (2026-08-24)

Phase 7 accepted via user instruction to proceed (commit c7b8267); live
matrix below.

## Phase 6 closure note (2026-08-24)

Phase 6 accepted via user instruction to proceed (commit a56fa83); routing
matrix and version-authority checks below.

## Phase 5 closure note (2026-08-24)

Phase 5 accepted via user instruction to proceed (commit a029ddc); DoD met
per the verification table below.

## Phase 4 closure note (2026-08-24)

Phase 4 accepted via user instruction to proceed; verification table and
DoD status below.

## Phase 3 — Company Knowledge: what changed

- **`ingestion/ingest_project.py`** — indexes this repo into the SAME
  Chroma collection: .py files as `our_code` (stdlib-ast function/class-
  boundary chunks; oversized classes split at methods; module preamble
  merged into the first symbol chunk after a standalone-docstring chunk
  lost per-document dedupe to real code), repo markdown as `company_doc`
  (MarkdownNodeParser headings). Idempotent: deletes stale project chunks,
  never touches public docs. Live index: **7,410 public + 321 project =
  7,731 chunks**.
- **`rag/retriever.py`** — vector retrieval now runs as TWO metadata-
  filtered pools (public_doc vs our_code/company_doc) fused with RRF under
  `FUSION_COMPANY_BOOST=1.25`, so specific company answers beat generic
  framework pages without letting either corpus dominate by size.
- **`rag/generator.py`** — passages labeled "project code"/"project docs"/
  "framework docs"; prompt states project material is authoritative for
  questions about this repository's own behavior.
- **Gate hardening for self-referential corpus**: indexing our own journals
  put past negative probes (`auto_sync_with_jupiter` df=4) into the corpus,
  defeating the df=0 veto. New rule: terms with df ≤
  `CONFIDENCE_RARE_TERM_DF_MAX` cannot be RESCUED into high — such
  questions decline deterministically instead (N2 → low + sources, honest).

## Phase 3 verification (live POST /ask, `data/phase3_sweep.json`)

| Probe | Verdict |
|---|---|
| P1 project-root scoping location | PASS — walks PROJECT_ROOT config + `tools.pathsafe` resolve/verify + `PathOutsideRootError`, all verbatim (initially declined due to docstring-chunk dedupe bug; fixed + re-verified) |
| P2 dirty-tree refusal | PASS — names `_refuse_if_dirty`, quotes the actual refusal message |
| P3 hybrid RRF fusion | PASS — real constants (`RRF_K`, `BM25_K1/B`, fusion weights) with correct module attributions |
| P4 boot.py ↔ sidebar | PASS — `extend_bootinfo` → `boot_session` → `copilot_api_base` → `frappe.boot.copilot_settings` |
| P5 base64 scrub rationale | PASS — `BASE64_DATA_URI_RE`, `[image]` placeholder, gibberish-chunk history grounded |
| P6 chunking pipeline | PASS — two-stage parser/resplit with exact config values from project code |
| D2 preference case | PASS — "convert Chroma distances to similarity" cites `rag/retriever.py:_vector_pool` exp(-distance) FIRST; generic framework doc ranked last |
| Negatives | N1/N3 no_match empty-sources; N2 low + sources (honest decline, no fabrication — see gate note above) |

## Phase 3 DoD status (`docs/PHASE_3_SPEC.md`)

- [x] Custom app source code ingested and retrievable
- [x] ≥5 project-specific questions answered correctly, company code vs
      public docs distinguished (P1–P6 above)
- [x] Dual-answerable question prefers/cites company code (D2)
- [x] `progress/CURRENT.md` + `DECISIONS.md` updated (ADR [2026-08-24]
      Phase 3: corpus mixing + code chunking)

## Phase 1 closure note (2026-08-24, user decision)

Phase 1 is accepted as functionally complete. Two verification items were
consciously deferred, NOT silently skipped:
- **Real-bench sidebar install** — impossible on this box; app code complete
  and untested against a live bench.
- **RAGAS re-score post-hybrid-retrieval** — RECOVERED 2026-09-09: the
  scoring phase had in fact COMPLETED on 2026-09-08
  (`data/ragas_baseline_2026-08-24T11:32:30Z_124955.json`, verified
  against the samples file row-by-row: questions, answers, contexts,
  references all match). It was never logged — CURRENT.md still said
  "aborted mid-run". Judge = same local qwen2.5-coder:7b, embeddings =
  bge-small. The 2026-08-23 pre-hybrid table is kept below for
  comparison; the post-hybrid table is now the recorded baseline.

## RAGAS baseline (EVALUATION.md requirement)

Scored 2026-09-08 on the post-hybrid 2026-08-24 samples (hybrid retrieval +
grounding net + confidence gates), judge = same local
qwen2.5-coder:7b that generates (self-judging approximation), embeddings =
bge-small. Samples: `data/ragas_samples_2026-08-24T11:32:30Z.json`; results:
`data/ragas_baseline_2026-08-24T11:32:30Z_124955.json` (recomputed + verified
row-by-row against samples 2026-09-09; means match stored values exactly).

| Metric | Score | Notes |
|---|---|---|
| Faithfulness | **0.734** | 8/15 valid; 7 NaNs reported as judge parse failures, not zero scores. Pre-hybrid 0.992 had 12/15 valid. Changed coverage and self-judging prevent causal attribution; Q3/Q7/Q11 lows require review, not dismissal as noise. |
| Answer relevancy | **0.939** | 11/15 valid versus pre-hybrid 0.941 (15/15); similar means do not establish unchanged quality. |
| Context precision | **0.564** | 9/15 valid versus pre-hybrid 0.562 (15/15); changed coverage limits comparison. |

2026-09-17 interpretation correction: the earlier claim that the faithfulness
change reflected judge failures rather than worse grounding was unsupported.
Neither harmless judge noise nor a regression is established by these means.
Independent judging, per-question source review and held-out cases remain
pending. The recovered results and dates are retained; no rerun occurred.

Pre-hybrid baseline for comparison (scored 2026-08-23, samples
`data/ragas_samples_2026-08-23T09:04:28Z.json`, results
`data/ragas_baseline_2026-08-23T09:04:28Z_094756.json`): faithfulness
0.992 (12/15 valid), answer relevancy 0.941 (15/15), context precision
0.562 (15/15).

Harness lives in `evaluation/` (two-phase: generate in main venv, score in
`.venv-eval` Python 3.12 — ragas 0.2.x is incompatible with this machine's
Python 3.14 asyncio). Setup commands in README "Evaluate".

## Hybrid retrieval (2026-08-24) — what changed and why

Root fix for the verification-run regressions (see DECISIONS.md
[2026-08-24]):

- **`rag/keyword_index.py`** — in-house Okapi BM25 over the same Chroma
  collection (no new dependency); lazy snapshot once per process. The old
  "can never drift" claim is corrected as of 2026-09-17: subsequent index
  mutations do not refresh that snapshot (`rag/keyword_index.py:209`).
  Tokenizer folds plural/-ing/-ed/final-e suffixes identically on queries
  and corpus.
- **`rag/retriever.py`** — Reciprocal Rank Fusion of both candidate lists
  (keyword weight 1.5), then best-chunk-per-document dedupe with one
  exception: a page's second chunk joins top-k when its BM25 is >=0.9 of the
  page's best (huge multi-section pages like hooks.md were losing the exact
  answering section to lexically-tied siblings).
- **Confidence gates recalibrated on measured distributions**
  (`config.py`, probed via `evaluation/retrieval_probe.py`):
  - `high`: cosine >=0.80, or cosine >=0.74 rescued by IDF-weighted query-term
    coverage >=0.45 in the top chunks.
  - `no_match`: coverage veto (<=0.05), OR any query term absent from the
    entire corpus (df=0 — the fabrication-feature signal) unless cosine alone
    clears the high bar, OR plain cosine <0.72.
  - `low`: everything between → deterministic refusal, sources shown.
- **Generator grounding net** (`rag/generator.py`): every backticked
  identifier must appear verbatim in retrieved context; otherwise ONE
  corrective escalation (steered toward replacing with the passages' actual
  identifiers). This converted Q6's `after_save` leak into a correct
  `on_update` answer and Q3's fabricated doctype.json mechanism into the
  corpus's real `extend_doctype_class`.
- **Corpus hygiene**: stale `/erpnext/v13/...learn.md` purged from the index;
  exclusion now goes through shared `config.is_excluded_doc_path()`
  (segment-aware) in BOTH crawler and loader — the old substring pattern had
  a latent bug that would exclude `/erpnext/v...aluation`-style slugs.
  Index: **7,410 chunks**.

## Verification state (2026-08-24, post-fix)

Full live sweep through POST /ask (`data/sweep_2026-08-24_hybrid_v2.json`):

- **Positives 15/15 confidence="high"**, every answer has sources and inline
  `[n]` markers. Grounding spot-verified against corpus text for every
  previously-defective question:
  - Q3 override controller → answers `extend_doctype_class` from hooks.md
    (verbatim example; corpus notes it is preferred over
    `override_doctype_class` in v16+) — fabrication gone.
  - Q5 custom app / Q6 hook after save / Q15 debug submit-validation → all
    answered again (coverage regression resolved), each grounded.
  - Q7 migration → cites exporting-customizations + bench migrate +
    before_migrate/after_migrate hooks; earlier wrong-[6] citation and
    `/erpnext/v13/` source leak both gone.
  - Q12 scheduled jobs → every bench command (`enable-scheduler`, `doctor`,
    `show-pending-jobs`, `purge-jobs`, `schedule`, `worker`) verified
    verbatim in bench-commands-cheatsheet / frappe-commands / bench-procfile
    pages now IN context — training-knowledge leak resolved.
- **Negatives 3/3 exact `no_match` shape**: refusal message, empty sources,
  ~0.2–1.5s, zero LLM calls (sourdough / auto_sync_with_jupiter / vague
  settings probe).
- Minor residual imperfections (documented honestly): Q15 includes mildly
  tangential journal-entry advice drawn from a cited troubleshooting page;
  Q2 has light editorializing ("securely and efficiently"); a document
  contributing two chunks can produce two near-identical-looking source
  entries (cosmetic).

## Historical Phase 1 implementation and verification (2026-08-24)

2026-09-17 context: the inventory below describes that acceptance run, not
current service health, corpus counts or UI delivery. Later phases and UI
sessions supersede this minimal sidebar. Version-subtree exclusion does not
prove exact installed-v16 compatibility; citation/identifier repair does not
prove semantic grounding. Localhost binding is an operating requirement,
not authentication or a source-established measurement of today's bind.

- **Doc source resolved** — spec's git-repo option no longer exists; corpus
  crawled from docs.frappe.io `{url}.md` markdown alternates (BLOCKERS.md
  resolved; ADR in DECISIONS.md).
- **`ingestion/scrape_or_load_docs.py`** — sitemap crawl, alias→canonical
  dedupe, scope filter via `config.is_excluded_doc_path()` (shared with the
  loader as of 2026-08-24). Corpus: 1,000 distinct pages cached;
  ~174 permanently-dead sitemap entries recorded in `_failed_urls.txt`
  (re-crawl exits 1 — expected).
- **`ingestion/chunk_and_embed.py`** — MarkdownNodeParser → SentenceSplitter
  re-split; base64 data-URI scrub; stub chunks dropped; scalar metadata;
  cosine-space Chroma; loader re-applies the crawler's exclusion filter.
  Current v4-derived index: **7,410 chunks**.
- **`rag/retriever.py` + `rag/keyword_index.py`** — hybrid retrieval as
  described above; k=8, pool k×2 per signal.
- **`rag/generator.py`** — single litellm call site; grounded-only prompt
  with verbatim-identifier rule; citation-marker escalation loop;
  deterministic identifier-grounding net.
- **`service/main.py`** — POST /ask contract verified live end-to-end after
  the hybrid change (answer + sources + confidence; no_match → honest
  refusal, empty sources, no LLM call); GET /health; localhost-only; CORS
  middleware (env `COPILOT_CORS_ORIGINS`, default `*`).
- **Evaluation tooling** — `evaluation/retrieval_probe.py` (fused-score
  diagnostics for gate calibration); RAGAS two-phase harness in
  `evaluation/` (baseline recorded; re-score pending).
- **`frappe_app/`** — minimal Frappe app (sidebar panel: floating AI button,
  chat area, escaped HTML, Sources list, confidence badges, distinct red
  styling for no_match). Built per current v15/v16 conventions but **NOT
  installable-tested here — no bench exists on this box**.
- **`README.md`** — clean-machine setup (CPU-torch-first install, .env,
  crawl+embed, uvicorn, bench install steps, eval two-venv flow).

## DoD status (EVALUATION.md checklist)

- [x] ERPNext + Frappe docs ingested, chunked, embedded into Chroma
- [x] All 15 developer questions answered with correct citations (2026-08-24
      final sweep; grounding spot-verified against corpus text)
- [x] All 3 negative cases return "no confident answer" — now in the exact
      no_match + empty-sources shape
- [x] RAGAS baseline scores recorded (pre-hybrid baseline stands; re-score
      recommended but not required by the checklist wording)
- [x] FastAPI service running with the documented contract
- [ ] Minimal Frappe sidebar page verified against a real bench — NOT
      verifiable on this machine (no bench); code complete per current
      conventions
- [x] README clean-machine setup
- [x] progress/CURRENT.md accurate

## Remaining observations and next gate (2026-09-17)

- Documentation reconciliation is COMPLETE as a documentary unit (2026-09-17):
  independent read-only content review (architecture + fresh review after a
  prior reviewer's /tmp write disclosure) and security review found no
  blocking documentation findings; strict OpenSpec change validation and
  `git diff --check` pass. This is documentary acceptance only — it passes
  no runtime gate. The change is NOT archived and NOT committed; ADRs, task
  checkboxes and this file were updated by the parent after the review pass.
- Full live NLU acceptance, real Bench installation/assets/Desk behavior and
  Docker parity remain outstanding. Historical lack of Bench on this box
  is not a new environment measurement or absence of the staging API.
- The post-hybrid RAGAS recovery is recorded, not pending a first score.
  Independent judging and per-question review, including Q3/Q7/Q11 lows
  and Q2/Q15 content imperfections, remain quality-evidence gaps. A stronger
  judge alone would not establish causality or production acceptance.
- Earlier "not started" references to ERPNext reads, orchestration and
  employee mode were obsolete: Phases 5–7 implemented them and were
  historically accepted 2026-08-24, with the HLD's authorization limits.
- Versioned-subtree exclusion and the dated v13 purge do not establish a
  present corpus inventory or exact v16 compatibility. Public rebuilds can
  remove unrelated corpora; lexical snapshots and current-code chunks can
  become stale (ARCHITECTURE.md, "Known index lifecycle gaps"). No reindex
  or runtime remediation is authorized by this work.
- Production writes remain unapproved under SECURITY.md; staging gating and
  individual confirmation remain mandatory. No live flag/configuration was
  inspected. Future implementation requires separately approved changes and
  decisions in DECISIONS.md, not historical phase completion.
- Historical housekeeping: Phase 8 reported two labeled staging test
  Customers. Their current existence is unmeasured; no deletion or other
  data action is part of this change. The product has no delete operation.

See progress/BLOCKERS.md for pending review and future decision gates.

## Phase 8 — Write-capable ERPNext Agent: what changed

- **`tools/erpnext_write.py`** — SEPARATE module from the read client
  (which stays GET-only by construction). Writes exist only behind
  `ERPNEXT_WRITE_ENABLED=true` (.env), checked at propose AND apply.
- **Tier-2 discipline**: propose returns an EXACT preview (HTTP method +
  URL + JSON body) and applies nothing; apply requires explicit
  `confirmed:true`; proposals one-shot with TTL.
- **Pre-flight schema validation**: fieldnames not present on the target
  DocType are refused before any HTTP call (live-proven with a typo'd
  field).
- **Create/Update only; DELETE does not exist** in the module (test-
  asserted). Every applied write appended to
  `data/erpnext_writes.jsonl` with env label, reason, payload keys.
- **Endpoints**: POST /tools/erpnext_write/propose|apply with clean
  refusal mapping (403 flag / 400 confirm+fields+payload / 404 doctype /
  410 expired).
- Multi-step actions = sequential individually-confirmed proposals;
  silent chaining is structurally impossible.

## Phase 8 verification (live staging instance localhost:8081)

| Check | Result |
|---|---|
| Master gate | flag off -> 403 writes_disabled (proven before enabling) |
| Create | propose preview -> confirm -> Customer created live, name returned, audited |
| Server-validation honesty | group-type customer_group rejected BY FRAPPE; exact server message surfaced loudly |
| Update | rename applied live; read-back via our read tool confirms |
| Confirmation gate | confirmed=false -> 400 refusal |
| Schema preflight | typo'd fieldname refused 400 BEFORE any HTTP call |
| Audit log | both writes present with env_label=staging, reasons, payload keys |
| Tests | 88/88 unittest green (11 new guarded-write cases) |

## Phase 7 — Employee/User mode: what changed

- **Same orchestrator, restricted persona** (`orchestrator.handle_question`
  gains `mode`): no new subsystem, exactly as ROADMAP.md prescribes.
- **Least privilege by route**:
  - `code` agent -> DENIED for employees (polite out-of-scope message,
    `route_how` marked `+denied`); developers unaffected.
  - `erpnext` schema introspection -> DENIED; document/list lookups stay
    available (employees ask about their data, not metadata).
  - `rag` -> public-docs-only retrieval (company engineering corpus is
    developer material), answered with the plain-language desk-user
    persona: UI steps via awesomebar/lists/buttons, explicit rule to say
    "contact an administrator" instead of guessing at admin tasks.
- **`POST /orchestrate`** gains `mode` ("developer" default | "employee"),
  echoed in responses; unknown modes refuse.
- Generator carries two personas (`rag.generator.PERSONAS`); version
  authority still injected on both.

## Phase 7 verification (live POST /orchestrate)

| Probe | Result |
|---|---|
| E1 how-to as employee | "How do I create a Sales Invoice?" -> plain UI steps cited from public Sales Invoice docs, conf=high |
| E2 code question as employee | pathsafe question -> DENIED, "needs developer access... ask your administrator", route_how=heuristic+denied |
| E3 schema as employee | "What fields does Customer have?" -> denied with redirect hint toward document/list questions |
| E4 live list as employee | "How many roles are set up?" -> high, "20 roles ... [1]" from the real instance |
| Developer control | SAME Customer-fields question in developer mode -> full 87-field schema answer, unchanged |

## Phase 7 DoD status (self-defined; no dedicated spec doc — ROADMAP.md
## defines this phase as "restricted persona/prompt on the same
## orchestrator and knowledge base")

- [x] Restricted persona live (plain-language desk-user prompt, separate
      from the developer persona)
- [x] Least-privilege tool access enforced (code agent + schema denied;
      document/list allowed) — unit-tested AND live-verified
- [x] Knowledge-base restriction verified (employee RAG searches public
      docs only — asserted include_company=False in unit test)
- [x] Developer mode provably unchanged (live control probe)
- [x] progress/CURRENT.md updated (this document)

## Phase 6 — Orchestrator/router: what changed

- **`orchestrator.py`** — routes each question: `erpnext` (live-instance
  data), `code` (this repo's source/errors), `rag` (default, general
  knowledge). This records the 2026-08-24 three-way task router, not the
  later full conversational flow. Correction dated 2026-09-17: task-router
  classifier failure defaults to RAG (`orchestrator.py:498`); failed NLU
  uses strong task heuristics or clarification (`orchestrator.py:769`).
  "ANY failure defaults to rag" was not a universal fallback guarantee.
- **Version-awareness (PROJECT.md non-negotiable)** — the connected
  instance's Frappe/ERPNext versions are fetched read-only
  (`frappe.utils.change_log.get_versions`, cached TTL 600s) and injected
  into generation prompts on rag + erpnext branches: answers must be valid
  for Frappe 16.31.0 / ERPNext 16.32.3, not "latest docs". Instance down
  -> honest `status: unavailable`, answers continue without version
  authority.
- **ERPNext branch**: LLM extracts {op, doctype, name?, fields?,
  filters?, limit?} as strict JSON (one corrective escalation for
  fence/prose slips), executes the matching read-only client op, answers
  ONLY from the returned payload with [1]-style citations +
  identifier-grounding net.
- **Scope-aware retrieval** — generic how-tos search PUBLIC docs only;
  project-scoped questions (PROJECT_SCOPE_HINTS) keep the boosted company
  pool. Root cause fixed: our own meta-docs quote eval questions verbatim,
  so BM25 ranked EVALUATION.md/PROJECT.md above the real Frappe tutorial
  for generic questions.
- **`POST /orchestrate`** — single entry point; sessions behave like
  /ask (routing runs on the condensed follow-up question).

## Phase 6 verification (live POST /orchestrate)

| Probe | Result |
|---|---|
| Live schema question | route=erpnext(heuristic) -> "Customer DocType has 87 fields", payload-cited, versions=live |
| Honest empty count | "How many submitted Sales Orders..." -> "0 ... [1]" (instance truly has none) |
| Code question | route=code -> pathsafe walkthrough citing tools/pathsafe.py with line spans |
| Generic how-to | route=rag(classifier) -> public DocType tutorial leads; meta-file hijack GONE |
| Scoped project Q | company corpus cited (ARCHITECTURE/DECISIONS/chunk_and_embed) |
| Misroute guard | "What is a DocType conceptually?" stays rag, never touches the instance |
| Version authority | frappe 16.31.0 / erpnext 16.32.3 in every response; image-markdown leak also fixed |

## Phase 5 — Read-only ERPNext API tool: what changed

- **`tools/erpnext.py`** - GET-only by construction (no post/put/delete
  helper exists in the module; asserted by test). Credentials from .env
  (ERPNEXT_BASE_URL/API_KEY/API_SECRET, gitignored), sent only as the
  Authorization header, never logged or echoed in errors. Path segments
  percent-encoded with safe="" so ../ and / cannot form URL paths.
  Payloads capped (ERPNEXT_MAX_RESPONSE_BYTES=2MB); timeouts loud.
- **Service endpoints**: POST /tools/erpnext/schema {doctype},
  /document {doctype,name}, /list {doctype,filters?,fields?,limit?,
  order_by?} (limit hard-capped at 100). Statuses mapped cleanly:
  instance-down -> 503, upstream 403/404 passed through, oversized -> 413.
- **Config**: ERPNEXT_TIMEOUT_SECONDS / _MAX_RESPONSE_BYTES /
  _DEFAULT_LIST_LIMIT / _MAX_LIST_LIMIT.

## Phase 5 verification (live instance http://localhost:8081)

| Check | Result |
|---|---|
| Connectivity + auth | ping -> pong, HTTP 200 |
| Schema | Customer: module Selling, naming_rule By-Naming-Series, 87 field rows |
| List + filter | Roles disabled=0 -> exactly 10 expected roles; User list -> the instance's one real user |
| Document by name | the instance's one real user (address redacted) -> full record incl. roles table |
| Permission behavior | Administrator doc -> clean HTTP 403 passthrough (Frappe protects it) |
| Error path | nonexistent DocType -> clean 404 with Frappe's message |
| Empty-data honesty | Customer/Sales Order lists return count 0 (no records in instance) |
| Tests | 59/59 unittest green (7 new client cases incl. GET-only-by-construction) |

Bug found and fixed during live verification: schema lookup omitted the
DocType/ path prefix, silently querying the document list instead -
surfaced as data=[] and fixed before sign-off.

## Phase 4 — Project Memory: what changed

- **Session continuity** — `/ask` gains optional `session_id` (validated
  against `[A-Za-z0-9_-]{1,64}` before touching disk). Threads persist as
  JSON under `data/sessions/` (survive restarts), capped at
  SESSION_MAX_TURNS/SESSION_MAX_CHARS at read time. `POST
  /tools/session/reset` implements "start fresh" — clears thread state,
  never touches indexed knowledge.
- **Condense step for follow-ups** — per-turn retrieval runs BEFORE
  generation, so anaphoric follow-ups ("which constant did you just
  cite?") retrieve nothing alone and hit the absolute refusal. With a
  live session, `generator.condense_followup` rewrites the question
  against recent turns first (best-effort; falls back to raw question on
  failure); retrieval + all confidence gates then run on the rewritten
  query. Prompt demands verbatim symbols and no scaffolding filler.
- **Resolved-issue corpus** — every applied Tier-2 edit now indexes ONE
  chunk into the same collection (`source_type: resolved_issue`,
  url_or_path `<file>@<hash>` so dedupe never collapses resolutions):
  motive (proposal `context`) + commit message + diff. `tools/memory.py`
  also provides `--backfill-commit`; the three real Phase 2 doc fixes were
  backfilled with their true motivations, and the first post-feature edit
  (`6235935`, README layout) auto-indexed via the apply flow.
- resolved_issue chunks ride the boosted company pool; generator labels
  them "past fix in this project".

## Phase 4 verification (live)

| Probe | Result |
|---|---|
| Continuity, second-order | "And what other constants sit next to it in that same config block?" → condensed using prior turns' symbols → high → "`RRF_K`, set to 60 in the `config.py` file [3]" |
| Stateless control | Same follow-up without session_id → no memory of prior exchange |
| Reset semantics | reset → cleared:true; subsequent turn has no memory; resolved-issue chunks STILL retrievable afterwards |
| Resolution retrieval | "I remember the README used to have the wrong chunk count - what happened?" → high, recounts commit 8a520b3's story, sources led by `resolved_issue: README.md` |
| Auto-indexing on apply | propose(context=…)→apply → `memory.indexed=true`, chunk `README.md@6235935` |
| Backfills | 8a520b3 / 9552c00 / c986988 indexed with real motives |

Known limitation (documented, not a bug): follow-ups whose OWN phrasing
retrieves poorly can still land in `low` before condensation quality can
save them when the small judge/generator model paraphrases instead of
copying symbols (e.g. it wrote "dampens" where corpus says "dampener");
turn-3-style symbol-bearing rewrites work.

## Phase 4 DoD status (`docs/PHASE_4_SPEC.md`)

- [x] Session continuity verified (incl. second-order anaphoric follow-up)
- [x] ≥3 real Phase 2 edits indexed as resolved_issue chunks (3 backfilled
      + 1 automatic = 4)
- [x] Similar-question test retrieves and cites the resolution
      (README chunk-count case, commit hash included)
- [x] "Start fresh" clears visible thread without deleting resolved-issue
      knowledge (verified live)
- [x] `progress/CURRENT.md` updated (this document)

## Phase 2 progress

- **Task 1 DONE (2026-08-24).** `PROJECT_ROOT` config (config.py +
  .env.example, defaults to repo root); `tools/pathsafe.py`
  `resolve_in_project()` — resolve-then-verify (symlinks collapsed before
  containment check; in-root symlinks allowed, escapes rejected with a
  message naming both paths); `tools/files.py` `read_project_file()` —
  regular-files only, 1MB cap (`MAX_READ_FILE_BYTES`), strict UTF-8;
  `POST /tools/read_file` on the service (400 outside-root/400 non-file or
  binary/404 missing/413 oversized). Verified: 15/15 stdlib-unittest cases
  (`python -m unittest discover -s tests`) + live curl checks — real file
  reads back, `../../../etc/passwd`, `/etc/passwd`, and a symlink-out
  escape all rejected loudly; no silent redirects anywhere.
- **Task 2 DONE (2026-08-24).** `tools/search.py` — grep-equivalent over
  `git ls-files --cached --others --exclude-standard` (gitignore-aware,
  includes fresh untracked files), regex with literal fallback,
  case-sensitive default, results capped (`MAX_SEARCH_RESULTS`) with honest
  truncation flag + skipped-binary/large counters, every file re-scoped
  through pathsafe before reading. `tools/explain.py` — derives search
  terms from a problem description (quoted phrases > identifier-style
  tokens > noise-filtered words), ranks files by specificity-weighted
  capped match counts (snake_case/CamelCase ×3 so chatty files full of
  generic words can't drown the real one), excerpts windows around hits,
  ONE grounded-only LLM call reusing `rag.generator._complete` (the single
  litellm site) + its verbatim-identifier grounding net, cites
  `path` lines a-b, declines honestly on zero hits without spending an LLM
  call. Endpoints `POST /tools/search`, `POST /tools/explain`.
  Verified: 30/30 unittest cases; live — search finds 18 hits across 65
  files for `resolve_in_project` with `.env` (gitignored) excluded;
  explain correctly locates `service/main.py:194-218` for a KeyError-
  parsing-the-read_file-response description and walks the actual call
  chain grounded in excerpt text (first iteration ranked ingestion scripts
  top — fixed by the specificity weighting before sign-off).
- **Task 3 DONE (2026-08-24).** `tools/edit.py` + `POST /tools/propose_edit`
  / `POST /tools/apply_edit`. Gate order: validate → resolve (root scoping)
  → target-aware clean-tree gate (an untracked TARGET gets the precise
  "not in version control" refusal; unrelated dirt gets commit-or-stash) →
  tracked-not-ignored distinction via ls-files/check-ignore → exactly-once
  find match (ambiguity refused with counts) → unified diff returned,
  NOTHING written. Apply: requires explicit `confirmed:true`, re-checks
  tracked/stale/clean at apply time, writes+stages+commits that ONE file
  (atomic, batching structurally impossible), returns the short hash;
  proposals are one-shot with a 15-min TTL. Verified: 44/44 unittest cases
  (14 edit-specific, against a real throwaway git repo); live end-to-end —
  **three real edits applied as three isolated single-file commits**
  (`8a520b3`, `9552c00`, `c986988`: README chunk-count fix, README hybrid-
  retrieval description fix, DEVELOPMENT unit-test command), plus live
  refusals for dirty-tree (409), ignored `.env` (400), missing explicit
  confirmation (400), and ambiguous match ×2 (400).

## Phase 2 DoD status (`docs/PHASE_2_SPEC.md`)

- [x] Tier 1 (read/search/explain) verified working against this project
- [x] Path-traversal attempt verified rejected, not silently redirected
      (`../../../etc/passwd`, `/etc/passwd`, symlink-out all HTTP 400)
- [x] Tier 2 refuses to edit when the git tree isn't clean (unit + live)
- [x] ≥3 real edits end-to-end (diff shown → confirmed → applied →
      committed), each isolated in its own commit
- [x] Edit targeting a git-ignored file refused with clear explanation
      (`.env` live-refused; cache-file case covered in tests)
- [x] `progress/CURRENT.md` updated (this document)
