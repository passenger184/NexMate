## Why

The Desk sidebar is currently a minimal floating test webpart: a small
panel behind a bottom-right "AI" button, a dropdown mode box, one
synchronous request per question, no conversation history surface, no
streaming, and a visual identity that predates the approved NexMate brand.
The project owner wants the real product surface to be a full sidebar
chat assistant whose design and interaction model follow the X (Twitter)
Grok chat panel: a proper drawer with a header (history, expand, new
chat, close), a server-backed conversation history list, streaming
answers with a stop control, per-message actions (copy, regenerate), a
floating rounded composer anchored at the bottom, and a polished
light/dark theme — inside ERPNext Desk, not on a standalone test page.

The X-style interaction model is achievable with the existing
architecture: conversations are already Frappe-owned records
(`frappe-owned-conversation-state`), the gateway already derives
capability from roles, and `ARCHITECTURE.md`'s approved target flow
explicitly names "persistent history restoration, streaming and Frappe
realtime delivery scoped to the authorized user/conversation" as the
Desk target (R10). This change delivers the **streaming-and-history
portion** of that target: incremental delivery, transcript restore and a
conversation history surface. The remainder of R10 — reconnect handling,
duplicate/late-event robustness beyond the minimal rules specified here,
server-side cancellation, and post-permission-change revocation of
delivered events — remains open, as does page context (R11); all are
listed under deferred scope below.

## What Changes

**The Desk chat surface is rebuilt as the primary NexMate product UI,
modeled on the X Grok chat panel, with true incremental answer
delivery through Frappe realtime.**

- **NEW** full-height right-side chat drawer (default 440px, resizable,
  responsive), opened through an accessible entry point added to the
  Desk navbar/chrome — the floating test toggle disappears in Desk —
  with a compact header: history, expand/restore, new chat, theme
  toggle (moon/sun), close — every control backed by real behavior,
  none decorative.
- **NEW** conversation history drawer listing the user's own
  Frappe-owned threads (most recent first, bounded, snippet from the
  first user turn), with conversation switching, client-side search
  over the fetched list, and explicit per-conversation delete
  (owner-checked reset, UI-confirmed).
- **BEHAVIOR CHANGE** "New chat" starts a new owned conversation and
  **keeps** the previous thread in history. Today the gateway spec
  mandates that start-fresh deletes the owned thread server-side; that
  text is modified. Deletion becomes an explicit, confirmed action in
  the history drawer. This matches X/Grok, where new chat never
  destroys prior chats.
- **NEW** incremental response delivery: inference streams the answer
  as it is generated; the Frappe gateway relays deltas over Frappe
  realtime (`frappe.publish_realtime`) to the authenticated user's
  private room; the final response is still validated against the
  existing response allowlist and persisted as today, and remains the
  source of truth. Clients without a realtime connection fall back to
  the complete final response (current behavior).
- **NEW** message-level actions on assistant answers: copy (real
  clipboard) and regenerate (re-issues the stored user question through
  the same gateway path as a normal turn). Controls that would be fake
  today — share (public URL), attachments, voice, like/dislike
  feedback, model/mode switching — are **not rendered**; deferring them
  is recorded in design, not mocked.
- **NEW** composer redesigned as the X-style floating rounded field
  ("Ask anything about ERPNext..."), auto-growing, Enter/Shift+Enter,
  send ↔ stop control during generation. Stop aborts the in-flight
  view client-side; the server-side turn may still complete and
  persist (recorded limitation — true cancellation remains an HLD-open
  item).
- **NEW** NexMate visual identity per the project theme skill
  (`nexmate-theme`, "Midnight Signal"): light and dark token sets,
  scoped entirely under the NexMate root so no Desk style leaks in or
  out; responsive narrow-viewport behavior; reduced-motion support;
  WCAG AA contrast targets; documented z-index layering audited against
  the installed Desk.
- **PRESERVED** all existing chat semantics and security boundaries:
  Desk talks only to Frappe; the envelope still carries only
  `question` + `conversation_id` from the browser; the response
  allowlist is unchanged; ERPNext reads stay U5-authorized; code/write
  dispatch stays denied pre-entry; the standalone preview remains a
  dual-opt-in offline test fixture only — the product surface this
  change delivers is the Desk sidebar.
