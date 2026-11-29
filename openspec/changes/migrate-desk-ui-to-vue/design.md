# Design — migrate-desk-ui-to-vue

## Phase 0 revision status

Planning only. This revision incorporates the owner review of the Docker asset topology, classic-script constraint, single-file output requirement, permanent-spec scope, and source-layout consistency. No packages are installed, no source/assets are moved, no build is run, and no runtime behavior is claimed.

## A. Framework decision record

### Decision

Use **Vue 3.5 stable**, Composition API, `<script setup lang="ts">`, and Single-File Components. Pin the runtime to the approved 3.5 line; do not adopt Vue 3.6 RC, Vapor, or other unstable APIs.

### Why Vue for NexMate

- **Frappe v16 fit:** Frappe already documents Vue Desk pages and ships `esbuild-plugin-vue3`; Vue is the closest host-framework match.
- **Reactive Desk state:** future route/form/list context and composer pills map naturally to `ref`, `reactive`, `computed`, and scoped watchers.
- **CSS isolation:** scoped SFC styles and ordinary CSS preserve the existing `#cp-root` contract without Tailwind/preflight.
- **Build fit:** Vite provides a stable Vue 3.5 compiler path independent of Frappe's older compiler.
- **Maintenance:** SFC boundaries replace the 2,226-line IIFE with reviewable shell, composer, message, history, provider, and streaming units.

### Vue islands note

No first-party Vue Islands API was found in the installed v16.33 source. Frappe `develop` does contain Vue island code under `frappe/public/js/frappe/ui/island/` and `ui/island/`. That is a future integration path only; this change does not depend on it or implement islands.

### Alternatives rejected

- **React 19:** stronger standalone AI-chat ecosystem, but introduces a second host runtime and a custom Frappe build path for an ERP-native island.
- **Svelte 5:** excellent compiled performance, but weaker Frappe alignment and no first-class Frappe component/build integration.
- **Preact:** small and React-compatible, but compatibility caveats and a smaller ERP-specific ecosystem outweigh the size benefit.
- **Modular Vanilla/Web Components:** lowest runtime overhead, but retains manual state/event coordination and does not solve Change B+ complexity.

## B. Build decision — Vite single-IIFE production path

### Installed Bench evidence

Read-only inspection of the running `frappe/erpnext:v16.33.0` backend container found:

- `vue`: **3.3.9**
- `@vue/compiler-sfc`: **3.3.9**
- `@vue/compiler-dom`: **3.3.9**
- `esbuild`: **0.14.54**
- `esbuild-plugin-vue3`: **0.3.2**

Frappe resolves app assets from `apps/<app>/<app>/public` (`apps/frappe/esbuild/utils.js:18-25`). Its build runs esbuild first, writes `assets.json`, then runs an app-root `package.json` `build` script (`apps/frappe/esbuild/esbuild.js:110-143,511-544`). `include_script()` emits a classic `<script type="text/javascript" src="...">` tag (`frappe/utils/jinja_globals.py:98-110`).

### Compiler capability finding

The installed 3.3.9 compiler contains experimental `defineModel` and reactive-props-destructure code, but those are not stable Vue 3.5 semantics. It also predates stable 3.5 transforms/runtime APIs such as `useId`, `useTemplateRef`, and `onWatcherCleanup`.

Therefore:

- **Option A is selected:** Vite + `@vitejs/plugin-vue` performs production SFC compilation with Vue 3.5.
- **Option B is rejected:** Frappe-native esbuild would force a Vue 3.3-compatible subset and forfeit required 3.5 capabilities.
- A Phase 2 compiler spike must record support for every adopted 3.5 feature before full porting.

### Single-file IIFE decision

Frappe injects a classic script, so Vite must emit a self-contained IIFE, not ESM or chunks.

Required Vite shape:

```ts
import { defineConfig } from "vite";
import { resolve } from "node:path";

export default defineConfig({
  root: resolve(__dirname, "frontend"),
  base: "./",
  publicDir: false,
  build: {
    outDir: resolve(__dirname, "erpnext_ai_copilot/public/dist"),
    emptyOutDir: true,
    cssCodeSplit: false,
    lib: {
      entry: resolve(__dirname, "frontend/src/main.ts"),
      name: "NexMate",
      formats: ["iife"],
    },
    rollupOptions: {
      output: {
        inlineDynamicImports: true,
        entryFileNames: "copilot.bundle.[hash].js",
        assetFileNames: "copilot.bundle.[hash][extname]",
      },
    },
  },
});
```

Consequences:

