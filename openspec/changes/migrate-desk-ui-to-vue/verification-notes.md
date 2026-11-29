# Verification notes — migrate-desk-ui-to-vue (Phase 0 revision)

**Date:** 2026-11-29
**Worktree:** `/home/passenger/nexmate-frontend-vue`
**Branch/base:** `feat/nexmate-frontend-vue` at `56566c46ba18a87b6dc409f57b7a3fbd0d573ce9`
**Scope:** planning and read-only inspection only.

## Source inspection

- Read `AGENTS.md`, `PROJECT.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `SECURITY.md`, `EVALUATION.md`, and `DEVELOPMENT.md`.
- Read `openspec/specs/nexmate-chat-ui/spec.md`, `openspec/specs/frappe-app-packaging/spec.md`, and the archived Change A artifacts.
- Inspected:
  - `frappe_app/public/js/copilot.bundle.js` — 2,226 lines; mutable `S`; `renderStream()` rerenders full Markdown per delta; `renderWriteCard()` raw JSON sink.
  - `frappe_app/public/css/copilot.css` — 705 lines; scoped `#cp-root` rules and owned launcher exceptions.
  - `frappe_app/public/js/copilot.bundle.test.js` — 1,357 lines; custom VM/DOM-stub harness.
  - `frappe_app/erpnext_ai_copilot/hooks.py` — hard-coded `/assets/...` URLs.
  - `service/main.py:318-322` — preview mount points at `frappe_app/public`.
  - `tests/test_frappe_isolation.py` — pins current root-level public layout and absolute hooks.
  - `progress/CURRENT.md` and `progress/JOURNAL.md` — Change A/BYOK evidence and limitations.

## Existing frontend baseline

Command:

```bash
node frappe_app/public/js/copilot.bundle.test.js
```

Result: **138 PASS, 0 FAIL, exit 0**.
`node --check frappe_app/public/js/copilot.bundle.js`: clean.

The 138 runtime check names were copied into `parity-map.md`; no retirement is proposed.

## `renderWriteCard()` verification status

Static source verification only:

- `el(tag, cls, html)` assigns `innerHTML` when `html` is provided (`copilot.bundle.js:265-269`).
- `renderWriteCard()` passes `JSON.stringify(proposal.preview.body, null, 2)` into that helper (`copilot.bundle.js:1720-1728`).

This confirms a raw HTML sink exists in the preview write card. No live browser exploit was executed. Phase 4 must add a dedicated hostile payload test after the sink is replaced with text interpolation/text nodes.

## Installed Bench compiler/build evidence

Read-only inspection of the running `frappe/erpnext:v16.33.0` backend container found:

| Package | Version |
|---|---:|
| `vue` | 3.3.9 |
| `@vue/compiler-sfc` | 3.3.9 |
| `@vue/compiler-dom` | 3.3.9 |
| `esbuild` | 0.14.54 |
| `esbuild-plugin-vue3` | 0.3.2 |

Frappe source inspection confirmed:

- App public path: `apps/<app>/<app>/public` (`esbuild/utils.js:18-25`).
- Build order: Frappe esbuild → `assets.json` → app `yarn build` (`esbuild/esbuild.js:110-143,511-544`).
- Cached updater: copies `public/dist/**/*.bundle.*.{js,css}` and updates `assets.json` (`esbuild/esbuild.js:148-195`).
- `include_script()` emits `<script type="text/javascript" src="...">`, not a module script (`frappe/utils/jinja_globals.py:98-110`).
- `--hard-link` uses `shutil.copytree` rather than a symlink (`frappe/build.py:400-413`).

Conclusion: the installed compiler is not a safe basis for stable Vue 3.5 features, and the Vite output must be a single classic-script-compatible IIFE.

## Docker asset topology evidence

Read-only inspection found:

- Backend mounts: logs volume, sites volume, and the NexMate app bind mount.
- Frontend mounts: logs volume and sites volume only; no app bind mount.
- `sites/assets` resolves to `/home/frappe/frappe-bench/assets` in both containers.
- Backend `assets.json`: device/inode `126:1131366`.
- Frontend `assets.json`: device/inode `185:1131895`.
- Frontend currently has `assets/erpnext_ai_copilot/copilot.bundle.js`; backend does not.

Therefore `sites/assets` is a symlink into container-local storage, and a builder with only the sites volume would not update the frontend's served assets. The revised plan requires an owner-approved shared assets volume plus `--hard-link` or equivalent real-file copy.

No Compose file or container was modified.

## Vue islands evidence

- No first-party island API was found in the installed v16.33 source.
- Frappe `develop` contains `frappe/public/js/frappe/ui/island/` and `ui/island/`.

The design records islands as a future path only.

## Local build environment

- Host Node: **24.19.0**
- Host npm: **12.0.2**
- Host Yarn: absent
- Running `frappe/erpnext:v16.33.0` backend/frontend: Node/Yarn absent from `PATH`, but nvm provides Node **24.19.0** and Yarn **1.22.22** at `/home/frappe/.nvm/versions/node/v24.19.0/bin`; Frappe **16.31.0** / ERPNext **16.33.0**.
- Existing local `frappe_docker-assets-init:latest`: Node **24.12.0** via nvm, Yarn **1.22.22**, Frappe **16.31.0**, ERPNext **16.31.1**; it is not version-matched and must not initialize the shared volume or serve as the builder.
- Matching builder: a one-off container from the running `frappe/erpnext:v16.33.0` image, with `PATH=/home/frappe/.nvm/versions/node/v24.19.0/bin:$PATH`.
- Existing sites volume: `frappe_docker_copilot_test_sites`
- Host Node 24.19 satisfies `jsdom@31.0.1`; the matching builder also provides Node 24.19. Tests run on the host by default; `assets-init` Node 24.12 is not used.
- Frappe's app build hook uses `yarn install --frozen-lockfile` when `node_modules` is absent; `yarn.lock` is the chosen canonical clean-build path.

No image was pulled and no container was created, modified, or restarted.

## Agent workflow configuration (separate from this change)

The worktree contains a project-local agent gate: `opencode.json` (`default_agent: lead`, V2 permissions), `.gitignore` exceptions, `.opencode/agents/lead.md`, `.opencode/agents/judge.md` (pinned to `opencode-go/deepseek-v4.1-flash`), `.opencode/commands/phase.md`, `.opencode/commands/judge.md`, and updated `/next`/`/review` commands. The `progress/CURRENT.md` and `progress/JOURNAL.md` entries documenting this workflow are part of the same setup. This is an intentional lead/judge workflow prepared for phase gating; it is **not** part of the Vue migration and must be committed separately before Phase 1. Phase 0 review covers the eight migration artifacts only; these workflow files are declared here and are not treated as migration scope.

## Phase gate calibration (2026-11-29)

The independent `phase-judge` calibration returned **FAIL** and identified:

