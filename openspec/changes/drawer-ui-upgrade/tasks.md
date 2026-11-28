# Tasks — drawer-ui-upgrade

**Scope guardrails (owner-directed).** Frontend UI/CSS/harness/spec only:
no Python backend, API route or BYOK logic changes. BYOK provider settings
cards, Test & Sync status badges, the grouped composer model selector,
mid-stream partial + Retry, and the capability dropdown behavior are
preserved untouched. All styles stay scoped under the NexMate root.

## 1. Floating drawer geometry

- [x] 1.1 Drawer CSS: `top/right/bottom: 12px` insets, `border-radius:
      14px`, elevation via `--nx-shadow`, height auto-adjusted by the
      insets (not `100vh`); narrow-viewport full-width fallback kept
- [x] 1.2 Resize bounds 360–560: update the pointer handler clamp and
      persist the width (`copilot.width`); default stays 440px; stored
      width is clamped on load
- [x] 1.3 z-index: drawer drops to **1040** (below Frappe's modal layer
      1050); the navbar launcher and any NexMate popovers stay coherent
      with the drawer's stacking; document the final scale
- [x] 1.4 Harness: floating geometry assertions (insets, radius source,
      z-index below 1050), resize clamp at 359/360/560/561 and width
      persistence

## 2. Pin, click-outside, Alt+/

- [x] 2.1 Header pin button (pin/pin-off icon, `aria-pressed`, accessible
      name, tooltip) toggling `S.pinned` — **unpinned by default**; the
      choice persists (`copilot.pinned`) only once toggled
- [x] 2.2 Click-outside minimize: when open **and unpinned** (the first-run
      default), a pointer press outside `#cp-panel`, `#cp-entry` and any
      open NexMate menu minimizes the drawer via the existing close path
      (state preserved); pinned or launcher/menu clicks never minimize;
      native Frappe modal interactions never trigger it
- [x] 2.3 `Alt+/` toggle: document-level keydown (`altKey && "/"`),
      `preventDefault`, same precedence chain as Escape (settings →
      capability menu → history → drawer; native modal active → yield),
      documented in launcher/header tooltips
- [x] 2.4 Harness: first run defaults to unpinned with no stored choice;
      click-outside minimizes only when unpinned and never when pinned;
      pin choice persists across reload; launcher/Alt+/ restore state
      exactly; Alt+/ yields while a modal flag is set

## 3. Persistent active chat and scroll restore

- [x] 3.1 Keep the drawer mounted (toggle classes only) — assert no
      rebuild of `#cp-root` across open/close
- [x] 3.2 Scroll persistence: per-conversation throttled save
      (`copilot.scroll.<id>`), restored after transcript render and
      drawer reopen, clamped to the restored bounded window; LRU-capped
      map (20 entries)
- [x] 3.3 Harness: reopen restores the exact conversation + scroll
      position; switching conversations restores each conversation's own
      position

## 4. Markdown tables (escape-first)

- [x] 4.1 Renderer: pipe-table parsing (header, delimiter, ≤50 body rows /
      12 columns) inside the existing escape-first pipeline; cells support
      the current inline subset; overbound/malformed tables render as
      plain text
- [x] 4.2 Table styles for both themes (scoped, inert markup)
- [x] 4.3 Harness: well-formed table renders as inert `<table>`; a table
      containing `<script>`/event-handler markup renders inert; malformed
      delimiter renders as text; a streamed delta containing a table
      renders through the same path

## 5. Header layout fixes (the "Develope" clipping defect)

- [x] 5.1 Header flex discipline: `min-width: 0` on the row and text
      nodes, consistent `gap`/padding, fixed 30×30 icon hit targets
- [x] 5.2 Title truncates with ellipsis (`text-overflow`) instead of
      colliding; the capability pill lives in the composer footer with a
      visible text label that truncates with ellipsis (never collapses to
      zero width); no control is clipped at 360px
- [x] 5.3 Harness: at a 360px fixture width, no header element overlaps
      the History button and the capability pill stays legible (stub-safe
      structural assertions + CSS-level assertions; visual confirmation is
      the live task)

## 6. Bottom clipping fix

- [x] 6.1 `#cp-messages` bottom padding so the last line clears the
      composer; `scrollBottom` honors the padding
- [x] 6.2 Harness: messages container carries the bottom-padding rule
      (CSS-source assertion; visual confirmation is the live task)

## 7. Message action rows and typography polish

- [x] 7.1 Restyle Regenerate/Copy/Retry as ghost icon+text buttons
      (borderless, muted, hover lift), keep all existing behavior and
      accessible names unchanged
