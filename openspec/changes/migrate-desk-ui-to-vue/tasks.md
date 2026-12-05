# Tasks — migrate-desk-ui-to-vue

## 0. Phase 0 — corrected proposal and owner gate

- [x] 0.1 Verify worktree/branch/base commit and read the required authority, UI, packaging, implementation, and progress files.
- [x] 0.2 Run the existing Node harness and record the exact 138-check baseline.
- [x] 0.3 Inspect the installed Bench Vue/compiler/esbuild versions and asset lookup/order.
- [x] 0.4 Inspect local Node/npm/Yarn, Docker images, sites/assets symlink behavior, and container asset inodes.
- [x] 0.5 Verify the `renderWriteCard()` raw `innerHTML` sink by source inspection; do not claim a live exploit test.
- [x] 0.6 Create proposal, design, phased tasks, observable spec deltas, and the exact 138-row parity map.
- [x] 0.7 Revise Phase 0 for the shared assets volume, classic-script IIFE build, preview/self-copy handling, permanent spec scope, and consistent source layout.
- [x] 0.8 Correct the Vite config shape, shared-volume initialization/rollback, Docker packaging scenario, legacy-bundle masking, `assets.json` merge/cache semantics, Yarn 1 lockfile, and CSS source of truth.
- [x] 0.9 Run `openspec validate migrate-desk-ui-to-vue --strict`, `git diff --check`, and new-file whitespace checks; record results in `verification-notes.md`.
- [x] 0.10 Record the independent judge **PASS** for Phase 0 (DeepSeek V4.1 Flash, OpenCode Go): 138/138 parity, strict OpenSpec valid, all pre-existing scenarios preserved, documentation-only scope, and a P2 approval-provenance correction plus P3 build-obligation clarifications.
- [x] 0.11 Separate the project-local agent workflow files (`opencode.json`, `.gitignore`, `.opencode/agents/lead.md`, `.opencode/agents/judge.md`, `.opencode/commands/phase.md`, `.opencode/commands/judge.md`, the updated `/next`/`/review` commands, and the workflow entries in `progress/CURRENT.md`/`progress/JOURNAL.md`) from the Vue migration change; commit them separately before Phase 1, with owner approval. Completed as `d5f199b` before Phase 1.
- [x] 0.12 Obtain explicit owner approval for Option A, the core dependencies plus Yarn 1 `yarn.lock`, the shared assets volume/`--hard-link` topology, and the no-polish scope.
      - 2026-11-29: owner approved the shared assets volume/`--hard-link` topology and Phase 1. After the Phase 1 judge PASS, the owner’s standing instruction is to continue on PASS without another approval prompt; Phase 2 Option A, the listed core dependencies/Yarn 1 lockfile and the no-polish scope are therefore authorized for implementation.
- [x] 0.13 **STOP.** Do not install packages, move assets, edit source, build, migrate, commit, push, archive, or open a PR before approval.
      - 2026-11-29: superseded by the 0.12 owner authorization and the completed
        Phase 1/2 implementation; no pre-approval stop remains.

## 1. Phase 1 — packaging fix only, zero UI behavior changes

