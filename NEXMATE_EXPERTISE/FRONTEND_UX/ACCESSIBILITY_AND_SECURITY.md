# Frontend Accessibility and Security Standards

**Date:** 2026-12-04
**Scope:** WCAG 2.2 AA and browser security for the NexMate chat drawer.
**Status:** V for current code; P for W3C/OWASP standards; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Standards used

- **WCAG 2.2**, W3C Recommendation updated 2024-12-12 (P). Relevant AA criteria: 2.1.1 Keyboard, 2.1.2 No Keyboard Trap, 2.4.3 Focus Order, 2.4.7 Focus Visible, 2.4.11 Focus Not Obscured (Minimum), 1.4.3 Contrast, 1.4.11 Non-text Contrast, 2.5.8 Target Size (Minimum) 24×24 CSS px, 4.1.3 Status Messages, 3.3.8 Accessible Authentication.
- **OWASP XSS Prevention Cheat Sheet** and **DOMPurify** guidance (P): sanitize at the sink, do not modify sanitized markup afterward, prefer safe sinks, use CSP as defense-in-depth.
- **OWASP LLM05 Improper Output Handling** (P): validate model output before it reaches a downstream sink.

## Current accessibility position

**Implemented (V):**

- The drawer is `role="dialog"` with `aria-hidden` and `inert` when closed (`App.vue:354-366`; tested).
- Focus returns to the launcher on close (`App.vue:88-99`; tested).
- `useId`-wired `aria-describedby`/`aria-labelledby` for the composer and dialog (`Composer.vue:14-15`, `:81`; tested).
- History rows are keyboard-selectable with `role="button"` and `tabindex="0"` (`HistoryPanel.vue:77-87`).
- Visible focus outlines and `prefers-reduced-motion` handling (`copilot.css`; CSS contract tests).
- Error banner uses `role="alert"` (`App.vue:403`).

**Gaps (V):**

1. **No focus trap** in the open dialog; Tab can escape to the ERPNext page behind. WCAG 2.1.2/2.4.3.
2. **No `aria-live` region** for streaming or final assistant messages. A screen-reader user gets no announcement of new content. WCAG 4.1.3 Status Messages. `StreamStatus.vue` has no live-region role (verified: no `aria-live`/`role=status` in `src/` except the error banner).
3. **Menu keyboard navigation** absent: `#cp-more` uses `role="menu"`/`menuitem` but no Arrow/Home/End handling (`HeaderActions.vue:194-259`). Either implement the menu pattern or use plain buttons/list semantics.
4. **History delete button** has `title="Delete conversation"` but no `aria-label` (`HistoryPanel.vue:95-101`); title is not a reliable accessible name.
5. **No IME composition guard** on Enter (`Composer.vue:83`); Enter during CJK composition can submit prematurely.
6. **No documented contrast audit** for the Midnight Signal palette; the CSS contract does not measure contrast. Run an automated + manual check.

## Security position

**Strong (V):**

- Single `v-html` sink (`MarkdownBody.vue:36`) fed by an escape-first renderer; no other raw HTML insertion in `src/`.
- Link scheme allowlist (`https?:`), `noopener noreferrer`, attribute escaping before link parsing.
- Hostile markdown/HTML tests (`tests/markdown-security.spec.ts`) cover script/img neutralization, scheme allowlist, table bounds, sentinel collisions and hostile history/deltas.
- CSRF header on every Desk call; `credentials: same-origin`; `redirect: error`.
- No service key or provider key in browser state; provider key write-only.
- Proposal card has no execution controls; the projection validator rejects unknown keys.

**Residual:**

- The legacy IIFE is shipped and contains raw `innerHTML` sinks. It is reachable only via `preview.html?legacy=1` and excluded from the manifest, but it is still a downloadable asset. Retire it or move it to a test-only package.
- Settings error messages can echo server detail (FE-03 in the frontend assessment).
- CSP: no repository evidence of a Content-Security-Policy for the Desk page. Frappe may set one; that is a deployment check, not a NexMate code fact. A CSP with nonces is defense-in-depth, not a substitute for sanitization (P: OWASP CSP Cheat Sheet).
- Streaming partial markdown: NexMate deliberately renders raw text while streaming and only renders markdown on `replace`/final, which avoids partial-tag parsing. This is a good design; keep it.

## Recommendations (R, ordered)

1. Add a focus trap (or use a native `<dialog>` with `showModal`) and test Tab/Shift+Tab cycling.
2. Add `aria-live="polite"` to a status region for "thinking", "streaming", "complete" and "error"; do not announce every token.
3. Implement the ARIA menu keyboard pattern or switch to plain buttons; add `aria-label` to the delete button.
4. Add an IME composition guard (`event.isComposing`).
5. Run automated axe checks plus a manual keyboard/screen-reader pass on a real Desk page; record the evidence.
6. Verify/define CSP at the Frappe deployment layer; do not claim XSS safety from CSP alone.
7. Retire the legacy IIFE from shipped assets.

## Evidence limits

- No browser or screen reader was available; this is code inspection against WCAG criteria, not an audit with assistive technology.
- Colour contrast was not measured; the CSS values exist but rendered contrast depends on theme and Frappe overrides.
- The single-sink claim is V by grep; dynamic HTML from third-party code is not present in `src/`.
