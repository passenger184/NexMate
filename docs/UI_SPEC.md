# docs/UI_SPEC.md — Sidebar UI Design

Standing interaction/structure reference for the NexMate Desk drawer.
`docs/UI_VISUAL_SPEC_updated.md` is the canonical visual reference (the
Midnight Signal direction, delivered by `x-style-desk-chat-ui` — it
supersedes the historical amber `docs/UI_VISUAL_SPEC.md` and all earlier
conflicting visual details here). `ARCHITECTURE.md` alone owns the
current/target HLD. The behavioral requirements for this surface live in
the `nexmate-chat-ui` capability spec (OpenSpec).

The product surface is a floating right-side drawer (12px insets, 14px
radius, elevation, resizable 360–560px, z-index below Frappe's modal layer)
opened from the Desk navbar/chrome entry or with **Alt+/** — not the
standalone preview page, which remains the dual-opt-in offline test fixture
only. The drawer starts **unpinned**: clicking the Desk workspace outside it
minimizes it immediately without losing state; **Pin** in the header locks
it open and persists.

## Model settings and selector

The drawer header includes a settings (gear) action beside history, expand,
new chat, theme and close. It opens an in-drawer **Provider settings**
overlay (Escape closes it before history and before the drawer) with:

- provider cards for Ollama, LM Studio, LiteLLM Proxy, OpenAI, Anthropic,
  Google Gemini, OpenRouter, DeepSeek, Groq and Custom
  OpenAI-compatible; an unconfigured administrator endpoint is shown as
  unavailable, not as working;
- **Server default** plus the user's saved connection cards, each showing
  label, provider, key-saved, cloud-consent and test status
  (`Connected`, `Invalid key`, `Unreachable`, `Rate limited`, `Endpoint not
  configured`), with Test & Sync Models, Edit and Delete;
- a searchable model list per connection with enable/disable, Use and
  Remove, plus a manual model-ID fallback;
- a connection form with label, a write-only masked API key
  (replace/clear), a cloud-consent checkbox for external providers only,
  and a read-only endpoint note.

The composer carries a model selector grouped by provider connection
(`optgroup`), listing **Server default** and only enabled models, plus a
**Configure providers…** shortcut. Changing it calls the owner-checked
activate method. The capability moved to the header as a dropdown labeled
with the server-derived persona (boot-derived, reconciled per response):
opening it explains what Employee and Developer each may do and how
assignment works; it never switches capability in Desk — assignment is an
administrator's role configuration (`NexMate Developer Role Rule`), and
capability never widens ERPNext authorization.

Keys are never rendered after save; the list only reports that a key is
present. The panel shows a clear disabled state when the administrator has
not enabled user model configurations. There are no fabricated provider
tiers or model options. If a streamed answer fails mid-answer, the partial
text stays visible with a clear reason and a Retry action; it is not wiped
by a reconcile event.

## Principle: native to ERPNext, not bolted on

All NexMate styles are scoped under the NexMate root with NexMate-owned
tokens (`docs/UI_VISUAL_SPEC_updated.md`). NexMate looks like NexMate
inside Desk without touching Desk: no global selectors, no Frappe component
overrides, no Desk theme changes. Native Frappe dialogs and notifications
stack above the drawer per the documented layering scale.

## Layout

- Full-height right-side drawer: history, expand/restore, new chat, theme
  toggle (moon/sun), close in the header; scrollable message area; floating
  rounded composer pinned near the bottom.
- Default width ~440px, resizable where the platform allows, ≥80vw cap;
  full-width layout on narrow viewports.
- **History surface**: opens from the header; lists only the caller's own
  Frappe-owned conversations (most recent first, bounded), each with its
  creation date and a snippet of the first user turn; selecting one
  restores its bounded transcript and makes it the active thread; search
  filters the fetched list client-side only.

## Conversation model

- Conversations are Frappe-owned records; the browser keeps only the
  identifier.
- **New chat starts a new owned conversation and never deletes the
  previous thread** — the old chat stays in history. Deletion is the
  explicit, confirmed per-conversation action in the history surface only.
- Transcript restore shows the gateway's bounded window (most recent
  turns); the UI does not imply full-history restoration.

## Message rendering

- User messages: right-aligned, accent-soft bubble.
- Assistant messages: left-aligned, no bubble — plain text, so longer
  technical answers don't feel cramped; a quiet action row (regenerate,
  copy) under each answer. Regenerate re-issues the stored question
  through the normal gateway path and appends the new pair.
- Markdown rendering including fenced code blocks with a copy button.
- Citations render as small pills below the relevant answer (e.g. `[1]
  custom_app/validations.py`), not inline footnote markers.
- Confidence: visually distinguish `high`, `low` and `no_match` using the
  quiet inline treatment in `docs/UI_VISUAL_SPEC_updated.md`. Low/no-match
  must still clearly warn the user not to rely on an unsupported answer.
- **Untrusted content is inert**: history snippets, restored turns and
  streamed deltas all pass through the escape-first renderer — never raw
  HTML.

## Streaming and delivery

- Retrieval-grounded (RAG) answers stream incrementally over Frappe
  realtime (`nexmate_chat_delta` events to the authenticated user's private
  room); deltas are display-only until the final validated response
  reconciles them. A corrective rewrite arrives as one full-replacement
  text. Other routes (ERPNext payload answers, code, conversational
  replies) deliver the complete response through the same protocol — no
  streaming claim is made for them.
- The composer's send action becomes stop during generation; stop
  discards the in-flight view (the server-side turn may still complete
  and persist — reload shows what was persisted).
- Without a realtime connection the drawer falls back to the complete
  buffered answer; chat remains fully usable.

## Diff / edit approval (preview only)

When the preview's live code agent proposes an edit:
- Render the diff inline in the conversation, not a separate modal.
- Two clear actions: reject, and approve-and-commit. No silent auto-apply,
  ever — matching the git-gated workflow in `docs/PHASE_2_SPEC.md` and
  `SECURITY.md`.
- After approval, a brief confirmation (e.g. "committed as `a1b2c3d`").
  In Desk these cards render but never execute (stale-card refusal).

## States to design for

- Loading/thinking (typing-style indicator), streaming text, low/no-match,
  service unreachable ("can't reach the assistant right now" — never a raw
  stack trace), empty state ("Your ERP workspace, with an AI companion."),
  history loading/empty/error.

## Interaction basics

- Enter to send, Shift+Enter for a newline; send becomes stop during
  generation; Escape closes the history overlay first, then the drawer,
  and never fights a nested Frappe dialog.
- Focus moves into the drawer on open and is restored on close.
- Keyboard-accessible throughout; icon-only controls carry accessible
  names; reduced-motion is honored; WCAG AA contrast in both themes.
