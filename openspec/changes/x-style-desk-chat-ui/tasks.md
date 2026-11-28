# Tasks — x-style-desk-chat-ui

Implementation order: backend surface first (listing, streaming, relay),
then the bundle rebuild, then harness, docs and validation. Live
verification (section 9) is gated on a running test Bench and a browser;
neither exists in this environment today, so those tasks stay unchecked
until the owner provides them, mirroring the standing Task 16.3 pattern.

**Hard prohibitions.** No DocType schema change, no migration, no new
Python or JS dependency, no second UI framework. The browser envelope
gains no new field: the Desk client sends only `question` and
`conversation_id`. The response-field allowlist, size bounds, CSRF and
forged-field refusals are unchanged. `erpnext_read.py`, `audit.py` and
`doctype_meta.py` are not modified. `AGENTS.md`, `.agents/` and
`skills-lock.json` carry pre-existing uncommitted owner work (the
design-skills setup) and SHALL NOT be modified by any task; the canonical
Midnight Signal tokens live in the tracked
`docs/UI_VISUAL_SPEC_updated.md`, not in the gitignored theme skill. No
production-write, cloud-consent or release claim is made by any task.

All source paths are repository-relative.

## 1. Backend — conversation listing

- [x] 1.1 Add `conversations.list_for_user(user, site, limit=50)` returning
      `{id, created, snippet}` for the owner's conversations on the site,
      most recent first, with snippet derived from the first user turn
      (empty when none); enforce owner+site exactly like `get_owned_doc`;
      pure helpers stay unit-testable without Frappe
- [x] 1.2 Verify with tests: only the owner's rows are returned; another
      user's rows never appear; rows from another site never appear; the
      limit is enforced; a conversation with no user turn yields an empty
      snippet; malformed/oversized content cannot crash the listing
- [x] 1.3 Add the whitelisted `api.list_conversations()` following the
      existing method discipline: `_refuse_extra_fields`, `_gateway_context`,
      bounded result, sanitized failures; no audit claim is added (own-list
      is not an audited surface today)
- [x] 1.4 Verify with gateway tests: guest refused; extra form fields
      refused; the result carries only the caller's conversations; a
      gateway configuration error produces the standard sanitized throw

## 2. Backend — inference streaming

- [x] 2.1 Record the verified realtime room behavior in the change's
      verification notes — `publish_realtime(..., user=U)` targets the
      `user:{U}` room (the authenticated user's private room) and the
      socket.io connection is namespaced per site — then verify the one
      remaining unknown against the installed Frappe 16.31.0 source:
      `after_commit` semantics for events published mid-request. If
      mid-request publishing proves impossible, stop and record the
      degraded design (buffered delivery) with the owner before writing
      the relay
- [x] 2.2 Add a streaming mode to the answer generation path
      (`rag/generator.py`): stream the completion via litellm
      `stream=True`; run the existing egress check before the call;
      keep citation/grounding gates unchanged — a triggered rewrite is
      emitted as one corrected full-answer replacement after the gates
      pass; a stream failure falls back to the buffered path
- [x] 2.3 Add the streaming branch to the existing `/orchestrate` route
      (`service/main.py`), keeping it the only upstream route: when the
      request carries the server-constructed
      `Accept: application/x-ndjson` header, respond with
      newline-delimited JSON events `delta`, optional single `replace`,
      `final`; the `final` event carries the exact `OrchestrateResponse`
      payload; without the header, and for the read-request branch and
      error paths regardless of the header, callers receive today's JSON
      byte-compatibly; bound the stream (max ~512 deltas, total text
      within the existing response size bound) and degrade to buffered on
      breach
- [x] 2.4 Verify with tests (mocked transport/provider): event sequence
      shape; gates producing exactly one `replace`; egress still checked;
      read-request turns never stream; bound breach degrades to buffered;
      callers without the streaming header receive today's response
      byte-compatibly; no change to the
      recorded telemetry fields

## 3. Backend — gateway realtime relay

- [x] 3.1 In `api.ask()`, send the same bounded `/orchestrate` request
      with the server-constructed `Accept: application/x-ndjson` header
      for conversation turns (constructed server-side; never a browser
      field — the form-field allowlist and header handling are
      unchanged), relay deltas via `frappe.publish_realtime` to the
      session user's room (`nexmate_chat_delta`: conversation id, event
      kind, bounded text), assemble the full answer, keep the existing
      final-response validation/allowlist/persistence exactly as today,
      emit the terminal event only after the final payload validates, and
      return the normal response
- [x] 3.2 Fail safe: on any stream failure — including after deltas were
      already published — re-request the turn over the buffered path; the
      buffered response is authoritative (validated against the allowlist
      and persisted exactly as today), and a reconcile event tells the
      client to replace or discard the already-rendered deltas; a
      validation failure after deltas were published emits an error event
      and persists nothing; stateless turns (no conversation id) use
      buffered delivery
