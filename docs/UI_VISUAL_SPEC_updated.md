# docs/UI_VISUAL_SPEC_updated.md — NexMate Canonical Visual Spec (Midnight Signal)

**This supersedes the earlier blue direction recorded here and the
historical amber `docs/UI_VISUAL_SPEC.md`.** `docs/UI_SPEC.md` retains
interaction/structure ownership; `ARCHITECTURE.md` is the sole canonical
HLD. This is a visual requirement, not evidence of real Bench installation
or visual acceptance.

Delivered by the `x-style-desk-chat-ui` change. The direction is
**Midnight Signal**: deep midnight-indigo surfaces, an electric-blue
accent, restrained violet undertones. The worktree's `nexmate-theme` skill
is the working reference this spec was authored from; this tracked document
is the canonical home of the tokens. Values below are literal, not concepts
to reinterpret.

## Non-negotiables

- **One brand accent.** NexMate Blue / Signal Blue are the only accent
  colors. No orange, no teal, no second blue, no gradients. Status colors
  (success/warning/danger) are semantic, not decorative.
- **Scoped styling.** Every rule lives under the NexMate root (`#cp-root`)
  using `--nx-` variables. NexMate never redefines global `body`/`html`/
  `:root` selectors, Frappe component classes, or the user's Desk theme.
  The only documented exceptions are the two NexMate-owned launcher ids:
  `#cp-entry` (Desk navbar/chrome entry) and `#cp-toggle` (preview fixture).
- **NexMate theme toggle switches NexMate only**, via the
  `data-nx-theme` attribute on the NexMate root — never the Desk theme.
- Flat premium feel: composition, spacing, typography and short ease-out
  motion — not glow, glass, or decoration. Reduced motion is honored.

## Brand color tokens

| Token | Light | Dark | Role |
|---|---|---|---|
| NexMate Blue | `#4263EB` | — | Primary buttons, links, selected states |
| Signal Blue | `#6D83FF` | `#8B9BFF` (accent) | Dark-theme interactive accent |
| Midnight | `#151827` | `#151827` (canvas) | Dark theme primary background |
| Deep Indigo | `#1C2033` | `#1C2033` (surface) | Dark elevated surfaces |
| Violet Signal | `#8B7CFF` | — | Restrained secondary accent |
| White | `#FFFFFF` | — | High-contrast content |

## Semantic token tables (canonical)

### Light theme

| Token | Value | Usage |
|---|---|---|
| `--nx-canvas` | `#F7F8FC` | Main chat background |
| `--nx-surface` | `#FFFFFF` | Drawer surface, cards, composer |
| `--nx-surface-raised` | `#FFFFFF` | Popovers and floating elements |
| `--nx-surface-subtle` | `#F0F2FA` | Hover and secondary surfaces |
| `--nx-text` | `#20243A` | Main text |
| `--nx-text-muted` | `#697089` | Supporting text |
| `--nx-border` | `#E3E6F0` | Dividers and component borders |
| `--nx-accent` | `#4263EB` | Primary actions |
| `--nx-accent-hover` | `#3453D1` | Hovered primary actions |
| `--nx-accent-soft` | `#EEF1FF` | Selected and highlighted surfaces |
| `--nx-focus` | `#4263EB` | Keyboard focus indicator |
| `--nx-success` | `#16845B` | Success states |
| `--nx-warning` | `#A96508` | Warnings |
| `--nx-danger` | `#C43D4B` | Errors and destructive actions |

### Dark theme (`#cp-root[data-nx-theme="dark"]`)

| Token | Value | Usage |
|---|---|---|
| `--nx-canvas` | `#151827` | Main chat background |
| `--nx-surface` | `#1C2033` | Drawer surface, cards, composer |
| `--nx-surface-raised` | `#242940` | Popovers and elevated elements |
| `--nx-surface-subtle` | `#292E46` | Hover and secondary surfaces |
| `--nx-text` | `#F1F3FC` | Main text |
| `--nx-text-muted` | `#A2AAC3` | Supporting text |
| `--nx-border` | `#343A55` | Dividers and component borders |
| `--nx-accent` | `#8B9BFF` | Primary interactive accent |
| `--nx-accent-hover` | `#A0ADFF` | Hovered interactive accent |
| `--nx-accent-soft` | `#292F50` | Selected and highlighted surfaces |
| `--nx-focus` | `#A0ADFF` | Keyboard focus indicator |
| `--nx-success` | `#65D6A3` | Success states |
| `--nx-warning` | `#F1BD69` | Warnings |
| `--nx-danger` | `#FF8290` | Errors and destructive actions |