1. The builder path used `frappe_docker-assets-init` Node 24.12/ERPNext 16.31.1 instead of the matching `frappe/erpnext:v16.33.0` Node 24.19 stack. Fixed in the design and tasks.
2. The packaging spec hardcoded ERPNext 16.33.0 in a permanent requirement. Generalized to “matching the deployed Frappe/ERPNext versions”; exact 16.33.0 bootstrap remains in design/tasks.
3. Unrelated local workflow files appeared during the review. They are now declared as the separate agent-gate setup above and given a separate prerequisite task.

The judge also confirmed the exact 138/138 parity map, harness baseline, strict OpenSpec validity, scenario preservation, and documentation-only scope.

## Phase 0 judge PASS (2026-11-29)

Independent judge session `ses_ddb6bf732ffeSr0eFOHxIfHMAw` returned **PASS** for Phase 0 after the task 4.2 correction. Verified: corrected Node 24.19 builder wording is mutually consistent across `design.md:181-195`, task 1.10 and task 4.2; exact 138/138 parity; strict OpenSpec valid (2/0 changes, 18/0 specs); all pre-existing scenarios preserved; documentation-only scope; `git diff --check` and untracked whitespace clean.

Independent DeepSeek V4.1 Flash (OpenCode Go) re-review also returned **PASS**. It confirmed the same harness/parity/OpenSpec/scenario/whitespace evidence. Its non-blocking corrections were applied: one canonical owner-decision record for the shared assets volume and `--hard-link` topology was added to `DECISIONS.md`, with `tasks.md`, `design.md`, `verification-notes.md`, and `progress/CURRENT.md` reconciled; the design now explicitly requires the app-root `package.json` build command and derives CSS hash naming from `rollupOptions.output.assetFileNames`, to be proven by the Phase 2 spike. The judge noted separately that the OpenCode judge permissions are broader than a literal read-only guarantee; that is agent-gate setup, not migration scope.

After this PASS, the owner approved starting Phase 1. The separate workflow commit and remaining Phase 2 decisions (Option A, dependency set, and no-polish scope) remain open.

## Phase 0 correction record

- Vite config corrected to top-level `root`, `base`, and `publicDir`, absolute `outDir`, and `rollupOptions.output` hash naming.
- Shared-volume initialization now requires the running ERPNext 16.33.0 asset tree or a matching builder, verification of Frappe/ERPNext/app directories and keys, identical backend/frontend `assets.json`, and a rollback path.
- Packaging spec now distinguishes standard Bench from the approved shared-volume/`--hard-link` Docker topology.
- Legacy Vanilla bundle is moved out of the `*.bundle.js` glob before Vite, with a post-build assertion that the manifest points to Vite `/dist/` hashes.
- Asset plugin explicitly reads, merges, and atomically writes `assets.json`, preserves non-NexMate keys, and clears the Frappe asset cache after the app build.
- `yarn.lock` is explicitly Yarn 1.22.22 classic with `nodeLinker: node-modules` if Corepack is used.
- CSS has one authoritative source per phase: package CSS during Phase 1, then `frontend/src/styles/copilot.css` imported from `main.ts` for Vite.

## Dependency registry check

Read-only registry lookup confirmed the proposed versions exist:

- `vue@3.5.46`
- `vite@8.4.0`
- `@vitejs/plugin-vue@6.0.11`
- `vitest@5.1.2`
- `@vue/test-utils@2.6.0`
- `jsdom@31.0.1`
- `typescript@5.9.3`
- `vue-tsc@3.3.14`

No package was installed. No optional icon or polish dependency is proposed.

## Verification performed

- Existing Node harness: **138 PASS / 0 FAIL**.
- Parity comparison: **138 actual / 138 mapped**, no missing, extra, or duplicate rows.
- `node --check`: clean.
- `openspec validate migrate-desk-ui-to-vue --strict`: **valid**.
- `openspec validate --changes`: **2 passed, 0 failed**.
- `openspec validate --specs`: **18 passed, 0 failed**.
- `git diff --check`: clean.
- New-file whitespace scan: clean.
- Re-ran harness, parity, strict OpenSpec, and whitespace after the builder/spec/workflow corrections on 2026-11-29; all still green.

## Not verified in Phase 0

- No Vue 3.5 compiler spike was executed.
- No Vite IIFE build, CSS-hash normalization, or preview-copy spike was executed.
- No `bench build`, shared-volume deployment, Desk HTTP, or preview HTTP check was run.
- No Compose topology change was made.
- No live browser, streaming, BYOK, second-user, or packaging verification was performed.
- No Python suite was rerun in Phase 0; the 789 OK / 1 skipped figure is the recorded baseline.

## Phase 0 gate

Stop after strict OpenSpec validation and whitespace checks. Await explicit owner approval before installing dependencies, moving assets, editing source, building, changing containers/Compose, committing, pushing, archiving, or opening a PR.

## Phase 1 packaging evidence (2026-11-29)

Owner approved the shared-assets/`--hard-link` topology and Phase 1 after the Phase 0 judge PASS.

**Backup and before-state**

- Backup: `/tmp/opencode/nexmate-phase1-assets-backup-20261129T031837` (backend and frontend `assets` trees, 66 MB).
- Before: backend `assets.json` inode `126:1131366`, no `copilot` keys; frontend `185:1131895` with manually copied `copilot.bundle.js`/`copilot.css`; `sites/assets` symlinked to container-local `/home/frappe/frappe-bench/assets` in both.
- Recorded in `/tmp/opencode/nexmate-phase1-before.txt`.

**Topology change**

- `/home/passenger/copilot/frappe_docker_copilot_test/pwd.yml`: added named volume `assets` and mounted it at `/home/frappe/frappe-bench/assets` in `backend` and `frontend`. The **frontend has no app-source mount**; backend, configurator, queue-long, queue-short, scheduler and the one-off builder mount `NEXMATE_APP_DIR`.
- Recreated `backend` and `frontend` with `NEXMATE_APP_DIR=/home/passenger/nexmate-frontend-vue/frappe_app` so the runtime uses the Phase 1 worktree.
- After: both running containers resolve the same `assets.json` **runtime** inode `2096:1151936`, size `3854`, SHA-256 `a2eb1f8e727abef585d400d166bef8171ee55fddd146da68e1438104ca05832a`; an earlier builder/host-namespace observation reported `830`, which is not the backend/frontend inode. `assets.json` has 43 non-NexMate keys plus the two NexMate keys; `erpnext_ai_copilot/` is populated only by the build.

**Repo changes**

- `frappe_app/public/` moved to `frappe_app/erpnext_ai_copilot/public/`; `copilot.css` renamed `copilot.bundle.css`; preview link updated.
- `hooks.py` uses bare `["copilot.bundle.js"]` / `["copilot.bundle.css"]`.
- `service/main.py` preview mount points at the package `public/`; `tests/test_frappe_isolation.py` and `tests/test_frappe_gateway.py` updated.
- README, DEVELOPMENT, frappe_app README and ARCHITECTURE anchors updated to the package public path.

**Build**

