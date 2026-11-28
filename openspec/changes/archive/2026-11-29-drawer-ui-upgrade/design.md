# Design — drawer-ui-upgrade

## Owner rulings (2026-11-28, recorded)

1. **page_context (Change B)**: validated hint, HLD-compliant — not this
   change.
2. **Renderer**: escape-first + Markdown tables, no DOMPurify.
3. **Shortcut**: `Alt+/`.
4. **Change C (`form-update-proposals`)**: separate change after B.
5. **Pre-work done**: BYOK + capability dropdown committed and archived at
   `0e02b17`; `x-style-desk-chat-ui` and `byok-model-configuration`
   archived; `retire-chat-only-developer-capability-model` stays untouched
   until Change B.

## Mandatory guardrails (owner-directed)

- **No Python/backend/API changes.** BYOK provider settings cards, Test &
  Sync status badges, the grouped composer model selector, mid-stream
  partial + Retry, and the capability dropdown are preserved untouched.
- This change only touches `copilot.bundle.js`, `copilot.css`,
  `copilot.bundle.test.js`, docs and this change's artifacts.

## Decision record

### D1 — Floating geometry, and why the insets replace full-height
`top/right/bottom: 12px`, `border-radius: 14px`, one soft elevation shadow
(`--nx-shadow`), width 440px default, resizable **360–560** (user-directed
bounds replacing 320–640). The resize handler clamps to the new bounds and
persists the width (`copilot.width` in localStorage). Narrow viewports
(<480px) remain full-width via the existing media query. The floating
insets also fix the "covers the Desk edge-to-edge" complaint without a
separate compact mode.

### D2 — z-index below the Frappe modal layer
The drawer's z-index drops from 1061 to **1040** — below the owner-stated
Frappe modal layer (1050) — while staying above ordinary Desk content.
The live test already showed Frappe dialogs at z 2000, so 1040 keeps both
the backdrop and dialog layers above the drawer with margin. The
capability menu, history and settings overlays stay inside the drawer's
stacking context (their z-indexes are relative). The navbar launcher keeps
z 1060? No — it also drops to 1040 to stay coherent; Frappe's navbar sits
below modals anyway and the launcher must not float above a modal
backdrop.

### D3 — Pin model: unpinned by default, outside-click minimizes immediately
`S.pinned` defaults to **false** (owner adjustment: clicking outside on the
Desk must minimize right away, no extra clicks) and persists in
`localStorage` (`copilot.pinned`) only once the user toggles Pin — the
first run has no stored state and starts unpinned. The header pin button
toggles it (pin/pin-off icon, `aria-pressed`). When open and unpinned, a
`pointerdown` on the document outside `#cp-panel`, outside `#cp-entry`,
and outside any open NexMate menu minimizes the drawer (smooth transform,
same close path as the close button — no state destruction). Clicking the
launcher while open closes it (existing toggle). The Desk "workspace" is
defined as everything outside those NexMate surfaces; clicks inside native
Frappe modals do not minimize (the drawer is below modals and modals own
the interaction anyway).

### D4 — Alt+/ toggle with dialog-precedence
A document-level `keydown` handler checks `altKey && key === "/"`,
`preventDefault`s, and toggles the drawer using the same Escape
precedence chain (settings open → capability menu → history → drawer;
native Frappe modal active → do nothing). `keydown` rather than
`keypress` so the preventDefault suppresses the browser's default quick-find. Documented in the launcher and header tooltips.

### D5 — Persistent scroll: per-conversation, bounded window
`copilot.scroll.<conversation_id>` stores the transcript scroll position
(saved on scroll, throttled; capped to a small map with LRU eviction at 20
entries). On restore (page load, conversation switch, drawer reopen), the
transcript renders, then the stored position is reapplied — clamped to the
restored bounded window's height. The drawer element is never torn down
(toggle only flips classes), so in-session state survives closes already;
this change adds the cross-reload scroll continuity and documents the
keep-mounted rule.

### D6 — Markdown tables inside the escape-first renderer
Pipe tables are parsed only in the same escape-first pipeline (text is
escaped before any structural parsing): header row, delimiter row
(`---`), up to N body rows (bounded, e.g. 50 rows / 12 columns; overbound
renders as plain text). Cells support the existing inline subset (bold,
code, links). The output is inert `<table>` markup styled for both
themes. A malformed delimiter row renders the lines as ordinary
paragraph text. No sanitizer dependency: the existing esc() guarantee is
the security boundary, unchanged (owner ruling 2).

### D7 — Header layout discipline (the "Develope" clipping fix)
Root cause: the header is a flex row whose title (`flex: 1`) and controls
have no `min-width: 0` or truncation; at 440px the capability pill's
"Developer" label runs into the History icon, and at 360px it clips. Fix:
header keeps `display: flex; align-items: center; gap: 8px;
min-width: 0`; the title truncates (`overflow: hidden;
text-overflow: ellipsis; white-space: nowrap`); the capability control
shrinks to icon + truncated label (`max-width` with ellipsis); every icon
button is a fixed 30×30 hit target; controls that would overflow collapse
gracefully because text truncates before buttons shrink. The action-row
and spacing polish (ghost icon buttons for Regenerate/Copy/Retry, tighter
message rhythm, list indentation) lands in the same pass.

### D8 — Bottom clipping fix
`#cp-messages` gains bottom padding (e.g. `padding-bottom: 20px`) and the
composer keeps its floating margin, so the final rendered line always
clears the composer box; scrollBottom targets the padding-adjusted bottom.