- [x] 3.3 Verify with tests (mocked realtime + mocked upstream): deltas
      published only to the requesting user; no secret/credential/scope in
      any event; final response still validated against the allowlist and
      persisted once; assistant turn appended exactly once; a mid-stream
      failure re-requests the buffered path and that response is
      authoritative (rendered deltas reconciled or discarded); allowlist
      violation emits error and persists
      nothing; the response returned to the browser is identical in shape
      to today's

## 4. Frontend — bundle rebuild (Desk product surface)

- [x] 4.1 Restructure the bundle around the NexMate root: full-height
      right-side drawer (440px default, viewport-constrained, resizable,
      ≥80vw cap), documented z-index scale with concrete values recorded
      (final numbers confirmed against the installed Desk under task 9.2)
- [x] 4.2 Desk entry point: inspect the installed Desk navbar/chrome DOM;
      add an accessible launcher (icon + accessible name, keyboard
      operable) that opens the drawer; remove the floating `#cp-toggle`
      in Desk mode; keep the toggle only in the preview fixture; record
      the injection point used and any fallback behavior
- [x] 4.3 Header: NexMate wordmark + signal mark (inline SVG, no emoji),
      history, expand/restore, new chat, theme toggle (moon/sun), close;
      accessible names, hover/focus states, Escape-to-close with focus
      restoration; nested-dialog Escape precedence respected
- [x] 4.4 New chat: always ensures a new owned conversation through
      `start_conversation` — when no owned conversation exists it creates
      one, and no reset request is issued in that case; clears the local
      view; never calls `reset_conversation`; duplicate submission guard
      preserved
- [x] 4.5 History surface: fetch `list_conversations` on open, render
      bounded entries (date + snippet) through the escape-first renderer,
      select → `get_conversation` restore into the drawer showing only
      the bounded window (copy must not imply full history; pagination is
      deferred), client-side search filter over the fetched list,
      explicit per-entry delete with confirmation → `reset_conversation`,
      real loading/empty/error states, no fabricated entries; keyboard
      navigation and focus handling
- [x] 4.6 Conversation area: user right-aligned bubble, assistant plain
      left text, preserved markdown/code/citations/confidence/route/
      version rendering, preserved diff and write approval cards (stale
      card behavior unchanged), streaming display state, low/no-match and
      error banners unchanged in meaning
- [x] 4.7 Realtime rendering: subscribe via `frappe.realtime` when
      available; render deltas as display-only append through the
      escape-first renderer (never raw HTML); apply at most one
      `replace`; reconcile on the final response; unsubscribe on
      conversation switch/new chat; ignore events for non-active
      conversations; fall back to buffered rendering when realtime is
      unavailable
- [x] 4.8 Stop control: send ↔ stop swap during generation; stop aborts
      the in-flight fetch/subscription and discards the partial view; the
      final response, if it still arrives, is not rendered after stop
      except as the persisted transcript on reload
- [x] 4.9 Message actions: copy (existing clipboard helper) and
      regenerate (re-send the stored user question through the normal
      Desk path) on assistant answers; no share/attachment/voice/vote/
      model-switcher controls rendered anywhere
- [x] 4.10 Composer: floating rounded field, placeholder "Ask anything
      about ERPNext...", auto-grow with internal scroll cap, Enter/
      Shift+Enter, whitespace-only guard, capability pill (server-derived
      mode, non-selectable, tooltip "Assigned by your Frappe roles"),
      send/stop states; composer never hides the last message
- [x] 4.11 Preview parity: the preview fixture renders the same surface
      statelessly (buffered delivery, no realtime), keeping both harness
      fixtures meaningful; the floating test toggle remains only outside
      Desk

## 5. Frontend — styles

- [x] 5.1 Rebuild `copilot.css` on the Midnight Signal tokens recorded
      canonically in `docs/UI_VISUAL_SPEC_updated.md` (this change updates
      that tracked spec with the full light/dark token table; the
      `nexmate-theme` skill is the working reference): `--nx-` variables
      for both themes under the NexMate root, dark attribute override, no
      `:root`/global/Frappe-selector redefinition, theme toggle scoped to
      NexMate only
- [x] 5.2 Drawer/composer/message/action-row/history/search styles per
      the canonical visual spec (spacing scale, radii hierarchy, hairline
      borders, restrained motion, ease-out slide, reduced-motion
      fallbacks)
- [x] 5.3 Accessibility pass: AA contrast both themes (record measured
      pairs), visible focus indicators, icon-only control names, touch
      target sizes, narrow-viewport layout, no color-only status
      signaling
- [x] 5.4 Static CSS-source scoping assertions in the Node harness over
      the stylesheet source (the stub DOM cannot exercise computed
      styles): every selector is scoped under the NexMate root/classes,
      no `:root`/`body`/element-global or Desk-component selectors exist,
      and any exception is recorded; live stacking/leakage checks (Frappe
      dialogs above the drawer, no Desk style change) belong to task 9.2
      and are not claimed from the stub DOM

## 6. Tests — Node harness