- One JavaScript file and one CSS file.
- No dynamic imports or code-split chunks.
- `Suspense` and `defineAsyncComponent` are not used in this migration.
- `rollupOptions.output.assetFileNames` normalizes the CSS filename to `copilot.bundle.<hash>.css`; the Phase 2 spike must prove the exact emitted filenames.
- `base: "./"` supports both `/assets/...` and `/ui/preview.html`.
- `publicDir: false` prevents Vite from copying the Frappe public directory into its output.

### Asset registration and self-copy avoidance

A lightweight `frappeAssetsPlugin` in `vite.config.ts` will:

1. Emit hashed JS/CSS under `erpnext_ai_copilot/public/dist/`.
2. Emit stable, non-`.bundle` preview copies at:
   - `public/preview/copilot.js`
   - `public/preview/copilot.css`
3. Read the existing `sites/assets/assets.json`, merge only the NexMate keys
   `copilot.bundle.js` and `copilot.bundle.css`, preserve every non-NexMate key,
   and write the merged object atomically.
4. After the app build completes, clear Frappe's cached `assets_json` key through
   the existing Frappe Node/Redis helper. A host-only build without a Bench root
   skips both the site write and cache flush.
5. Avoid self-copy:
   - if `sites/assets/erpnext_ai_copilot` is a symlink to the package public directory, skip copying because source and destination are the same files;
   - if `--hard-link` mode has replaced the symlink with a real copied directory, copy only the newly emitted `dist` files into that shared directory.
The Phase 2 build spike must prove both symlink mode and `--hard-link` mode before the full migration.

### Docker asset topology prerequisite

Current stack evidence:

- Backend and frontend share the `sites` volume.
- `sites/assets` is a symlink to `/home/frappe/frappe-bench/assets`.
- `/home/frappe/frappe-bench/assets` is container-local and is not mounted as a shared volume.
- Backend/frontend `assets.json` inodes differ; the frontend currently has `assets/erpnext_ai_copilot/copilot.bundle.js` while the backend does not.

A one-off builder with only the sites volume would write to its own container-local assets directory. The frontend would still serve stale or missing files, and a symlinked app-assets directory would be broken in the frontend because it has no app bind mount.

Required owner-approved topology change:

- Add a shared assets volume, for example `frappe_docker_copilot_test_assets`, mounted at `/home/frappe/frappe-bench/assets` in:
  - backend;
  - frontend;
  - one-off builder.
- Mount the existing sites volume in the builder as well.
- Use `bench build --app erpnext_ai_copilot --hard-link` so the shared assets directory contains real copied files and the frontend does not need the app source mount.
- Keep the app bind mount on the backend/builder only.

This is a Docker Compose/topology change outside this worktree and requires explicit owner approval. Phase 0 does not modify Compose or containers. If the shared volume is not approved, the Docker “no docker cp” criterion must be narrowed to a normal Bench and the Docker sync step retained; that alternative does not meet the stated goal.

### Shared-volume initialization and rollback

The shared volume must not be initialized from `frappe_docker-assets-init:latest`:
that image contains ERPNext 16.31.1 assets while the running stack is ERPNext
16.33.0. A newly mounted named volume takes content from whichever container
mounts it first, so using the older image can create a mixed Desk asset tree.

Phase 1 initialization, after owner approval:

1. Back up the current backend and frontend `assets` trees.
2. Populate the new shared volume from the **running ERPNext 16.33.0 backend**
   (or a builder image matching Frappe 16.31.0 / ERPNext 16.33.0). A streamed
   archive from the running backend into a one-off helper container is
   acceptable for this one-time initialization; it is not a per-build copy
   workaround.
3. Verify the shared tree contains `assets.json` plus the `frappe` and `erpnext`
   directories and that `assets.json` still contains the Frappe/ERPNext keys.
   Ensure `erpnext_ai_copilot/` exists, creating it empty if necessary; do not
   seed it from the frontend's stale manually copied app assets.
4. Mount the shared volume in backend, frontend, and builder; verify backend and
   frontend resolve the same `assets.json` inode and identical content.
5. Only then run `bench build --app erpnext_ai_copilot --hard-link`.

Rollback: detach the shared volume, restore each container's backed-up prior
asset tree, and restart the affected services during the approved maintenance
window. Do not leave a partially initialized or mixed-version volume mounted.

### Legacy bundle isolation

Before the Phase 2 Vite build, move the Vanilla IIFE out of the `*.bundle.js`
glob to `public/legacy/copilot.legacy.js` for the temporary preview flag. The
post-build assertion must also verify that `assets.json` maps
`copilot.bundle.js` and `copilot.bundle.css` to the Vite `/dist/` hashed outputs,
not to a legacy path; otherwise the build fails instead of silently serving the
old UI.

