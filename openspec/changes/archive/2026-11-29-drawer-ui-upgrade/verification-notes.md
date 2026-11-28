
# Verification notes — drawer-ui-upgrade

**Status:** implemented offline + deployed to the test Bench and verified
live in a real browser (2026-11-28). **Uncommitted by owner instruction** —
the owner does a live visual check before any commit.

## Offline

| Check | Result |
|---|---|
| Full Python suite | **789 tests OK (1 skipped, 0 failures)** — includes the BYOK regression set, unchanged and green |
| Node harness | **exit 0, 135 PASS checks** — new: floating geometry (CSS asserts insets + z 1040), clampDrawerWidth 360–560, pin default-unpinned + persisted toggle, pinned ignores outside clicks, unpinned outside-click minimizes with state intact, launcher + Alt+/ restore, header truncation rules, per-conversation scroll restore, markdown tables (well-formed inert `<table>`, hostile inert, malformed plain text) |
| `node --check` / `git diff --check` / strict openspec | clean / clean / valid (specs 16/16) |
| Stub fidelity upgrades | document listener capture + dispatchDocument, Element `contains`/`closest`, attribute escaping — these were added because the new handlers need them; no assertion was weakened |

## Deploy to the test Bench (task 11.1–11.2)

- Node v24 + yarn ARE present in the frontend/backend containers (installed
  during the BYOK session), so the product build path was attempted:
  `bench build --app erpnext_ai_copilot` ran (esbuild + translation
  compile) and `sites/assets/assets.json` retains the
  `erpnext_ai_copilot/copilot.bundle.js` + `copilot.css` entries.
- **Finding:** with the owner's `NEXMATE_APP_DIR` bind mount, the app's
  public dir sits at `apps/erpnext_ai_copilot/public` — NOT the
  conventional `apps/<app>/<app>/public` the bench asset linker expects —
  so the linker skipped the app and the clean step removed the assets dir;
  esbuild produced no output for it. A symlink
  `apps/erpnext_ai_copilot/erpnext_ai_copilot/public → .../apps/erpnext_ai_copilot/public`
  was created container-side (and in the worktree, uncommitted) but the
  linker still skipped the app. The deploy therefore used the documented
  fallback: `docker cp` of the built/committed bundle + CSS into
  `sites/assets/erpnext_ai_copilot/` and `sites/frontend/public/copilot.css`
  in the frontend container, followed by `bench --site frontend clear-cache`
  and deletion of the Redis `assets_json` keys in the cache container.
- Verified serving: bundle and CSS HTTP 200 with the new-code markers
  (`cp-pin` ×3, `renderTables` ×2, `altKey` handler).
- The root-cause finding (monorepo mount layout vs bench linker) is
  recorded for the packaging work (`model-configuration`/`frappe-app-packaging`
  follow-ups), not worked around in product code.

## Live verification (real browser, site frontend, Administrator)

| Check | Result |
|---|---|
| Floating geometry | computed `top 12px`, `border-radius 14px`, elevation; z-index 1040 |
| Pin default | unpinned (`aria-pressed false`) on first load |
| Click-outside minimize | Desk-workspace pointerdown minimizes; state preserved |
| Pin lock | pinned ignores outside clicks; unpin restores; choice persisted (`copilot.pinned`) |
| Alt+/ | toggles open/closed live |
| Capability label | "Developer" rendered at a fixed 72px truncating width (the zero-width collapse found live is fixed) |
| Bottom clipping | messages `padding-bottom: 22px`; last line clears the composer |
| Ghost actions | Regenerate/Copy borderless, hover states live |
| BYOK regression | provider settings panel, Test & Sync badges, grouped composer model selector (deepseek-v4.1-flash active), mid-stream partial + Retry all present and untouched |
| Tables | harness-verified inert rendering; live table rendering needs a table-bearing streamed answer (generation backend still unreachable — recorded blocked, not claimed) |

Screenshots captured: floating drawer open (dark), restored thread with
ghost actions. Remaining live items for the owner: visual review, plus a
table-bearing answer once generation is reachable.

No production-readiness, write or cloud-consent implication; M7 remains
closed and authoritative.

## Owner visual-check round (2026-11-28): three fixes verified live

The owner's visual check found three issues; all fixed, redeployed, and
verified in a real browser on the test Bench.

### 1. Header overlap fixed properly
- The capability dropdown is now an **icon-only** header control (shield +
  chevron; the accessible name carries "NexMate capability: Developer");
  the explainer opens from it as before.
- Theme and Model settings moved into a **⋯ overflow menu** in the header
  row; every header button has an explicit **30×30 hit target** with
  `gap: 6px` — no overlap or clipping from 360px to 560px (verified live:
  all 7 header buttons measured at exactly 30×30).
- The old `cp-compact` width-threshold logic was removed as unnecessary.

### 2. Vertical resize
- Top-edge handle (height) and top-left-corner handle (width + height),
  anchored bottom-right; height clamps 420px–(viewport − 24px) and
  persists (`copilot.height`); a window-resize listener re-clamps both.
- Harness: clampDrawerHeight 419/420/700 checks; handles present in DOM.
- Live drag verification deferred to the owner's visual check.

### 3. Persistent launcher on every route (critical fix)
- The live check confirmed the navbar-placed launcher vanished on
  `/desk/assets` (breadcrumb bar replaces the navbar). The
  navbar-placement/retry/observer logic is removed entirely; the launcher
  is now a **persistent floating button on `document.body`**
  (`bottom: 20px; right: 20px; z-index: 1039`, class `cp-launcher`),
  visible on every route whenever the drawer is closed and hidden while
  it is open. Alt+/ works everywhere. Verified live on `/desk` AND
  `/desk/assets` (screenshot shows the launcher at bottom-right on the
  Assets sub-page where the navbar is a breadcrumb bar).