- [x] 1.1 Record before-state `assets.json`, app asset paths, hook values, assets symlink/inode evidence, and Desk/preview HTTP status.
- [x] 1.2 Back up the current backend and frontend `assets` trees and document the shared-volume rollback path.
- [x] 1.3 Populate the new shared assets volume from the running ERPNext 16.33.0 backend or a matching Frappe 16.31.0 / ERPNext 16.33.0 builder; do not initialize it from `frappe_docker-assets-init:latest` (ERPNext 16.31.1).
- [x] 1.4 Verify the shared tree contains `assets.json` plus `frappe` and `erpnext`, and that Frappe/ERPNext keys remain present; ensure an empty `erpnext_ai_copilot/` directory exists without copying stale frontend app assets.
- [x] 1.5 Mount the shared volume in backend, frontend, and builder; verify backend/frontend resolve the same `assets.json` inode and identical content.
- [x] 1.6 Move `frappe_app/public/` to `frappe_app/erpnext_ai_copilot/public/` with no content changes.
- [x] 1.7 Rename `copilot.css` to `copilot.bundle.css` with byte-identical content, update the preview link, and change `hooks.py` to bare native asset names.
- [x] 1.8 Update the one-line FastAPI preview mount and `tests/test_frappe_isolation.py` layout/hook assertions.
- [x] 1.9 Update README/DEVELOPMENT/frappe_app README packaging, shared-volume initialization, and rollback instructions.
- [x] 1.10 Run the approved one-off build from the matching `frappe/erpnext:v16.33.0` image with `PATH=/home/frappe/.nvm/versions/node/v24.19.0/bin:$PATH` and `bench build --app erpnext_ai_copilot --hard-link`; do not use `frappe_docker-assets-init` (ERPNext 16.31.1). Prove hashed assets and merged `assets.json` in the shared volume.
- [x] 1.11 Prove Desk and `/ui/preview.html` HTTP 200 without per-build `docker cp`, without a frontend app mount, and without manual `assets.json` edits.
- [x] 1.12 Record before/after evidence and stop for review if packaging is not clean.
- [x] 1.13 Record the independent Phase 1 judge **PASS** (session `ses_ddb4b1a43ffesOZrMvYuWd8CKk`): runtime inode `2096:1151936`, final `SJH7SAD2.js`/`2WAY3LEM.css`, authenticated Desk artifact, no frontend app mount, 138 Node checks, 789 Python tests, strict OpenSpec valid.

## 2. Phase 2 — Vue 3.5 + TypeScript migration

- [x] 2.1 Install only the approved core dependencies and generate the canonical Yarn 1.22.22 classic `yarn.lock`; no package beyond the approved list was added.
- [x] 2.2 Build the Vue 3.5 single-IIFE with the exact Vite shape; `<script setup lang="ts">`, `defineProps`/`defineEmits`, `useTemplateRef`, `effectScope`, `Teleport`, `v-memo`, `onErrorCaptured`, `markRaw`, and `nextTick` all compile and load in jsdom. `useId`/`useWatcherCleanup` remain Phase 3 work.
- [x] 2.3 Add `vite.config.ts` with absolute `root`, `base: "./"`, `publicDir: false`, absolute `outDir`, `cssCodeSplit: false`, IIFE output, `inlineDynamicImports: true`, and hashed JS/CSS names.
- [x] 2.4 Implement the Frappe asset plugin: atomic `assets.json` merge/preserve, non-NexMate key preservation, symlink self-copy avoidance, real-directory copy, stable preview copies, and best-effort `assets_json` cache flush.
- [x] 2.5 Move the authoritative CSS to `frontend/src/styles/copilot.css`, import it from `frontend/src/main.ts`, and remove the package CSS source.
- [x] 2.6 Move the legacy IIFE to `public/legacy/copilot.legacy.js`, keep it behind the preview `?legacy=1` flag, and assert the manifest hooks resolve to Vite `/dist/` hashes rather than legacy paths.
      - 2026-11-29: `frappe_app/package.json` is an ES module workspace and the retained legacy Node harness is `public/legacy/copilot.legacy.test.cjs` so it remains CommonJS-compatible.
- [x] 2.7 Port the escape-first Markdown renderer and add focused Vitest security coverage for hostile markup, URL schemes, tables, list nesting and row bounds.
- [x] 2.8 Build the Vue shell under `frontend/src/` and preserve the scoped `#cp-root` token/CSS foundation.
- [x] 2.9 Port drawer geometry, launcher, resize, pin/outside-click, `Alt+/`, theme seeding, focus handoff and scroll persistence.
- [x] 2.10 Port conversations, history, Frappe gateway calls, restore/delete, and stale-response race protection.
- [x] 2.11 Port streaming/reconcile/stop/retry/provider errors with an explicit active-stream state and rAF/60 ms delta batching.
- [x] 2.12 Port the capability pill, grouped model selector, and BYOK provider settings with static imports only.
- [x] 2.13 Port diff/write cards; the write preview is text interpolation, not `innerHTML`, with a dedicated hostile-payload Vitest.
- [x] 2.14 Point Desk and preview at the Vue IIFE and guard against duplicate `#cp-root` mounts; live Bench HTTP verification remains a later gate.
- [x] 2.15 Remove the legacy IIFE and VM harness only after the parity map is complete.
      - 2026-11-29: the parity map is complete (138/138 `ported`).
      - 2026-12-05: owner-directed retirement. `public/legacy/` is deleted,
        `preview.html` loads only the Vue bundle, and the Python packaging
        tests pin the absence of the legacy directory.