### Limited-data build environment

Current facts:

- WSL host: Node **24.19.0**, npm **12.0.2**, Yarn absent.
- Running `frappe/erpnext:v16.33.0` backend/frontend: Node/Yarn absent from `PATH`, but nvm provides Node **24.19.0** and Yarn **1.22.22** at `/home/frappe/.nvm/versions/node/v24.19.0/bin`; Frappe **16.31.0** / ERPNext **16.33.0**.
- Existing local `frappe_docker-assets-init:latest`: Node **24.12.0** via nvm, Yarn **1.22.22**, Frappe **16.31.0**, ERPNext **16.31.1**; it is not version-matched to the running ERPNext 16.33.0 stack and must not be the builder.
- Existing sites volume: `frappe_docker_copilot_test_sites`.
- Host Node 24.19 satisfies `jsdom@31.0.1`; the matching `frappe/erpnext:v16.33.0` builder also provides Node 24.19, so the same toolchain can run tests if needed. Tests remain on the host by default; `assets-init` Node 24.12 is not used.

Recommended workflow after approval:

1. Generate `yarn.lock` with **Yarn 1.22.22 classic** and `nodeLinker: node-modules`
   if Corepack is used. It is the canonical clean-build lockfile; a bind-mounted
   `node_modules` directory is an offline fallback only.
2. Use a one-off builder from the **running `frappe/erpnext:v16.33.0` image**
   (the same Frappe 16.31.0 / ERPNext 16.33.0 stack as backend/frontend), not
   `frappe_docker-assets-init`. Activate its nvm toolchain explicitly:
   `export PATH=/home/frappe/.nvm/versions/node/v24.19.0/bin:$PATH`
3. Bind-mount the approved app worktree and shared sites/assets volumes.
4. Run `bench build --app erpnext_ai_copilot --hard-link`.
5. Verify the frontend sees the same shared assets without an app mount or `docker cp`.

## C. Packaging contract

- Move `frappe_app/public/` to `frappe_app/erpnext_ai_copilot/public/`.
- In Phase 1, rename `copilot.css` to `copilot.bundle.css` with byte-identical content; update the preview link and packaging assertions. This package CSS file is the temporary Phase 1 source of truth.
- Before the Phase 2 Vite switch, move that stylesheet byte-identically to `frontend/src/styles/copilot.css`, import it from `frontend/src/main.ts`, and remove the old package CSS source so there is only one authoritative source. Vite then emits the hashed production CSS and stable preview copy.
- Keep Vite source under `frappe_app/frontend/`; emit production files under package `public/dist/` and stable preview copies under package `public/preview/`.
- The app-root `frappe_app/package.json` must expose the build command that Frappe invokes after native esbuild, normally `"build": "vite build"`; Phase 2 must verify that command before relying on the Vite asset plugin.
- Update `hooks.py` to bare `copilot.bundle.js` / `copilot.bundle.css`.
- Update the FastAPI `/ui` preview mount and preview HTML to the package public/preview paths.
- Update `tests/test_frappe_isolation.py`, README, DEVELOPMENT, and frappe_app README.
- Prove a clean build produces hashed assets, `assets.json`, Desk HTTP 200, and `/ui/preview.html` HTTP 200 without `docker cp`.

## D. Component, state, streaming, and UI architecture

### Source layout

```text
frappe_app/
├── frontend/
│   ├── src/
│   │   ├── App.vue
│   │   ├── components/
│   │   ├── features/
│   │   ├── lib/
│   │   ├── services/
│   │   └── styles/
│   └── tests/
│       ├── setup.ts
│       └── *.spec.ts
├── erpnext_ai_copilot/
│   └── public/
│       ├── dist/       # generated hashed IIFE/CSS
│       └── preview/    # generated stable preview copies
├── package.json
├── yarn.lock
├── vite.config.ts
├── vitest.config.ts
└── tsconfig.json
```

### Component tree

```text
App.vue
DrawerShell.vue
HeaderActions.vue
HistoryPanel.vue
Composer.vue
CapabilityPill.vue
Message.vue
MarkdownBody.vue
ProviderSettings.vue
StreamStatus.vue
```

Supporting modules live under `frontend/src/`:

```text
lib/api.ts
lib/markdown.ts
lib/streaming.ts
lib/messageTypes.ts
lib/storage.ts
services/gateway.ts
services/realtime.ts
```

