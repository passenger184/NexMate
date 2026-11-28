## Why

The live drawer is a flat full-height panel pinned to the screen edge: it
covers the Desk edge-to-edge, has no pin state, no keyboard shortcut, and
clicking away leaves it open. Three visual defects are visible in the
current UI: the capability label collides with and is clipped by the
History icon ("Develope") because seven header controls plus the wordmark
share a 440px flex row without `min-width: 0` discipline; the last line of
a response can sit behind the composer; and the message action rows render
as heavy bordered boxes that fight the answer text for attention. The
project owner approved an interaction upgrade modeled on assistant-ui
(streaming polish, message actions), vyogotech/frappe_ai (Alt+/ shortcut,
floating sidebar, width bounds) and LobeChat (floating drawer with
semantic tokens), with five explicit rulings recorded in design.md.

## What Changes

- **Floating drawer geometry**: the panel floats with `top/right/bottom:
  12px` insets, `border-radius: 14px`, soft elevation, and resizes in the
  range **360px–560px** (was 320–640 full-height). Narrow viewports keep a
  full-width layout. The drawer z-index moves **below Frappe's modal layer
  (1050)** so native Desk dialogs and popovers always stack above it.
- **Pin / Unpin** in the header: pinned (default) the drawer stays open;
  unpinned, **clicking anywhere on the Desk workspace outside the drawer
  minimizes it** without destroying conversation state. The Desk workspace
  click area excludes the launcher, the drawer itself and its menus.
- **`Alt+/` keyboard toggle** opens and closes the drawer from anywhere in
  Desk (frappe_ai convention), with the usual nested-dialog Escape
  precedence preserved.
- **Persistent active chat**: the active `conversation_id` already
  persists; reopening the drawer now also restores the transcript's scroll
  position per conversation, and the drawer element stays mounted so state
  is never rebuilt from scratch.
- **Markdown tables** added to the escape-first renderer (pipe tables,
  bounded columns), no sanitizer dependency change.
- **Header layout fixes**: proper flexbox with `min-width: 0`, clean
  gap/padding, consistent icon hit targets, and truncation so the
  capability label and wordmark never collide with the icon row even at
  the 360px minimum.
- **Bottom clipping fix**: the message scroll container gains bottom
  padding so the final line always renders clear of the composer.
- **Message action rows restyled** as subtle ghost/icon buttons
  (assistant-ui / LobeChat style); behavior (copy, regenerate, retry) is
  unchanged.
- **Token mapping**: Frappe's Desk theme variables (`--card-bg`,
  `--border-color`, `--text-color`, `--bg-light-gray`) are read read-only
  as seed values for the NexMate light/dark token sets so the drawer
  tracks ERPNext Light & Dark mode cleanly — the Desk theme itself is
  still never modified.

### Rejected direction

Adopting LobeChat's `--lobe-*` token system or assistant-ui's React
runtime: both would replace the dependency-free Midnight Signal
implementation with a second token system or a framework dependency for
styling we already own. Also rejected: auto-saving proposed edits — that
belongs to a future change and the existing durable write-approval flow.

## Capabilities

### Modified Capabilities

- `nexmate-chat-ui`: "Full-surface Desk chat drawer" is rewritten for the
  floating geometry, pin/unpin + click-outside, Alt+/ toggle, z-index
  below the Frappe modal layer, header layout discipline and the
  bottom-clipping fix; "Untrusted content renders inert" adds Markdown
  tables to the supported subset under the same escape-first guarantee.

### Added Capabilities

- none (all behavior lands inside the existing `nexmate-chat-ui`
  capability as requirement modifications; the persistence/toggle rules
  are an ADDED requirement in that same capability).

## Impact

- `frappe_app/public/js/copilot.bundle.js` — floating geometry, resize
  bounds 360–560, pin/unpin state + header button, Alt+/ handler,
  click-outside minimize, scroll-position persistence, table rendering in
  the escape-first renderer, header/composer/action-row markup adjustments.
- `frappe_app/public/css/copilot.css` — drawer geometry/elevation/z-index,
  header flex fixes, ghost action buttons, message padding.
- `frappe_app/public/js/copilot.bundle.test.js` — harness cases for float
  geometry, resize bounds, pin/click-outside, Alt+/, scroll restore,
  tables (including a hostile-table case), header non-overlap at 360px,
  bottom padding, ghost actions.
- **No Python/backend/API changes. BYOK provider settings cards, Test &
  Sync badges, the grouped composer model selector, mid-stream partial +
  Retry, and the capability dropdown are preserved untouched.**
- Docs: `docs/UI_SPEC.md` + README wording; `DECISIONS.md` ADR;
  `progress/` records. No migration, no new dependency.