Phase 2 implementation and parity evidence is recorded in
`verification-notes.md`. The legacy IIFE and 138-check harness were retained
through Phase 2 and removed on 2026-12-05 (task 2.15).

## 3. Phase 3 — Vue-native quality, no visual polish

- [x] 3.1 Add `useId`, `useTemplateRef`, `effectScope`/`onWatcherCleanup`, `Teleport`, and reduced-motion-aware `Transition` only where required.
      `useId` names the composer keyboard hint and its `aria-describedby`;
      `useTemplateRef` manages the composer, message viewport and markdown
      root; `effectScope` runs the realtime subscription and registers its
      disposer with `onScopeDispose`; `Teleport` mounts the global launcher;
      `Transition` wraps the capability and more menus with a reduced-motion
      override. `onWatcherCleanup` was not needed: the realtime cleanup is an
      explicit disposer owned by the scope, and component watchers are already
      disposed by Vue when their component unmounts.
- [x] 3.2 Add `v-memo`/`shallowRef`, `onErrorCaptured`, bounded error UI, and strict TypeScript checks.
      Completed messages use `v-memo`. `shallowRef` was evaluated and
      deliberately not adopted: no large identity-stable object needs a
      shallow boundary, the stream buffer is a plain string, and using a
      shallow ref only for a primitive would be adoption theater. This is an
      explicit design choice, not an equivalence claim. `onErrorCaptured`
      renders the bounded banner; `tsconfig.json` has `strict: true` and
      `vue-tsc --noEmit` is clean.
- [x] 3.3 Measure long-answer streaming before/after batching and record the fixture and result.
      - 2026-11-29: measured through the real store/component streaming path;
        120 deltas produce 0 `renderMarkdown` calls, and the final response
        produces 1. No frame-rate claim.
- [x] 3.4 Confirm no `defineModel`, `KeepAlive`, `Suspense`, `defineAsyncComponent`, visual polish, or icon dependency was added without a concrete requirement.
- [x] 3.5 Confirm no Pinia, Vue Router, Tailwind/preflight, or wholesale `frappe-ui` was introduced.

## 4. Phase 4 — tests and parity

- [x] 4.1 Add `frontend/tests/setup.ts` for Frappe, fetch, realtime, storage, `matchMedia`, and `ResizeObserver`.
- [x] 4.2 Run frontend tests on host Node 24.19; do not use the retired `frappe_docker-assets-init` Node 24.12 toolchain for jsdom 31. The matching `frappe/erpnext:v16.33.0` builder provides Node 24.19.
- [x] 4.3 Port every pure helper and component behavior to Vitest + Vue Test Utils + jsdom.
- [x] 4.4 Transition all 138 `parity-map.md` rows to `ported`, `merged`, or `retired + reason`; no silent drops. (`138/138 ported`, 0 retired, 2026-11-29.)
- [x] 4.5 Add hostile Markdown/table/URL tests and the dedicated hostile write-preview test.
- [x] 4.6 Add gateway-envelope, IIFE load, asset-manifest merge, cache-flush, streaming batching, stale cleanup, error-boundary, focus/ID, and CSS-scope tests.
      - 2026-11-29: all suites exist. `iife-load.spec.ts` runs a real Vite
        lib build to a temp directory, asserts one classic IIFE JS + one CSS,
        compiles it, executes it in jsdom, and proves the duplicate-script
        guard mounts one drawer. `assets-plugin.spec.ts` covers unrelated-key
        preservation, legacy/`/dist/` assertions, atomic `assets.json`, and
        targeted/fallback/skipped cache flush. The helpers were extracted to
        `build/frappe-assets.ts` so both the build and the tests use one
        implementation.
- [x] 4.7 Run `vue-tsc --noEmit`, Vitest, Python suite, strict OpenSpec validation, and whitespace checks.
- [x] 4.8 Record exact counts, failures, skips, environment, and limitations.