- **DEFERRED to separate changes** (recorded, not implemented):
  page/document context hints and the active-document card (R11 target
  behavior), voice input, file attachments, public share links,
  full-transcript history pagination (restore stays at the gateway's
  bounded window), reconnect/duplicate-event robustness beyond the
  minimal rules specified here, server-side cancellation, and
  post-permission-change revocation of delivered events (R10 open
  items). The worktree's pre-existing uncommitted `AGENTS.md`,
  `.agents/` and `skills-lock.json` edits belong to the owner's
  separate design-skills work and are **not** part of this change.

### Rejected direction

Keeping the current floating webpart as the product surface and only
restyling it. It cannot host X-style history (no list surface), cannot
show streaming state cleanly, and the project owner explicitly does not
want a test webpart as the deliverable. The preview page survives only
as the offline test fixture the Node harness depends on.

## Capabilities

### New Capabilities

- `nexmate-chat-ui`: the Desk chat experience — drawer layout and
  header actions, conversation history surface (listing, switching,
  explicit delete), new-chat-preserves-history, incremental delivery
  over Frappe realtime with fallback and stop semantics, truthful
  message actions and capability indicator, theme isolation, and the
  no-fake-controls rule.

### Modified Capabilities

- `frappe-api-gateway`: "Desk communicates only through Frappe" —
  start-fresh-must-delete is replaced by new-chat-preserves-history
  with explicit owner-checked deletion; conversation listing and
  realtime delivery are added as Frappe-only channels; the preview
  isolation sentence gains "receives no realtime events".

## Impact

- `frappe_app/public/js/copilot.bundle.js` — full rebuild of the Desk
  chat surface, including the Desk navbar/chrome entry point that
  replaces the floating toggle in Desk (single dependency-free file,
  as today; no new runtime dependency, no second UI framework).
- `frappe_app/public/css/copilot.css` — rebuilt on the Midnight Signal
  token sets from the `nexmate-theme` skill, scoped under the NexMate
  root.
- `frappe_app/public/js/copilot.bundle.test.js` — harness extended for
  the new surface (both Desk and preview fixtures).
- `frappe_app/erpnext_ai_copilot/conversations.py` — new owner-bounded
  list helper (no DocType schema change, no migration).
- `frappe_app/erpnext_ai_copilot/api.py` — new whitelisted
  `list_conversations`; streaming relay in the ask path using
  `frappe.publish_realtime`; buffered fallback preserved.
- `service/main.py`, `rag/generator.py`, `orchestrator.py` — streaming
  generation for the answer leg on the existing `/orchestrate` route,
  triggered by a server-constructed `Accept: application/x-ndjson`
  request header that never carries browser input; callers without the
  header receive today's response byte-compatibly; no new route, no
  envelope change; the read-request round-trip protocol and all
  validation are unchanged.
- **No DocType changes, no migration, no new dependencies.** The
  history snippet is computed from the existing turns child table.
- Docs: `docs/UI_VISUAL_SPEC_updated.md` — the canonical visual
  reference per the committed `AGENTS.md` — is updated/superseded with
  the tracked Midnight Signal token table (light + dark), so the
  canonical direction lives in the repo, not in the gitignored theme
  skill (the skill remains the working reference); `docs/UI_SPEC.md`
  is updated for layout/history/new-chat semantics; `README.md`,
  `progress/*`, and a `DECISIONS.md` ADR record the delivery and the
  deferred features. `AGENTS.md` itself is deliberately not modified:
  the existing authority chain keeps working because the canonical doc
  it points at is the one updated.
- Verification: Node harness + Python suites offline; live Desk
  verification in a real browser requires the test Bench running plus
  a browser in the environment (both absent today) — recorded as a
  gated task, mirroring the standing Task 16.3 pattern.
- No production-readiness, production-write, cloud-consent or threshold
  implication. M7 remains closed and authoritative.