### State

- `createChatStore()` uses `reactive`, `ref`, and `computed`; no Pinia.
  `shallowRef` was evaluated and deliberately not adopted: the store has no
  large identity-stable object that needs a shallow-reactive boundary, and
  completed messages are protected by `v-memo` instead. Using `shallowRef`
  for a primitive buffer would be adoption theater, not a depth boundary.
- The store is accessed through the `useChatStore()` module singleton. No
  `provide`/`inject` is used: the drawer is one component tree with one store,
  and the singleton keeps the gateway/realtime services replaceable in tests.
- `effectScope` + `onScopeDispose` owns the realtime subscription disposer;
  component watchers remain owned and disposed by their Vue component
  instances, not by the store scope.
- `markRaw` wraps `AbortController` and non-reactive service handles.
- Typed message parts: `text`, `citation`, `tool_call`, `approval`, `erp_result`, `error`.
- Explicit state machine: `idle | starting | sending | streaming | interrupted | stopped | error`.

### Streaming performance

- Accumulate deltas in a plain string buffer (no reactive proxy) and copy it
  into the active streaming message on flush; only the message is reactive.
- Flush to the active streaming message on `requestAnimationFrame` or a 50–100 ms maximum interval.
- Render full Markdown only on final response or `replace`.
- Isolate active streaming text from completed messages.
- Use `v-memo` for completed message items.
- Measure a long-answer fixture before and after; do not claim a performance improvement without recorded results.

### Vue-native behavior

- Keep the drawer mounted for the Desk page lifetime; do not add `KeepAlive` without a concrete state-loss requirement.
- `Teleport` the launcher to `document.body`; keep popovers/overlays inside `#cp-root` to preserve stacking.
- Use `Transition` for drawer/menu micro-interactions with reduced-motion fallbacks.
- `useId` generates ARIA relationships; `useTemplateRef` manages input/viewport focus.
- `onErrorCaptured` and `app.config.errorHandler` render a bounded error UI without raw stack traces.
- Use static imports for `ProviderSettings`; no `Suspense`/`defineAsyncComponent` under the single-IIFE build.

### UI polish

No visual polish or new icon dependency is included in this migration. Existing code-block labels/Copy/Copied behavior and empty-state chips are preserved. Capability-menu `Esc` behavior is preserved; overflow-menu `Esc` is not added here. Any polish, including `lucide-vue-next`, requires a separate change.

### Change B seam

Document the future `deskContext` bridge in this design only. Do not create `desk/context.ts` in this change. Change B will introduce the typed store, Frappe adapter, live subscriptions, context pills, and envelope contract under separate approval.

## E. Vue capability adoption table

| Feature | Where used | Why materially better | Fallback if unsupported |
|---|---|---|---|
| `<script setup lang="ts">` | All SFCs | Concise typed component boundary | Standard Composition API `setup()` |
| `defineProps` / `defineEmits` | Child components | Typed component contracts | Runtime props/emits with TS interfaces |
| `ref` / `computed` | Chat store, selectors | Fine-grained state with controlled depth | `reactive` + explicit getters |
| `shallowRef` | Evaluated, not adopted | No large identity-stable object needs a shallow boundary; `v-memo` protects completed messages and the stream buffer is a plain string | Plain string buffer + `v-memo` |
| `watch` | Theme, scroll, focus, model refresh | Component-owned reactive side effects | Vue disposes watchers on unmount |
| `onWatcherCleanup` | Evaluated, not adopted | No watcher owns an external subscription that needs per-run cleanup; the realtime disposer belongs to `effectScope`/`onScopeDispose` | Explicit disposer in store disposal |
| `useTemplateRef` | Composer input, message viewport | Typed template refs | `ref(null)` + template ref |
| `useId` | ARIA-labelled popovers/dialogs | Stable unique IDs without globals | Module counter |
| `provide` / `inject` | Evaluated, not adopted | A single drawer tree with one store does not need injection; `useChatStore()` is the explicit singleton | Explicit prop/import |
| `effectScope` | Realtime/stream service lifetime | Leak-free cleanup | Manual dispose function |
| `Teleport` | Global launcher | Correct DOM placement | Manual mount helper |
| `Transition` | Drawer/menu motion | Declarative enter/leave | CSS classes |
| `v-memo` | Completed message list | Skip unchanged transcript renders | `computed` list |
| `onErrorCaptured` | Feature boundaries | Bounded recoverable UI | Global error handler only |
| `markRaw` | AbortController/service handles | Prevent proxy overhead | Non-reactive closure |
| `nextTick` | Scroll/focus after render | Correct post-DOM timing | `requestAnimationFrame` |