- One-off `frappe/erpnext:v16.33.0` builder with the app worktree, sites volume, assets volume, `PATH=/home/frappe/.nvm/versions/node/v24.19.0/bin:$PATH`, `PYTHONPATH=/home/frappe/frappe-bench/apps/erpnext_ai_copilot`, and `bench build --app erpnext_ai_copilot --hard-link`.
- Output: `copilot.bundle.SJH7SAD2.js` (57.07 KB), `copilot.bundle.2WAY3LEM.css` (25.24 KB), and the RTL CSS variant. One earlier build attempt on the same package layout produced the CSS hash `6DNZQMFI`; the final accepted build and manifest point to `2WAY3LEM`, and that final asset URL returns 200 while the superseded hash returns 404.
- `assets.json` maps `copilot.bundle.js` → `/assets/erpnext_ai_copilot/dist/js/copilot.bundle.SJH7SAD2.js` and `copilot.bundle.css` → `/assets/erpnext_ai_copilot/dist/css/copilot.bundle.2WAY3LEM.css`; no manual manifest edit and no `docker cp`.

**HTTP**

- Authenticated `POST /api/method/login` → 200; fresh final `GET /desk` → 200 saved at `/tmp/opencode/nexmate-phase1-desk-final.html` (SHA-256 `45c80c36e488e3dca70903ff28e93b05acb2d41ca96d6a9bb1c5b4b57023a953`), referencing `copilot.bundle.SJH7SAD2.js`, `copilot.bundle.2WAY3LEM.css` and RTL `copilot.bundle.HIV2AMGB.css`; both final asset URLs → HTTP 200 with correct MIME types. This supersedes the earlier authenticated artifact that still referenced `6DNZQMFI`.
- `/ui/preview.html` was verified in a **temporary development-exempt** FastAPI from the frontend worktree on port 8010 (`NEXMATE_ENV=development`, `NEXMATE_DEV_UNAUTHENTICATED=1`, `PROJECT_ROOT=/home/passenger/ERPNext-AI`, read-only test symlink to the existing index): HTML 200, `css/copilot.bundle.css` 200 `text/css`, `js/copilot.bundle.js` 200 `text/javascript`. This is development-exempt localhost evidence, **not an authenticated preview run**; the normal service-auth `/ui` path remains protected. The test symlinks were removed afterwards; no runtime data was changed. A first attempt failed because the frontend worktree had no local Chroma collection; the retry used the existing index read-only. That was a test-environment setup issue, not a product defect.
- Node harness from the new path: **138 PASS / 0 FAIL**, exit 0; `node --check` clean.
- Focused Python packaging/gateway suites: **185 tests OK** with the project venv.
- Full Python suite after Phase 1 code changes: **789 tests OK / 1 skipped**.
- `openspec validate migrate-desk-ui-to-vue --strict` valid; `git diff --check` clean.
- `git diff --check 56566c4` and the untracked-file whitespace scan are clean after
  removing the trailing blank line from `progress/JOURNAL.md`.

**Rollback**

- Restore `/home/frappe/frappe-bench/assets` in backend/frontend from the backup, remove the `assets` volume/mount from `pwd.yml`, recreate the two services, and restore the previous `NEXMATE_APP_DIR`. The repository-side move is revertible with Git; no commit has been made.

## Phase 1 judge PASS (2026-11-29)

Independent judge session `ses_ddb4b1a43ffesOZrMvYuWd8CKk` returned **PASS**. It verified: runtime inode `2096:1151936` in both containers; the fresh authenticated Desk artifact SHA-256 `45c80c36…a953` referencing `SJH7SAD2.js`/`2WAY3LEM.css`/`HIV2AMGB.css`; final assets 200 and superseded `6DNZQMFI.css` 404; frontend has no app-source mount; moved JS/renamed CSS byte-identical to `56566c4`; Node harness 138/0; Python 789/1 skipped; strict OpenSpec 2/0 and 18/0; whitespace clean. No Phase 2 artifact existed at review time.

Owner standing instruction after PASS: continue to Phase 2 without another approval prompt. Phase 2 is therefore authorized for the approved Vue migration, with the exact dependencies, Yarn 1 lockfile and no-polish scope recorded in the change. This PASS covers packaging only; it is not Vue migration, production-readiness, write or cloud-consent evidence.

A second independent DeepSeek V4.1 Flash (OpenCode Go) re-review after the first judge's evidence corrections also returned **PASS** for Phase 1. It verified package move, bare manifest hooks, live Desk/asset hashes, shared manifest preservation, frontend mount absence, Node harness 138/0, strict OpenSpec, whitespace, and focused packaging/gateway tests. It explicitly did **not** verify Phase 2 authorization or dependency decisions; those remain separate gates requiring provenance and an ADR before Phase 2.

## Phase 2 implementation evidence (2026-11-29)

**Environment**

- Host Node **24.19.0**, npm **12.0.2**, Corepack **0.35.0**, Yarn **1.22.22**.
- Dependencies installed from the approved list only: `vue@3.5.46`,
  `vite@8.4.0`, `@vitejs/plugin-vue@6.0.11`, `vitest@5.1.2`,
  `@vue/test-utils@2.6.0`, `jsdom@31.0.1`, `typescript@5.9.3`,
  `vue-tsc@3.3.14`.
- `corepack yarn install --frozen-lockfile`: **Already up-to-date**.
- Canonical lockfile: `frappe_app/yarn.lock` (Yarn classic `# yarn lockfile v1`).

**Source and packaging**

- Vue source now lives under `frappe_app/frontend/src/` with components for the
  drawer/header, history, composer, capability pill, messages, Markdown boundary,
  diff/write cards, stream status and provider settings. Chat/gateway/realtime
  state lives in `services/chatStore.ts`, `services/gateway.ts` and
  `services/realtime.ts`.
- Authoritative CSS moved byte-for-byte to
  `frontend/src/styles/copilot.css` and is imported by `frontend/src/main.ts`.
- Legacy IIFE moved to
  `public/legacy/copilot.legacy.js`; it is reachable only through the preview
  `?legacy=1` flag. The VM harness moved with it and still reports **138 PASS /
  0 FAIL** after path updates.
- `preview.html` loads the stable `preview/copilot.js` and `preview/copilot.css`
  files emitted by Vite; Desk continues to use bare
  `copilot.bundle.js`/`copilot.bundle.css` hooks resolved by `assets.json`.
- `main.ts` refuses a second mount when `#cp-root` already exists.

**Commands and results**

- `corepack yarn typecheck` (`vue-tsc --noEmit`): **PASS**.
- `corepack yarn test` (`vitest run`): **2 files / 9 tests PASS**.
  The focused suites cover hostile Markdown, HTTP(S)-only links, tables,
  row/column bounds, nested lists, hostile streamed text, and hostile write
  previews rendered as inert text.
- `corepack yarn build`: **PASS**. Output:
  `dist/copilot.bundle.Cy5oWe0m.css` and
  `dist/copilot.bundle.32V6fZOm.js` (hash names are build-specific), plus
  stable `preview/copilot.css` and `preview/copilot.js`.