- [x] 6.1 Update the Desk fixture suite for the new surface: header
      actions present and wired; new chat issues start-and-continue only
      (a start request always happens, and no reset call is ever issued
      from new chat — including when no owned conversation exists);
      history open → list → select → transcript restore through Frappe
      methods only; explicit delete requires confirmation and calls reset
      once; search issues no request
- [x] 6.2 Realtime harness cases: deltas render as display-only;
      `replace` swaps the full text once; final response reconciles;
      events for other conversations ignored; realtime unavailable →
      buffered fallback; stop discards in-flight view and suppresses late
      render; no browser→inference connection ever attempted (fixture
      asserts the existing guarantee)
- [x] 6.3 Hostile-input cases: a hostile history snippet, a hostile
      restored turn and a hostile streamed delta (script tags, event
      handlers, `img onerror`) all render inert through the escape-first
      renderer with no script execution and no unexpected DOM, asserted
      for all three channels
- [x] 6.4 Keep every still-valid existing assertion (Desk-only-Frappe,
      forged-field refusal at the client boundary, sanitized failures,
      stale-card safety, preview statelessness); rewrite only assertions
      this change intentionally retires (start-fresh reset behavior), and
      list them explicitly — none weakened silently
- [x] 6.5 `node --check` the bundle and full harness green

## 7. Documentation and decision ledger

- [x] 7.1 Update `docs/UI_SPEC.md`: mark the visual direction superseded
      by the canonical `docs/UI_VISUAL_SPEC_updated.md` (updated by this
      change), update layout/history/new-chat semantics, keep standing
      interaction rules that still hold
- [x] 7.2 Update/supersede `docs/UI_VISUAL_SPEC_updated.md` (the
      committed canonical visual reference): replace the blue direction
      with the Midnight Signal direction and the full tracked token
      table (light + dark), noting the `nexmate-theme` skill as working
      reference; `AGENTS.md` is deliberately not modified — the committed
      authority chain keeps working because the canonical document itself
      is updated
- [x] 7.3 Update `README.md` and `DEVELOPMENT.md`: the Desk drawer with
      its navbar entry as the product surface, the new whitelisted
      method, the streaming trigger (server-constructed `Accept` header;
      socket.io prerequisite) and the buffered fallback behavior
- [x] 7.4 Add the `DECISIONS.md` ADR: X-style drawer adoption, streaming
      via Frappe realtime, new-chat-preserves-history (superseding the
      start-fresh-reset wording), the canonical-visual-spec update, and
      the deferred features list with reasons
- [x] 7.5 Update `progress/CURRENT.md`, `progress/JOURNAL.md`,
      `progress/BLOCKERS.md` (streaming/restore rows move from
      missing to delivered-offline with the bounded-window limitation
      recorded; real-browser verification stays open)

## 8. Validation

- [x] 8.1 `openspec validate x-style-desk-chat-ui --strict` valid;
      `--changes` and `--specs` pass
- [x] 8.2 Full Python suite green (existing count + new listing/stream/
      relay tests, zero failures); Node harness green (updated counts
      recorded); `git diff --check` clean
- [x] 8.3 Secret/credential scan over the diff: no key, token, path or
      personal information in bundle, CSS or backend changes

## 9. Live verification on the test Bench (gated — needs owner environment)

- [x] 9.1 Owner starts the `frappe_docker_copilot_test-*` compose stack
      (all containers currently stopped) with the socketio/websocket
      services enabled, and approves running the updated app on the test
      site; record the approval before proceeding
- [x] 9.2 Deploy the rebuilt bundle + backend to the test Bench
      (`bench build`, restart), then verify in a real browser: the drawer
      opens from the Desk navbar entry (floating toggle absent) with the
      five header actions; both themes render with no Desk leakage and
      Frappe dialogs stack above the drawer per the recorded scale (live
      stacking/leakage check); history lists only the session user's
      threads; switching restores a transcript; new chat preserves the
      prior thread; explicit delete removes only the confirmed thread
- [ ] 9.3 Streaming live: **BLOCKED — Ollama unreachable (http=000 at the configured OLLAMA_BASE_URL from WSL and from inside the container); socket connected and subscription verified; per owner instruction not checked.** an answer streams incrementally to the asking
      user only; a second authenticated user conversing in their own
      session receives only their own events and none of the first
      user's (and vice versa); stop discards the view and reload matches
      the persisted transcript; with the websocket container stopped,
      chat still works via buffered delivery
- [ ] 9.4 Regression live: **BLOCKED — generation-dependent paths cannot be meaningfully verified without a reachable model; offline suites cover them. Not checked.** ERPNext business read and developer metadata
      paths still behave per the U5/metadata matrices; employee
      capability sees the employee surface with no metadata dispatch;
      approval/diff cards still deny stale handlers
- [x] 9.5 Record dated evidence (environment, versions, limitations,
      next gate) in the change's verification notes and update
      `progress/` files; unchecked live items stay explicitly unchecked