### D9 — Frappe variable seeding (read-only)
At build, the drawer reads the Desk theme's computed `--card-bg`,
`--border-color`, `--text-color`, `--bg-light-gray` (via
`getComputedStyle(document.documentElement)`) and writes them into
NexMate's fallback layer: `--nx-*` tokens keep their Midnight Signal
defaults, and the Frappe values seed ONLY the neutral surface/text/border
families when present. The brand accent stays NexMate Blue. Re-seeded on
Desk theme change (observed via the same MutationObserver used for the
launcher) and on the Desk `data-theme` attribute flip. This is read-only
seeding: NexMate never writes those variables, and the NexMate theme
toggle still owns the NexMate surface (owner ruling: map, don't switch).

### D10 — Preserve BYOK and streaming behavior untouched
The grouped composer model selector (`__configure__` entry, connection::model
values), the settings panel with Test & Sync badges, mid-stream partial +
Retry, and the capability dropdown logic are not modified. The only shared
code paths touched are the header markup (adds pin button), the resize
handler (bounds), the renderer (tables), and the CSS (geometry/spacing).
The harness cases pinning BYOK behavior must pass unchanged.

## Owner visual-check round (2026-11-28): three fixes folded in

1. **Header overlap fixed properly.** The live check showed the Pin icon
   overlapping the capability icon and the "Developer" label colliding
   with the History clock. The header now keeps the capability as an
   icon-only dropdown (accessible name carries the capability), moves
   Theme and Model settings into a `⋯` overflow menu, and gives every
   header button an explicit fixed 28×28 hit target with `gap: 6px` — no
   overlap from 360px to 560px. The old `cp-compact` width-threshold
   logic was removed as unnecessary.
2. **Vertical resizing.** The drawer gains a top-edge handle (height) and
   a top-left-corner handle (width + height), anchored bottom-right.
   Height clamps 420px–(viewport − 24px) and persists (`copilot.height`);
   a window-resize listener re-clamps both dimensions.
3. **Persistent launcher on every route (critical).** The live check
   showed the navbar-placed launcher vanishing on sub-pages (workspaces,
   lists, forms, reports) because Frappe v16 replaces
   `header.desktop-navbar` with a minimal breadcrumb bar there. The
   navbar-placement/retry/observer logic is removed entirely; the launcher
   is now a persistent floating button on `document.body`
   (`bottom: 20px; right: 20px; z-index: 1039`), visible on every route
   whenever the drawer is closed and hidden while it is open. Alt+/ works
   everywhere. No route change can unmount `#cp-root` or the launcher.
   The unused `frappe_app/erpnext_ai_copilot/public` layout symlink was
   removed from the worktree.

## Alternatives rejected

- **DOMPurify / frappe.markdown as the renderer** (owner ruled: no
  dependency change; the escape-first renderer is already the security
  boundary and is pinned by hostile-input tests).
- **Ctrl+Shift+K** (owner ruled Alt+/, matching frappe_ai's convention and
  avoiding Desk's existing Ctrl+K search conflict).
- **Drawer unmount on close** to "save memory" (contradicts the
  persistence requirement; toggling classes is already cheap).
- **Scroll persistence server-side** (scroll position is pure client
  view state; local storage per conversation is simpler and private).

## Risks

- Floating insets reduce usable width; the 360px minimum plus header
  truncation must be verified in the harness at exactly 360px.
- Seeding from Frappe variables could import odd values from custom Desk
  themes; the seeding clamps to valid color strings only (regex-guarded)
  and never overrides the accent or status colors.
- Alt+/ may conflict with a future Desk shortcut; the handler checks the
  precedence chain and yields to native dialogs; conflicts are recorded,
  not silently absorbed.

## Addendum — second visual-check round (2026-11-28, pre-commit fixes)

Two owner-reported fixes, both frontend-only, recorded before the commit:

1. **Bottom-anchored vertical resizing.** The three-fix round's
   `height: calc(100vh - 24px)` still shipped with the default
   `top: 0` anchor, so dragging the top edge to make the drawer shorter
   let it grow downward off-screen. The panel now anchors with
   `top: auto; right: 12px; bottom: 12px`, so the drawer stays pinned to
   the bottom-right corner at every height; the top-edge and
   top-left-corner handles drag the top boundary upward/downward while
   the bottom edge never moves. The harness asserts the CSS anchor, the
   420..viewport−24 clamp (`clampDrawerHeight`, now unit-exported through
   the harness's `cardRenderers` bridge with a fixed stub viewport), and
   boot restore/clamp of a stored height.
2. **Capability indicator legible again, header icons normalized.** The
   first round made the capability control icon-only in the header, which
   the owner found not clearly legible. The indicator moves to the
   **composer footer as a visible text pill** (`Developer` / `Employee`
   with a chevron) that opens the same truthful explainer upward as a
   popover; the header drops the capability control entirely (pin,
   history, expand, new chat, ⋯, close remain). The pin glyph is
   replaced with a clean Lucide-style pin at the same 2px stroke weight
   as the other header icons. Governance: the spec delta MODIFIES the
   archived "Capability indicator is truthful" requirement (header →
   composer pill) and restates every existing scenario name, so the
   archive merge stays safe. Truthfulness invariants are unchanged:
   boot-derived initial value, per-response reconciliation, no
   client-side switch in Desk, no browser capability field.

Rejected alternative for (2): keeping the icon-only header control and
only enlarging its hit target — rejected because an icon-only glyph
cannot carry the Developer/Employee distinction legibly, which is the
owner's stated requirement.