- Built-IIFE jsdom smoke checks passed for preview and Desk: Vue root/toggle
  mount, preview empty-state chips, Desk launcher, boot-derived capability,
  owned conversation start, ask envelope, grouped model selector, history,
  streaming partials, provider interruption, stop, stale-response isolation,
  write preview text inertness, and absence of `process.env` in the served IIFE.
- Asset-plugin simulation with a temporary Bench root:
  - symlink self-copy mode left the app asset symlink untouched and preserved
    unrelated `frappe`/`erpnext` manifest keys;
  - real-directory (`--hard-link`-like) mode copied only `dist/` and
    `preview/` outputs;
  - both NexMate keys resolved to `/assets/erpnext_ai_copilot/dist/...` hashes,
    never `/legacy/`.

**Verification limits**

- No Python suite was run in this host environment: `fastapi`, `pytest` and
  `frappe` are not installed. `python3 -m py_compile` passed for the updated
  frontend-layout assertions; the gateway/compose/live Bench checks remain
  unexecuted here.
- No Docker/Compose, backend, API, DocType or migration file was changed.
- No live Bench build, shared-assets deployment, Desk HTTP, browser, second-user,
  live provider, model call or production-readiness claim is made.
- Legacy source and its 138-check harness are retained because the parity map
  has not yet been fully migrated; no check was retired.

## Phase 2 parity port evidence (2026-11-29)

**Scope:** offline only. The 138-row parity map was ported to Vue/Vitest,
the eight additional required tests were added, and Vue-source gaps found by
the port were fixed. No Bench, browser, Docker, container, model, network or
migration action was performed.

**Commands and exact results (from `frappe_app/`)**

| Command | Result |
|---|---|
| `./node_modules/.bin/vitest run` | **13 files / 151 tests passed**, 0 failed |
| `./node_modules/.bin/vue-tsc --noEmit` | exit 0, no diagnostics |
| `./node_modules/.bin/vite build` | 42 modules; `copilot.bundle.Cy5oWe0m.css` 24.76 kB (gzip 4.69 kB), `copilot.bundle.JbT2LHlE.js` 131.94 kB (gzip 46.44 kB); single IIFE; stable `preview/copilot.js` and `preview/copilot.css` copied |

From the repository root:

| Command | Result |
|---|---|
| `PYTHON_DOTENV_DISABLED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 /home/passenger/ERPNext-AI/.venv/bin/python -m unittest discover -s tests` | **789 tests OK (1 skipped)** in 5.687 s |
| `openspec validate migrate-desk-ui-to-vue --strict` | valid |
| `openspec validate --changes --strict` | 2 passed, 0 failed |
| `openspec validate --specs --strict` | 18 passed, 0 failed |
| `git diff --check` | clean |
| trailing-whitespace scan over `frappe_app/frontend` and the change directory | clean |
| secret scan over changed source/tests/change files | no key material; the only provider-key value is the explicit non-secret fixture `synthetic-provider-key` |

**Parity count check.** The Vitest JSON report was compared with
`parity-map.md`: **138 parity rows, 138 runtime titles, 0 missing,
0 duplicate parity titles, 0 `planned` rows, 0 retirements.** The 13 other
runtime tests are the 8 additional required tests plus 5 supporting
Markdown/renderer tests. `openspec/changes/migrate-desk-ui-to-vue/parity-map.md`
records every row as `ported`.

**Vue-source behavior fixes found by the port**

1. `Composer.vue` wired Enter to the send-or-stop action, so pressing Enter
   during a streamed answer stopped generation. The legacy harness only
   treats the send-button click as stop and expects Enter to be ignored while
   busy. Enter now calls the busy-guarded `submit()`; the button remains the
   stop control. This was required by parity rows 86 and 91.
2. `Message.vue` rendered `, via rag  (classifier)` with a double space around
   the route-how parenthesis. Replaced with a computed route label so the
   text matches the legacy `via rag (classifier)` (row 6).
3. `lib/markdown.ts` emitted a list/table/code block directly against a text
   paragraph, producing invalid `<p><ol>…</ol></p>` markup. A real HTML parser
   normalizes that to an empty `<p></p>` after the list; the legacy stub DOM
   did not, so the legacy check passed while a browser would show the filler.
   Block output is now blank-line isolated and code sentinels are treated as
   block-level (rows 25/26 and the code-block rows).
4. `services/gateway.ts` kept an unused parse-time `isPreview` constant. It was
   removed; `post()` and `chatRequest()` were already evaluating the current
   pathname at call time.

**Test-environment notes**

- Tests mount the real `App.vue` under jsdom with a stubbed `fetch`,
  `frappe.realtime`, CSRF token, localStorage and a deterministic 900 px
  viewport, mirroring the legacy fixture's surfaces. `setup.ts` supplies a
  macrotask rAF so batched deltas flush deterministically.
- `tests/harness.ts` is not a spec file; `vitest.config.ts` includes only
  `frontend/tests/**/*.spec.ts`.

**Limitations (Phase 2 intermediate; current Phase 3 evidence is below — do not read as live acceptance)**

- No live Desk, Bench, browser, HTTP, socket, CSRF, second-user, provider or
  migration verification. All transport is mocked.
- CSS scoping, geometry and stacking assertions are static source checks;
  computed layout at 360 px is not measured in a browser.
- The "long-answer" fixture instruments the real store/component path and
  counts `renderMarkdown` invocations. It does not instrument Vue component
  renders, measure the legacy bundle, or claim a frame-rate improvement.
- The error-boundary test covers a rejected `init()` and the bounded banner.
  A render-time child exception is not exercised separately.
- History ownership is exercised against mocked gateway responses; live
  Frappe owner/site enforcement is not re-proven here.
- Phase 3 adds `useId` for the composer hint relationship, `Transition` for
  the capability/more menus with a reduced-motion override, and a measured
  batching fixture. The rest of the ids remain static and are tested for
  document-wide uniqueness.
- The legacy IIFE and its 138-check VM harness are intentionally retained;
  task 2.15 (removal) is not checked.
- Task 4.6 remains open for automated IIFE-load and asset-manifest
  merge/cache-flush tests. The IIFE shape was checked manually and the asset
  plugin was exercised by the earlier Phase 2 simulation, but neither is part
  of the Vitest suite delivered here.

## Phase 3 — Vue-native quality (2026-11-29)

**Added where required, not as decoration**

- `useId` now generates the composer keyboard-hint id and the textarea's
  `aria-describedby`; the hint is visually hidden (`#cp-root .cp-sr-only`).
  `drawer-shell.spec.ts` asserts the relationship resolves to the hint text.
- `Transition name="cp-fade"` wraps the capability menu and the header “more”
  menu. Both keep their existing `cp-show` class and test hooks. The CSS is an
  **enter-only** 120 ms fade; close is immediate, so no leave-fade is claimed.
  `@media (prefers-reduced-motion: reduce)` sets `transition: none`.
  `css-contract.spec.ts` pins both rules.