## 5. Phase 5 — live verification

- [x] 5.1 Verify the approved shared assets volume, one-off builder, and real-browser prerequisites; do not change images or running services without approval.
      Shared volume `frappe_docker_copilot_test_assets` mounted in backend and
      frontend; final assets deployed with product-path
      `bench build --app erpnext_ai_copilot --hard-link`; backend restarted
      only to clear the worker/boot `assets_json` cache. No image or topology
      change.
- [x] 5.2 Verify shared-volume initialization used ERPNext 16.33.0 assets, preserved Frappe/ERPNext keys, and produced identical backend/frontend `assets.json` inodes/content.
      45 manifest keys; Frappe/ERPNext keys preserved; backend and frontend
      `assets.json` share inode `2096:2667239` and SHA-256
      `c833e4ec…f57bd` after the final product-path build.
- [x] 5.3 Verify frontend asset content matches the Vite `/dist/` output, the `assets.json` keys point to Vite hashes, and no frontend app mount or per-build `docker cp` is required.
      `copilot.bundle.js` -> `FCFE4q5r.js`, `copilot.bundle.css` ->
      `DbGZZ_yh.css`; both HTTP 200 with correct MIME and byte-identical to
      the host build; frontend mounts only `assets`, `sites`, `logs`.
- [x] 5.4 Verify launcher across `/desk` and `/desk/assets`, geometry, resize, z-index, pin/outside-click, and `Alt+/`.
      Live: launcher visible on both routes; panel 446x615, right/bottom 12,
      `z-index: 1040`; horizontal/vertical drag persisted 446/615; pinned
      outside-click kept the drawer open, unpinned minimized; `Alt+/` closed
      and reopened.
- [x] 5.5 Verify capability pill, BYOK settings/keys-only-to-Frappe, grouped model selector, and theme scoping.
      Live: Developer pill with no Desk switch; LiteLLM Proxy connection with
      31 grouped models; edit form key empty, `autocomplete=new-password`,
      “Key saved — leave blank to keep”; no 64-hex key in DOM; NexMate theme
      toggled light/dark while Desk stayed light and persisted.
      - 2026-11-29: overflow-menu CSS specificity corrected so theme/settings
        rows are full-width hit targets; deployed via `bench build --app
        erpnext_ai_copilot --hard-link` and site cache cleared.
- [x] 5.6 Verify owner-only history, bounded restore, delete confirmation, and new-chat preservation.
      Live as Administrator: 25 owner threads with human dates; keyboard
      Enter restored a bounded transcript; delete declined left 25, confirmed
      delete 26→25; new chat 25→26 with prior threads preserved.
- [x] 5.7 Verify display-only deltas, final reconcile, corrective replace, stop, retry, and realtime-off fallback.
      **RESOLVED 2026-11-29, hardened.** Root cause: the Frappe realtime
      middleware rejects a namespace when the `Host` and `Origin` hostnames
      differ (`realtime/middlewares/authenticate.js:21-24`; `get_hostname` at
      `:107-113` ignores ports), and the nginx block forwarded the real `Host`
      while rewriting `Origin` to `http://frontend`. No native fix exists:
      `realtime/utils.js:4-15` (`get_url`) builds the internal
      `get_user_info` callback from `Origin` verbatim, and
      `node_utils.js:17-57` has no trusted-origin or callback-URL key. The
      `allowed_origins` value in `common_site_config.json` is dead
      configuration. The first workaround (pinning `Host` and `Origin` to
      `frontend`) was superseded because it rewrote `Origin` before any
      check. The current policy is an exact-match edge allowlist: a
      `map $http_origin` (with a same-origin `$scheme://$http_host` fallback
      for GETs that omit `Origin`) returns `403` for any other or
      derived-untrusted origin, `X-Forwarded-Host` is cleared,
      `X-Forwarded-Proto` comes from `$scheme`, and only after validation is
      `Origin` replaced by the container-reachable `http://frontend:8080` for
      the internal callback. Verified: legit origin 200; `evil.example`,
      suffix-attack and wrong-port origins 403 even with valid cookies; no
      `Origin` + same `Host` 200, + evil `Host` 403; authenticated namespace
      ack for both users; 172 streamed deltas (text 227 → 2863); disconnect/
      reconnect; cross-user event isolation. **Limitations:** configuration is
      container-local until mounted via Compose or an image rebuild (handled
      separately), the allowlist holds one exact origin
      (`http://localhost:8081`), and the mid-stream interruption path is
      covered by five Vitest regressions but not reproduced live.