- [x] 7.2 Tighten message spacing/list indentation per the visual spec
- [x] 7.3 Harness: action rows still present with accessible names
      (existing BYOK-era checks unchanged and passing)

## 8. Token mapping from Frappe variables (read-only)

- [x] 8.1 Build-time seed: read the Desk theme's `--card-bg`,
      `--border-color`, `--text-color`, `--bg-light-gray` into the
      neutral `--nx-*` fallbacks (color-format-guarded; accent/status
      colors never overridden); re-seed on Desk theme flips
- [x] 8.2 NexMate's own toggle still switches `--nx-*` sets and never
      writes Desk variables
- [x] 8.3 Harness: seeding logic unit-checked with stubbed computed
      styles; Desk theme attribute unchanged after seeding

## 9. Docs and records

- [x] 9.1 `docs/UI_SPEC.md` + README: floating drawer, pin/unpin, Alt+/,
      click-outside, tables, ghost actions
- [x] 9.2 `DECISIONS.md` ADR with the owner rulings and rejected
      alternatives
- [x] 9.3 `progress/CURRENT.md` / `JOURNAL.md` updates

## 10. Validation

- [x] 10.1 `openspec validate drawer-ui-upgrade --strict` and per-change
      validation (`--changes` per change; the owner's unrelated in-flight
      changes are excluded from claims)
- [x] 10.2 Full Python suite unchanged and green (this change touches no
      Python); Node harness green with new checks; `node --check` clean;
      `git diff --check` clean; secret scan
- [x] 10.3 BYOK regression pass: provider settings cards, Test & Sync
      badges, grouped composer selector, mid-stream partial + Retry and
      capability dropdown checks all green unchanged

## 11. Deploy to the test Bench and live verification (owner-directed)

- [x] 11.1 Ran `bench build --app erpnext_ai_copilot` in the backend
      container (node v24 present from the BYOK session); assets.json keeps
      the bundle entries — **but the linker skipped the app** (bind-mounted
      monorepo layout: public/ sits at apps/<app>/public, not
      apps/<app>/<app>/public) and its clean step removed the assets dir;
      serving was restored via the runbook's copy fallback (docker cp into
      the frontend + chown), verified HTTP 200 with new-code markers
- [x] 11.2 Clear the site cache and the Redis `assets_json` key
      (`bench --site frontend clear-cache`; redis DEL of the assets_json
      key) so Desk fetches the new bundle with HTTP 200
- [x] 11.3 Real-browser checks: floating geometry at default/360/560;
      unpinned-default click-outside; pin toggle + persistence; Alt+/;
      theme mapping in both Desk modes; header non-overlap; bottom-line
      visibility; table rendering; Frappe dialog above the drawer
- [x] 11.4 Record dated evidence in this change's verification notes and
      update `progress/` files; **stop before committing — the owner does
      a live visual check first**

## 12. Pre-commit owner fixes (second visual-check round)

- [x] 12.1 Bottom-anchored vertical resizing: the panel anchors with
      `top: auto; right: 12px; bottom: 12px; height: calc(100vh - 24px)`
      so resizing shorter keeps the drawer pinned to the bottom-right
      corner instead of growing downward off-screen; harness re-asserts
      the CSS anchor, the height clamp (420..viewport−24 via
      `clampDrawerHeight`, now unit-exported), the resize handles, and
      boot restore/clamp of a stored height
- [x] 12.2 Capability indicator clearly legible again: a visible text
      pill (`Developer` / `Employee` + chevron) in the composer footer
      opening the same truthful explainer upward; the header drops the
      capability control entirely; spec delta MODIFIES the archived
      "Capability indicator is truthful" requirement with every existing
      scenario name restated (merge-order safe)
- [x] 12.3 Header icons normalized: clean Lucide-style pin at the same
      2px stroke weight as the other header icons (16×16 in 30×30 hit
      targets); stale duplicate header-capability CSS block removed
- [x] 12.4 Redeploy to the test Bench, live-verify (a) bottom-anchored
      resize and (b) legible Developer/Employee pill, record evidence,
      **stop for the owner's confirmation before committing**
- [x] 12.5 Pre-commit harness-count audit (owner-requested): the recorded
      drop was not strictly header-capability assertions — the rework had
      also silently dropped 17 live checks (streaming display, stop
      semantics, mid-stream failure + Retry, gate-off, buffered fallback,
      per-channel hostile-markup inertness); all 17 restored from the
      committed baseline against the current fixtures and passing — final
      harness 138 checks, 0 failures; name diff vs HEAD now contains only
      obsolete-assertion removals, renames and launcher replacements