Monospace (`--nx-font-mono`): system monospace stack for code, diffs and
paths. Radii: `--nx-radius-lg` 16px (composer, floating containers),
`--nx-radius-md` 10px (cards, list items), `--nx-radius-sm` 6px (buttons,
pills). Light mode is soft, not stark; dark mode uses layered midnight
surfaces, never pure black.

## Component-by-component

**Drawer**: full-height right-side panel, default width 440px
(viewport-constrained), expandable to `min(80vw, 1024px)`, opened from the
Desk navbar/chrome entry (`#cp-entry`), `--nx-canvas` background, 1px left
`--nx-border`, soft directional shadow (`--nx-shadow`), short ease-out
slide. Narrow viewports go full-width. The floating preview toggle exists
only outside Desk.

**Header**: compact `--nx-surface` bar with bottom hairline. Left: signal
mark + "NexMate" wordmark in `--nx-text`. Right: history, expand/restore,
new chat, theme toggle (moon in light mode, sun in dark mode), close —
quiet icon buttons (`--nx-text-muted` → `--nx-text` on hover), every one
with an accessible name.

**History overlay**: full-drawer region in `--nx-canvas`. Search field
(`--nx-surface-subtle` fill) + back button on top; entries as rounded rows
(`--nx-surface-subtle` on hover) showing creation date in `--nx-text-muted`
and a one-line snippet in `--nx-text`; a quiet Delete button that turns
`--nx-danger` on hover and always confirms first.

**User message**: right-aligned bubble, `--nx-accent-soft` background,
`--nx-text` text, fully rounded corners, max-width ~80%.

**Assistant message**: NO bubble — plain `--nx-text` text on the canvas,
left-aligned, line-height 1.6. A quiet action row (Regenerate, Copy) sits
under each answer; buttons are outlined `--nx-text-muted` until hovered.

**Citation pill**: small rounded rectangle, `--nx-surface` fill, 1px
`--nx-border`, `--nx-text-muted` text, ~11px, `[1] path` with the path in
monospace. Hover shifts text to `--nx-text` and border to the accent.

**Confidence indicator**: small inline row under the pills — checkmark +
"high confidence" in `--nx-success`, or the warning/danger treatment for
low/no-match. ~11px. Never a banner.

**Diff / approval cards**: `--nx-surface` fill, 1px `--nx-border`, 10px
radius. Removed lines: `--nx-danger` 12% tint with `+/-` gutter marks;
added lines: `--nx-success` 12% tint. Primary approve button: solid
`--nx-accent` with white text (the one high-contrast element); Reject:
ghost outline.

**Composer**: the visual anchor — a floating rounded container
(`--nx-radius-lg`), `--nx-surface` fill, 1px `--nx-border` that turns
`--nx-accent` on focus-within, soft shadow, anchored 12px from the drawer
edges. Inside: borderless auto-growing textarea (placeholder "Ask anything
about ERPNext..." in `--nx-text-muted`); below it a capability pill
("Developer"/"Employee", `--nx-text-muted` on `--nx-surface-subtle`,
non-interactive — assigned by Frappe roles) and a circular icon-only
send/send→stop button: accent arrow normally, `--nx-danger` square while
generating.

**Empty state**: centered "Your ERP workspace, with an AI companion." plus
quiet suggestion rows in the citation-pill treatment.

**Errors**: `--nx-danger`-tinted banner (10–12% tint, 40–45% border);
system notes centered and muted. Icons: inline SVG only, never emoji.

## Visual acceptance procedure (not verification evidence)

Preview checks and the Node harness do not establish real Desk asset
loading or Bench behavior; that is the change's gated live-verification
section (task 9.2) under `EVALUATION.md`. In a real browser: verify both
themes with no Desk leakage, Frappe dialogs stacking above the drawer, AA
contrast in both themes, and reduced-motion behavior. Record any real
technical constraint that prevented exactly matching this spec in
`progress/JOURNAL.md`, with why.