- The unused `frappe_app/erpnext_ai_copilot/public` layout symlink was
  removed from the worktree (and its container counterpart).

### Deploy
- `docker cp` of the committed-then-fixed bundle/CSS into the frontend
  container's `sites/assets/erpnext_ai_copilot/` +
  `sites/frontend/public/copilot.css`; `bench clear-cache` + Redis
  assets-key clears; HTTP 200 with new-code markers (`cp-launcher`,
  `cp-more-btn`, `cp-resize-top`, `syncLauncher`).
- Offline: 789 Python tests OK (1 skipped), Node harness exit 0 (117
  checks), `node --check` clean, strict openspec valid, `git diff --check`
  clean. Harness checks updated for the new header structure and
  persistent launcher; BYOK regression suite unchanged and green.

### Remaining for the owner
- Visual re-check of all three fixes (screenshots above + live Bench).
- Live drag of the top-edge/corner resize handles.
- Table-bearing answer once generation is reachable.

## Second owner visual-check round — fixes redeployed (2026-11-28)

Owner reported two issues on the redeployed drawer; both fixed inside
Change A, harness-updated, and redeployed to the test Bench:

1. **Bottom-anchored resizing** — `#cp-root #cp-panel` now uses
   `top: auto; right: 12px; bottom: 12px; height: calc(100vh - 24px)`
   (was implicitly top-anchored). Resizing shorter keeps the drawer
   pinned to the bottom-right corner. Harness: CSS anchor + `100vh - 24px`
   height assertions; `clampDrawerHeight` unit bounds (420 / viewport−24
   with a fixed stub viewport of 900 → 876 max / NaN → null); handles
   markup + `ns-resize`/`nwse-resize` cursors; boot restore of a stored
   height (500 → 500px) and out-of-bounds clamp (99999 → 876px).
2. **Capability pill in the composer footer** — visible text label
   (`Developer` / `Employee`) + chevron, opening the truthful explainer
   upward; header keeps only pin/history/expand/new-chat/⋯/close. Pin
   SVG replaced with a clean Lucide-style pin at 2px stroke. Stale
   duplicate header-capability CSS block removed. Harness: pill lives in
   the composer (DOM parent chain), labeled from boot, header carries no
   `cp-cap`, explainer content unchanged, no switch offered in Desk.

Offline after the fixes: Node harness exit 0. Python suite untouched
(no Python files changed in this round).

### Pre-commit harness-count audit (owner-requested)

The owner asked to confirm the recorded harness drop (135 at the
three-fix round vs 121 after the header rework) was strictly from
removing obsolete header-capability assertions. **It was not.** A
name-level diff against HEAD found that besides the legitimate removals
(the obsolete header-dropdown assertion, the navbar-launcher cases
replaced by persistent-launcher cases, and the theme→⋯-menu rename), the
header rework had silently dropped **17 live checks** covering
still-authoritative archived requirements: streaming display semantics
(display-only deltas, replace-event swap, legacy reconcile,
other-conversation isolation, final reconcile), honest stop semantics
(3), mid-stream failure partial preservation + Retry recovery (3),
administrator gate-off (2), buffered fallback without realtime (1), and
per-channel hostile-markup inertness for history snippet / streamed
delta / restored turn (3). **All 17 were restored from the HEAD harness
against the current fixtures and pass unchanged** — proving the drop was
harness-only and the bundle still honors every one of those requirements.
Final harness state: **138 checks, 0 failures, exit 0**. The remaining
name diff vs HEAD contains only: quote-escape extraction artifacts of
checks present under normalized names (stale guards, slash-command
refusals, capability sync, race guards), the obsolete header-dropdown
assertion, the theme→⋯ rename, and the navbar→persistent-launcher
replacements. Every check group from the committed baseline is now
represented.

### Live verification on the test Bench (after redeploy)

- HTTP 200 with the new markers (`cp-cap-label`, `cp-pin-icon`,
  `top: auto` in the served CSS), browser assets force-refreshed via
  `fetch(url, { cache: "reload" })`.
- **(a) Bottom-anchored resize — PASSED.** With the drawer open at
  696px height (viewport 720), a live drag of the `#cp-resize-top`
  handle 200px downward produced height 496 with the bottom edge
  **unchanged at 708 (12px inset)** and the resolved top moved to 212px
  (`cssBottom: 12px`, `cssTop` resolves from `top: auto`); the height
  persisted to `copilot.height` = 496. Screenshot shows the shortened
  drawer pinned to the bottom-right corner with the Desk page visible
  above it — the pre-fix behavior (growing downward off-screen) is gone.
- **(b) Capability pill legible in the composer — PASSED.** The composer
  footer renders the visible text pill `Developer ▾` (boot-labeled,
  `#cp-cap-label` = "Developer") beside the grouped model selector; the
  header carries no capability control. Screenshot captured.
- Explainer opens **upward** from the pill (`cp-capmenu` bottom-anchored
  above the pill): "Your capability: Developer … Assigned by your
  Frappe roles … never widens your ERPNext permissions" — truthful
  content unchanged, no Desk-side switch offered.
- Screenshots saved under the session artifacts directory
  (`C:/Users/Admin/.zcode/cli/artifacts/sess_a5658d4f-…png`,
  three captures: open drawer with pill, shortened drawer bottom-anchored,
  upward explainer).
- Note: the harness's fixed-position elements need programmatic clicks in
  the automation browser; the drawer's own live behavior (open, resize,
  persistence) used real pointer drags via the coordinate path.

**Stopped here for the owner's confirmation before committing.**