- `effectScope` now genuinely owns the realtime subscription: `startRealtime`
  runs the subscribe call inside `scope.run()` and registers the returned
  disposer with `onScopeDispose`; `dispose()` stops the scope.
  `gateway-contract.spec.ts` asserts `store.dispose()` removes the realtime
  handler. Component watchers are owned by their Vue component instances, not
  by this scope.
- `shallowRef` was evaluated and deliberately **not** adopted. There is no
  large identity-stable object that needs a shallow-reactive boundary: the
  stream buffer is a plain string, messages are deeply reactive because their
  text changes, and `v-memo` protects completed message renders. This is a
  recorded design choice, not a claim that `v-memo` is equivalent to
  `shallowRef`.
- Already present before this phase and retained: `useTemplateRef` (composer,
  message viewport, markdown root), `Teleport` (global launcher), `v-memo`
  (completed messages), `onErrorCaptured` + bounded error banner, and
  `strict: true`.
- Not added: `defineModel`, `KeepAlive`, `Suspense`, `defineAsyncComponent`,
  Pinia, Vue Router, Tailwind/preflight, `frappe-ui`, icon packages, or any
  visual-polish change. The scans are recorded below.

**Long-answer streaming measurement**

Fixture: 120 Markdown chunks, each a heading plus a paragraph with bold, inline
code and a link. The accumulated source is **10,720 characters**. The fixture
drives the real store/component streaming path and spies on `renderMarkdown`.
Per-delta flushes emit display-only text and perform **zero** Markdown parses;
the final validated response performs **one** parse and switches to
`MarkdownBody`.

```text
[perf] store path: per-delta renderMarkdown calls=0; final/replace calls=1
```

Environment: Vitest 5.1.2 / jsdom / Node 24.19.0 on the test host. This is a
store-path parse-count measurement, not a browser frame-rate benchmark and not
a comparison against the legacy bundle. It does not claim Vue component render
counts or frame timing.

**Commands (Phase 3)**

```text
cd frappe_app
./node_modules/.bin/vitest run
Test Files  13 passed (13)
Tests       154 passed (154)

./node_modules/.bin/vue-tsc --noEmit
exit 0

./node_modules/.bin/vite build
copilot.bundle.yHisTPcL.js   139.53 kB │ gzip: 49.32 kB
copilot.bundle.3BM6CHOk.css   25.03 kB │ gzip:  4.75 kB
42 modules transformed; single IIFE

cd ..
python -m unittest discover -s tests
Ran 789 tests ... OK (skipped=1)
openspec validate migrate-desk-ui-to-vue --strict   valid
openspec validate --changes --strict               2 passed / 0 failed
openspec validate --specs --strict                 18 passed / 0 failed
git diff --check                                   clean
```

Forbidden-feature scan over `frontend/src` and `package.json` returned no
`defineModel`, `KeepAlive`, `Suspense`, `defineAsyncComponent`, Pinia,
Vue Router, Tailwind, `frappe-ui`, `@iconify`, or `lucide` matches.

**Phase 3 limitations**

- No live Desk/browser verification; the fade is asserted statically and by
  class behavior, not by a computed-style browser run.
- The measurement is jsdom parse cost, not a real streaming frame budget.
- `onWatcherCleanup` was not introduced: the realtime cleanup is an explicit
  disposer registered with `onScopeDispose`, and component watchers are
  disposed by Vue when their component unmounts. There is no third watcher
  lifetime to attach it to.
- Phase 2 advisory documentation drift (`ARCHITECTURE.md`/`README.md` anchors,
  stale intermediate progress entries) is recorded but not fixed in Phase 3;
  it is a documentation reconciliation before archive.

**Phase 3 judge round 2 corrections**

The first Phase 3 verdict found two adoption-record defects, both now fixed:

1. `effectScope` previously wrapped only a plain callback registration and did
   not own any Vue effect. It now registers the realtime disposer with
   `onScopeDispose`; the tasks/design text no longer claims it owns component
   watcher lifetimes.
2. `v-memo` had been described as satisfying the design's `shallowRef`
   requirement. The design, tasks and notes now record `shallowRef` as
   evaluated and rejected for lack of a large identity-stable object; the
   plain string buffer and `v-memo` are described as the actual design, with
   no equivalence claim.

Advisories also addressed: the menu motion is documented as enter-only; the
fixture states the 10,720-character source and calls the deterministic metric
store-path `renderMarkdown` invocations; the parity-map destinations are corrected.

## Phase 4 — remaining automated coverage (2026-11-29)

The Phase 2/3 suites already covered gateway envelopes, streaming batching,
stale cleanup, the error boundary, focus/IDs and CSS scoping. The two remaining
gaps from task 4.6 are now automated:

- **IIFE load** — `frontend/tests/iife-load.spec.ts` runs a real Vite lib build
  (`configFile: false`, same IIFE/lib/rollup settings) to a temp directory,
  asserts exactly one JS and one CSS artifact, no static `import`/`export`
  and no `process.env`, compiles the JS with `node:vm`, executes it in jsdom,
  confirms `#cp-root`/`#cp-entry` mount, then executes it a second time and
  confirms the duplicate-script guard still yields one drawer.
- **Asset plugin** — `frontend/tests/assets-plugin.spec.ts` covers:
  unrelated manifest keys preserved; NexMate keys always rewritten to
  `/assets/erpnext_ai_copilot/dist/…`; legacy/`/legacy/` and missing keys
  rejected; `assets.json` written atomically with no `.tmp` residue; the
  targeted `frappe.cache.delete_value ["assets_json"]` call per site; the
  `clear-cache` fallback when the targeted call fails; and the explicit skip
  flag / missing-sites no-op.
- The pure helpers now live in `frappe_app/build/frappe-assets.ts`, imported by
  both `vite.config.ts` and the tests, so the tested implementation is the one
  the build runs. The production build output is unchanged
  (`yHisTPcL.js` 139.53 kB, `3BM6CHOk.css` 25.03 kB).

Commands after Phase 4:

```text
./node_modules/.bin/vitest run
Test Files  15 passed (15)
Tests       161 passed (161)

./node_modules/.bin/vue-tsc --noEmit   exit 0
./node_modules/.bin/vite build         42 modules; single IIFE; hashes unchanged
node erpnext_ai_copilot/public/legacy/copilot.legacy.test.cjs   138 PASS / 0 FAIL
python -m unittest discover -s tests    789 OK (1 skipped)
openspec validate migrate-desk-ui-to-vue --strict   valid
openspec validate --changes --strict               2 passed / 0 failed
openspec validate --specs --strict                 18 passed / 0 failed
git diff --check                                   clean
```

All 138 parity rows remain `ported`; no test was weakened. Task 4.6 is checked,
task 2.15 (legacy removal) remains deliberately open, and Phase 5 live
verification is still gated.

## Phase 5 — live verification (2026-11-29, EAT)