Not adopted: `defineModel`, `KeepAlive`, `Suspense`, `defineAsyncComponent`, reactive props destructure.

## F. Exact dependency list

### Core runtime

| Package | Version | Why | Replaces |
|---|---|---|---|
| `vue` | `3.5.46` | Stable Vue 3.5 runtime/compiler APIs | Vanilla state/DOM layer |

### Core build/test

| Package | Version | Why | Replaces |
|---|---|---|---|
| `vite` | `8.4.0` | Vue 3.5 single-IIFE production build and dev server | Manual bundle authoring |
| `@vitejs/plugin-vue` | `6.0.11` | Official SFC transform | Frappe 3.3 compiler for app code |
| `vitest` | `5.1.2` | Vite-native test runner | Custom VM harness runner |
| `@vue/test-utils` | `2.6.0` | Component mounting/queries | Hand-rolled DOM stub |
| `jsdom` | `31.0.1` | Standards-based DOM environment | Custom DOM implementation |
| `typescript` | `5.9.3` | Pinned, stable type system | Untyped JS |
| `vue-tsc` | `3.3.14` | SFC template/type checking | No frontend typecheck |

### Lockfiles

- `yarn.lock` is canonical because Frappe invokes `yarn install --frozen-lockfile`. Generate it with Yarn 1.22.22 classic; if Corepack is used, set `nodeLinker: node-modules`.
- `package-lock.json` may be retained only as an approved npm fallback; it does not replace `yarn.lock`.

No other package may be added without a new owner decision. In particular: no `lucide-vue-next`, Pinia, Vue Router, Tailwind, i18n, Markdown library, DOMPurify, or `frappe-ui`.

## G. Test migration plan

- Use Vitest + Vue Test Utils + jsdom on host Node 24.19.
- Add `frontend/tests/setup.ts` stubs for `frappe`, fetch, realtime, `localStorage`, `matchMedia`, and `ResizeObserver`.
- Port pure helpers first: Markdown/tables, diff rendering, date formatting, geometry clamps, stream reducer, and storage.
- Maintain `parity-map.md` with all 138 current names, destination file/test, and final `ported | merged | retired + reason` status.
- No retirement is proposed. Every row begins as `planned`; Phase 4 must transition every row to a final status.
- Add direct Markdown security tests for hostile snippets, deltas, restored turns, malformed/overbound tables, and URL schemes.
- Add a dedicated hostile write-preview test proving `renderWriteCard()` no longer inserts raw JSON as HTML.
- Add gateway tests: same-origin `api.*`, no FastAPI in Desk, exact `{ question, conversation_id }`, no browser mode/capability.
- Add geometry, static CSS scoping, streaming batching, stale-token cleanup, error-boundary, focus/ID, and reduced-motion tests.
- Keep static CSS assertions; use real Bench/browser tests for computed layout and stacking.
- Remove the old IIFE and VM harness only after the parity map is complete and green.

## H. Acceptance evidence

- `openspec validate migrate-desk-ui-to-vue --strict` passes.
- Python suite remains green: baseline 789 OK / 1 skipped.
- Frontend has at least 138 behavioral checks with zero silent retirements.
- Hostile write-preview test is green; untrusted HTML is limited to the escape-first renderer.
- `vue-tsc --noEmit`, Vitest, and whitespace checks are clean.
- A build spike proves the single IIFE loads under Frappe's classic script tag and works from both `/assets/...` and `/ui/preview.html`.
- Clean `bench build --app erpnext_ai_copilot --hard-link` produces hashed assets and `assets.json` in the shared assets volume.
- Desk and `/ui/preview.html` return HTTP 200 without `docker cp`; frontend has no app-source dependency.
- Live Desk verification covers `/desk` and `/desk/assets`, geometry/resize, z-index, launcher, pin/outside-click, `Alt+/`, capability pill, history, streaming/reconcile/stop/retry, theme scoping, BYOK, and second-user negative.
- Any blocked live item is marked blocked with the exact missing prerequisite; no synthetic test is presented as live proof.

## Owner decisions requested at revised Phase 0 gate

1. Option A — Vue 3.5 + Vite single-IIFE production build: requested.
2. Exact core dependency list and canonical `yarn.lock`: requested.
3. Shared assets volume and `--hard-link` Docker build topology: approved 2026-11-29 (ADR-2026-11-29-vue-migration-assets).
4. No visual polish or icon dependency in this migration: requested.
5. No 138-check retirement without a separate product decision: requested.