- [x] 5.8 Perform the second-user negative and prove zero direct browser-to-inference traffic and no secrets in DOM/logs.
      **RESOLVED 2026-11-29.** Two non-privileged users were created on the
      test site (`nexmate_test_a@example.invalid`,
      `nexmate_test_b@example.invalid`, `user_type=System User`, no explicit
      roles, no Administrator/System Manager). Isolation verified in both
      directions: `list_conversations` returned only the caller's thread;
      `get_conversation`/`reset_conversation` on the other user's id returned
      HTTP 417 with a non-disclosing ownership error and no transcript;
      direct `/api/resource/NexMate Conversation/<other>` returned HTTP 403;
      each user's own transcript returned 200 with its own marker and not the
      other's. Realtime isolation: a socket authenticated as user A received
      an event published to A and the concurrently connected Administrator
      socket received nothing; an event published to A did not reach the
      Administrator browser. Logout invalidated the session (identity check
      403, `get_conversation` 403). Zero direct browser→inference traffic and
      no credential material in the DOM were re-confirmed.
      **Limitation:** account-switch cache behavior in a single browser
      profile was not exercised; the server denies a foreign stored id, and
      the UI falls back to a new owned conversation.
- [x] 5.9 Record dated commands, environment, screenshots, and limitations in `verification-notes.md`, `progress/CURRENT.md`, and `progress/JOURNAL.md`.
- [x] 5.10 Mark any unavailable live check as blocked with the exact prerequisite; do not claim synthetic evidence as live proof.

## 6. Phase 2/3 judge correction pass (2026-11-29)

- [x] 6.1 Active streaming deltas render as plain display-only text; a `replace`
      or the final validated response renders Markdown. `streamingPlain` is
      part of the `v-memo` dependency list so a same-text replace still
      switches formats.
- [x] 6.2 Delta flushing keeps the single-rAF batch and adds a 100 ms
      wall-clock fallback so a starved/backgrounded rAF cannot strand the
      visible stream.
- [x] 6.3 Drawer-close focus restoration waits for `nextTick` and skips a
      launcher whose display is still `none`; a close-path focus test covers
      the launcher visibility/restoration order.
- [x] 6.4 `onErrorCaptured` and `app.config.errorHandler` publish into one
      bounded error UI with Retry/Reset actions; both routes have direct
      tests, including no raw stack text.
- [x] 6.5 `renderMarkdown` neutralizes literal NUL bytes and guards the code
      sentinel lookup, so user text such as `\u0000BLOCK<n>\u0000` cannot
      collide with internal placeholders or throw. A regression test covers
      plain text and text mixed with a real code block.
- [x] 6.6 `ARCHITECTURE.md` and `README.md` anchors now point at current Vue
      frontend files or the retained legacy bundle instead of the deleted
      package `public/js` path.
- [x] 6.7 Re-run verification: `vue-tsc --noEmit` exit 0; Vitest 15 files /
      167 tests passed; Vite build 43 modules / one IIFE; retained legacy
      harness 138 PASS / 0 FAIL; strict OpenSpec changes 2/0 and specs 18/0;
      `git diff --check` and untracked-file whitespace clean.
- [x] 6.8 Final correctness remediation (2026-11-29): interruption-kind
      handling preserves the maintained "no destructive reconcile" contract
      while a stale `provider_error` no longer discards a valid final;
      buffered delta flushed before the error path; conversation-token guards
      on start/selection/deferred dispatch; mount host reused; closed drawer
      inert. Vitest **176 tests / 15 files**, typecheck exit 0, build exit 0,
      legacy 138/0, Python 789 OK (1 skipped), strict OpenSpec valid.
      Same-conversation stale deltas are documented as unfilterable without
      server per-turn correlation.