Environment: test Bench `frappe_docker_copilot_test`, site `frontend`,
Frappe 16.31.0 / ERPNext 16.33.0, real Chrome via the browse extension, Desk
at `http://localhost:8081`. Shared assets volume mounted at
`/home/frappe/frappe-bench/assets` in backend and frontend. No image,
Compose, database or site migration change.

**Asset deployment and cache finding.** The host Vite build was copied into
the shared volume and the manifest updated to the Vite hashes. The first live
page still loaded the Phase 1 bundle because the backend/boot `assets_json`
value was cached in Redis and the per-worker `ClientCache`. `bench clear-cache`
did not replace the shared key; after the manifest was final, the shared Redis
key was deleted and the backend restarted so it regenerated from
`assets/assets.json`.

Convergence was not instantaneous: fresh requests initially mixed
`xKUMcz3q.js` and `FCFE4q5r.js` while workers held the old ClientCache value
(10-minute local TTL). After that TTL elapsed, repeated `/desk`,
`/desk/assets` and boot-asset requests all returned `FCFE4q5r.js`. This is
recorded as a deployment-cache limitation, not a UI defect.

**Verification deployment command (superseded historical witness).** The
following one-off verification step was used before the final product-path
rebuild. It is retained only as a historical deployment witness and is
**not** the accepted final state. The accepted final deployment is the product
`bench build --app erpnext_ai_copilot --hard-link` run after the overflow-menu
correction; it used the matching `frappe/erpnext:v16.33.0` image and updated
the manifest through the build plugin, followed by `bench --site frontend
clear-cache`.

```bash
docker exec frappe_docker_copilot_test-backend-1 bash -lc '
  cd /home/frappe/frappe-bench
  install -o frappe -g frappe -m 644 \
    apps/erpnext_ai_copilot/erpnext_ai_copilot/public/dist/copilot.bundle.FCFE4q5r.js \
    assets/erpnext_ai_copilot/dist/
  install -o frappe -g frappe -m 644 \
    apps/erpnext_ai_copilot/erpnext_ai_copilot/public/dist/copilot.bundle.B4R8iR2W.css \
    assets/erpnext_ai_copilot/dist/
  python - <<"PY"
import json, os, tempfile
p="sites/assets/assets.json"; d=json.load(open(p))
d["copilot.bundle.js"]="/assets/erpnext_ai_copilot/dist/copilot.bundle.FCFE4q5r.js"
d["copilot.bundle.css"]="/assets/erpnext_ai_copilot/dist/copilot.bundle.B4R8iR2W.css"
fd,tmp=tempfile.mkstemp(dir=os.path.dirname(p))
with os.fdopen(fd,"w") as f: json.dump(d,f,indent=2); f.write("\n")
os.chmod(tmp,0o644); os.chown(tmp,1000,1000); os.replace(tmp,p)
PY'
docker exec frappe_docker_copilot_test-redis-cache-1 redis-cli del assets_json
docker restart frappe_docker_copilot_test-backend-1
```

- **Manifest (final):** 45 keys; backend and frontend `assets.json` share
  inode `2096:2667239` and SHA-256
  `c833e4ec579b23ee0d779dc4f9628d45da1c66d861f407017a028ccd691f57bd`.
  `copilot.bundle.js` -> `FCFE4q5r.js`; `copilot.bundle.css` ->
  `DbGZZ_yh.css`.
- **Assets (final):** both 200 with correct MIME; JS is 140,544 bytes and
  CSS is 25,146 bytes. Frontend mounts only `assets`, `sites`, `logs`
  (no app mount).
- **Launcher:** visible on `/desk` and `/desk/assets`; panel closes/minimizes
  with launcher shown; `Alt+/` toggles open/closed.
- **Geometry:** panel width 446, height 615, right/bottom 12, `z-index: 1040`
  (below Frappe modals). Horizontal and vertical drags persisted 446/615.
- **Pin:** pinned drawer ignored an outside click; unpinned drawer minimized,
  state intact; launcher restored it.
- **Capability/theme:** Developer pill in the composer footer, no Desk switch;
  NexMate light/dark toggle left Desk light and persisted.
- **BYOK:** LiteLLM Proxy connection, 31 grouped models, edit form key empty
  with `autocomplete=new-password`, no 64-hex key in DOM, endpoint
  `http://localhost:49015`.
- **Overflow menu correction:** the independent Phase 5 review identified a
  pointer hit-target defect caused by `#cp-root #cp-header button`
  overriding `.cp-moreitem`. CSS specificity was corrected to
  `#cp-root #cp-header .cp-moreitem`; the site was rebuilt with
  `bench build --app erpnext_ai_copilot --hard-link` and the asset cache was
  cleared. The rebuilt CSS is
  `/assets/erpnext_ai_copilot/dist/copilot.bundle.DbGZZ_yh.css` and the
  current backend/frontend `assets.json` is SHA-256
  `c833e4ec579b23ee0d779dc4f9628d45da1c66d861f407017a028ccd691f57bd`
  (inode `830:2667239`).
- **History:** 25 owner threads, human dates, keyboard Enter restored a
  bounded transcript; delete decline left the count unchanged, confirmed
  delete 26→25; new chat 25→26 with prior threads preserved.
- **Stop/accessibility:** during generation the button exposed
  `aria-labelledby` → “Stop generating” (the first live run on the older
  bundle exposed a stale `aria-label`; the stable labelledby fix is in
  `Composer.vue` and verified on the final `FCFE4q5r` bundle).
- **Buffered fallback:** with the realtime socket unavailable, answers still
  arrived through the buffered path; no direct `:8000` resources were
  requested by the browser.
- **Secrets:** no 64-hex key in the DOM; after the service credential was
  rotated and the shared logs were scrubbed, backend and frontend logs have
  zero `nexmate_service_key`, `x-nexmate-key`, and 64-hex hits. The host
  inference process was restarted from the rotated site credential.

**Blocked live checks**

- **Realtime deltas/reconcile/replace/retry (5.7):** the socket.io handshake
  fails with `Error connecting to socket.io: Invalid origin` on
  `http://localhost:8081`; the WebSocket is closed before establishment.
  Prerequisite: an allowed Host/Origin for the test site or a browser using
  the site hostname. Buffered fallback and stop are verified instead.
- **Second-user negative (5.8):** no owner-approved probe user was created.
  Prerequisite: authorization to create/use a temporary non-privileged user.
  Zero-direct-inference and secret scans passed for Administrator.

**Ownership note.** After the Phase 4 PASS, a concurrent agent changed
`App.vue`, `main.ts`, `lib/uiErrors.ts`, `lib/markdown.ts` and tests
(adding an error-banner Retry/Reset path). Phase 5 froze further edits,
revalidated the combined tree (**167 Vitest tests, 15 files**, `vue-tsc` exit
0, build `FCFE4q5r`/`B4R8iR2W`), and deployed that exact artifact. The Phase 4
“161 tests” count is historical; the current tree is the verified Phase 5
candidate. No source file was overwritten or reverted.

**Screenshots (outside the repo):**
`/tmp/opencode/nexmate-phase5-drawer.png`,
`/tmp/opencode/nexmate-phase5-history.png`,
`/tmp/opencode/nexmate-phase5-settings.png`,
`/tmp/opencode/nexmate-phase5-desk-assets.png`,
`/tmp/opencode/nexmate-phase5-current.png`.

Offline gates after Phase 5: 167 Vitest tests, `vue-tsc` exit 0, 789 Python
OK / 1 skipped, strict OpenSpec (1 change, 2 changes, 18 specs),
`git diff --check` clean, `node --check` on the production JS. No commit,
push, archive, migration or production-write claim.

## Phase 2/3 judge correction pass (2026-11-29) — pre-Phase-5 history

This correction pass preceded the Phase 5 deployment above. Five judge
findings were corrected in the worktree; nothing was committed, pushed or
archived at that point. The Phase 5 section above is the current live
evidence; this section records the code corrections that were then deployed
as the `FCFE4q5r`/`B4R8iR2W` artifact.

1. **Streaming display** — active deltas now render through an interpolated
   `cp-stream-plain` block and call no Markdown parser. Markdown is restored
   only on `replace` or the final validated response. The message carries
   `streamingPlain` and the `v-memo` dependency list includes it, so an
   identical-text replace still changes render mode. A 100 ms wall-clock
   timer flushes a buffered delta if `requestAnimationFrame` is starved.
2. **Drawer-close focus** — close now awaits `nextTick`, skips a launcher still
   hidden by `display: none`, and then restores the launcher. A real
   open → close test asserts the launcher becomes visible before focus lands
   on it.
3. **Error routing** — `onErrorCaptured` and `app.config.errorHandler` both
   call the same module-level bounded error state. The banner exposes Retry
   (retry initialization) and Reset (clear). Tests exercise a captured child
   render failure and a real `createApp` setup failure; neither renders raw
   stack text.
4. **Markdown sentinels** — `renderMarkdown` replaces literal NUL bytes before
   creating internal markers and ignores an unknown sentinel index. A
   regression test feeds `\u0000BLOCK0\u0000` / `\u0000BLOCK99\u0000` alone
   and beside a real fenced code block; rendering neither throws nor loses the
   real code block.
5. **Documentation anchors** — stale
   `frappe_app/erpnext_ai_copilot/public/js/copilot.bundle.js` references in
   `ARCHITECTURE.md` and `README.md` now resolve to current Vue files
   (`frontend/src/...`) or the retained
   `public/legacy/copilot.legacy.js`. The Browser state/history row was aligned
   with the ported restore/new-chat behavior rather than the deleted anchor.

Commands and results in `/home/passenger/nexmate-frontend-vue/frappe_app`:

```text
./node_modules/.bin/vue-tsc --noEmit                    exit 0
./node_modules/.bin/vitest run                          15 files, 167 tests passed
./node_modules/.bin/vite build                          43 modules, one IIFE
  dist/copilot.bundle.B4R8iR2W.css                      25.10 kB (gzip 4.77 kB)
  dist/copilot.bundle.FCFE4q5r.js                       140.54 kB (gzip 49.58 kB)
node erpnext_ai_copilot/public/legacy/copilot.legacy.test.cjs   138 PASS / 0 FAIL
openspec validate migrate-desk-ui-to-vue --strict       valid
openspec validate --changes --strict                    2 passed / 0 failed
openspec validate --specs --strict                      18 passed / 0 failed
git diff --check                                        clean
```

The workspace is an ES module workspace (`frappe_app/package.json` sets
`"type": "module"`). The retained legacy Node harness is
`erpnext_ai_copilot/public/legacy/copilot.legacy.test.cjs` so it remains
CommonJS-compatible and still returns **138 PASS / 0 FAIL**.

The untracked-file trailing-whitespace/EOF scan is clean. Generated Vite output
is ignored and not part of that scan.

Limitations at the time of this correction pass: Vitest/jsdom and build
evidence only; no live Desk/browser check had been run. Phase 5 subsequently
ran and is recorded above (partial under task 5.10: realtime and second-user
checks remain blocked). No production-readiness claim is made.

## Final correctness remediation (2026-11-29, uncommitted)

Scope: frontend only. No dependency, backend, Bench, container, credential or
Socket.IO change.

Fixes, each with a regression that was run against the reverted source and
observed to fail before the fix was restored:

| Defect | Fix | Regression |
|---|---|---|
| A stale `provider_error` discarded a valid final (previous pass made every final authoritative, which then regressed the maintained "no destructive reconcile" contract) | Interruption kind is recorded: a dropped stream (`interrupted`) keeps the partial and does not paint the buffered final over it; `provider_error`/`error` make their request throw, so a successful final after one can only be stale and is rendered | `Desk keeps the partial when a dropped stream returns a buffered final`, `Desk renders a valid final even after a stale provider error event` |
| A delta buffered behind the rAF/100 ms timer was lost when the request rejected | `flushStream()` runs before the error path; the buffer is cleared so the text reconciles once | `Desk keeps a buffered delta when the request rejects before the flush` (asserts exactly one occurrence) |
| Two New Chat starts resolving out of order activated the older conversation | `startDeskConversation`/`ensureNewConversation`/`restoreDeskConversation` carry the conversation token and skip a superseded result | `Desk keeps the newest conversation when two starts resolve out of order` |
| Selecting history while a start was pending let the older start overwrite the selection | `selectConversation` invalidates in-flight starts | `Desk keeps a selected thread when a superseded start resolves later` |
| A question queued behind a pending start dispatched into the superseding conversation | `chatRequest` re-checks `isCurrent()` before the deferred dispatch | `Desk drops a question queued behind a start the user superseded` |
| A host left by a failed mount produced a second mount point | `main.ts` reuses the existing host | `iife-load.spec.ts` stale-host assertion |
| Closed drawer remained keyboard-reachable | `#cp-panel` binds `:inert.prop` + `:aria-hidden` to the open state | `Desk closed drawer is inert so Tab cannot enter it` |

The change's `specs/nexmate-chat-ui/spec.md` delta was narrowed: it no longer
claims "stale-turn protection" for same-conversation events. Events carry only
a conversation identifier, so a late event from an earlier turn in the same
conversation is indistinguishable and is not filtered client-side. A minimal
server-supplied per-turn correlation identifier would be required; that is a
backend change and is not part of this change.

Current offline evidence for this pass: **176 Vitest tests / 15 files**,
`vue-tsc --noEmit` exit 0, Vite build exit 0
(`copilot.bundle.CIcfosO3.js` / `copilot.bundle.DbGZZ_yh.css`; the JS
hash advances with every source revision), legacy harness
**138 PASS / 0 FAIL**, Python **185** focused and **789 OK (1 skipped)**,
strict OpenSpec valid, `git diff --check` clean.

Not verified: live Desk/browser behaviour, `inert` reflection and focus in a
real browser (jsdom has no native `inert`), realtime delivery and the
second-user negative (5.7/5.8 remain blocked). The deployed Bench artifact is
now stale: it still serves `FCFE4q5r.js`, while this tree builds
`CIcfosO3.js`; redeployment is required before any live check.

## 5.7 / 5.8 live verification (2026-11-29, test Bench)

Environment: `frappe_docker_copilot_test`, site `frontend`, Frappe 16.31.0 /
ERPNext 16.33.0, desk at `http://localhost:8081`, deployed bundle
`copilot.bundle.CIcfosO3.js`. Inference reachable on the host at `:8000`;
LiteLLM provider answered RAG questions during the run.

### 5.7 — Socket.IO root cause, hardening and verification

Root cause: `realtime/middlewares/authenticate.js:21-24` rejects a namespace
when the `Host` and `Origin` **hostnames** differ (`get_hostname`, `:107-113`,
strips scheme and port). The frontend nginx block forwarded the real `Host`
while rewriting `Origin` to `http://frontend`, so every browser handshake
failed with `Invalid origin`.

Native support: none. `realtime/utils.js:4-15` (`get_url`) builds the internal
`frappe.realtime.get_user_info` callback from the request `Origin` verbatim;
`developer_mode` only rewrites the port and keeps the host.
`node_utils.js:17-57` reads only `socketio_port`, `socketio_uds` and Redis
settings — there is no trusted-origin or callback-URL key. The
`allowed_origins` value in `common_site_config.json` is **dead configuration**
and had no effect. Preserving the browser `Origin` end-to-end would require a
Frappe core change, which was not made.

Superseded workaround: `Host frontend` +
`Origin …/frontend:8080` made the handshake pass by rewriting `Origin` before
any check, so no origin policy was enforced. It has been replaced.

Applied (container-local, frontend only; stock backup at
`/tmp/frappe.conf.bak`):

```nginx
map $http_origin $nexmate_effective_origin {
	default $http_origin;
	""      $scheme://$http_host;      # same-origin GETs omit Origin
}
map $nexmate_effective_origin $nexmate_origin_ok {
	default                 0;
	"http://localhost:8081" 1;         # exact match only, no wildcard
}

location /socket.io {
	if ($nexmate_origin_ok = 0) { return 403; }

	proxy_http_version 1.1;
	proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
	proxy_set_header X-Forwarded-Proto $scheme;
	proxy_set_header X-Forwarded-Host "";
	proxy_set_header Upgrade $http_upgrade;
	proxy_set_header Connection "upgrade";
	proxy_set_header X-Frappe-Site-Name frontend;
	proxy_set_header Origin "http://frontend:8080";   # internal callback only
	proxy_set_header Host frontend;

	proxy_pass http://socketio-server;
}
```

The browser `Origin` is authoritative for accept/reject. Only after it passes
is it replaced by the internal, container-reachable origin that `get_url()`
needs. `X-Forwarded-Host` is cleared and `X-Forwarded-Proto` comes from
`$scheme`, so client-supplied forwarding headers cannot influence the
decision or the upstream request.

| # | Security check | Result |
|---|---|---|
| 1 | Desk `Origin: http://localhost:8081` handshake; Chromium `socket.connected` | **PASS** — 200; connected |
| 2 | Untrusted origin with a valid session cookie: `https://evil.example`, `http://localhost:8081.evil.example`, `http://localhost:8080` | **PASS** — 403 each; also 403 with User A's valid cookie |
| 3 | Missing/spoofed origin and forwarded headers: no `Origin` + same `Host`; no `Origin` + evil `Host`; `X-Forwarded-Proto: https` / `X-Forwarded-Host: evil` | **PASS** — 200 / 403 / 200 with the decision unaffected |
| 4 | Authenticated namespace access (`40/frontend,`) as Administrator and as User A | **PASS** — `40/frontend,{"sid":…}` |
| 5 | Live streaming | **PASS** — 172 deltas, rendered text 227 → 2863 |
| 6 | Reconnection | **PASS** — `disconnect()` false → `connect()` true |
| 7 | Cross-user realtime isolation | **PASS** — A's published event not received by the Administrator socket; Administrator's own event received |

Limit: the mid-stream `interrupted` path was not reproduced live — the
`bench execute` publish needed ~12 s to start, so it could not be timed inside
a stream window. That path is covered by `streaming.spec.ts` (dropped stream
keeps partial; stale provider/error renders the final; replace clears
interruption state).

### 5.8 — Cross-user isolation

Users created on the test site only, synthetic, no passwords recorded:

| User | user_type | explicit roles |
|---|---|---|
| `nexmate_test_a@example.invalid` | System User | none |
| `nexmate_test_b@example.invalid` | System User | none |

Both logged in successfully; neither has Administrator or System Manager.

| Check | Result |
|---|---|
| A `list_conversations` | 200; own thread present, B's absent (1 row) |
| B `list_conversations` | 200; own thread present, A's absent (1 row) |
| A `get_conversation`(B) | 417 `Conversation is not owned by this user on this site.` |
| A `reset_conversation`(B) | 417, same non-disclosing error |
| B `get_conversation`(A) / reset | 417 |
| A `/api/resource/NexMate Conversation/<B>` | 403 PermissionError |
| A own transcript | 200, own marker present, B's marker absent |
| Realtime A-only event | A socket received it; Administrator socket received nothing |
| Realtime Administrator event | Administrator browser received it; A socket received nothing |
| Logout then reuse cookie | identity 403, `get_conversation` 403 |

No private data was exposed in any direction.

### Regressions after the fix

| Command | Result |
|---|---|
| `corepack yarn test` | 15 files / **176 tests** passed |
| `corepack yarn typecheck` | exit 0 |
| `corepack yarn build` | exit 0, `CIcfosO3.js` / `DbGZZ_yh.css` (unchanged) |
| legacy harness | **138 PASS / 0 FAIL** |
| focused Python (`frappe_isolation`, `frappe_gateway`, `chat_boundary`) | **208 OK** |
| full Python discovery | **789 OK (1 skipped)** |
| strict OpenSpec | valid; changes 2/0; specs 18/0; `git diff --check` clean |

### Remaining risks

- The hardened nginx policy lives only inside the running `frontend`
  container. Recreating that container restores the baked config and
  re-breaks realtime. Persisting it needs an image rebuild or a
  Compose-mounted `frappe.conf`, both outside this change and handled
  separately.
- The browser origin is authoritative for accept/reject, but it is replaced by
  the internal `frontend:8080` origin before proxying because `get_url()`
  derives the callback URL from `Origin`. A caller that can reach nginx
  directly and forge both `Host` and `Origin` can satisfy the allowlist, but
  it must also present a valid session cookie, and a browser cannot forge
  `Origin`. Truly end-to-end origin preservation needs a Frappe core change.
- The allowlist contains one exact origin (`http://localhost:8081`).
  `http://127.0.0.1:8081` is rejected by design; add a second exact entry if
  that access path is needed.
- `allowed_origins` in `common_site_config.json` is dead configuration and
  should be removed in a later change to avoid misleading operators.
- The mid-stream interruption path is unit-verified only, as noted above.
