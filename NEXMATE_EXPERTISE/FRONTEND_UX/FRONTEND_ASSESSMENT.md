# Frontend Assessment

**Date:** 2026-12-04
**Scope:** `frappe_app/frontend/` at `a2c7a0e`.
**Status:** V for source/test inspection; P for external frontend standards; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Stack

Vue 3.5.46, TypeScript 5.9.3, Vite 8.4.0, Vitest 5.1.2, jsdom 31.0.1, `@vue/test-utils` 2.6.0, Yarn 1.22.22 (`frappe_app/package.json`; V). No router, Pinia, Tailwind or markdown library; the dependency surface is deliberately small.

## Architecture

- Single mount guard on `#cp-root` (`src/main.ts`), so repeated Frappe route injection cannot double-mount.
- Module-level singleton `createChatStore()` with one reactive state object and computed selectors (`services/chatStore.ts:171-263`). Side-effect state (stream buffer, timers, realtime unsubscribe, in-flight start, model sequence) lives in closure variables, not the reactive state.
- Components consume `useChatStore()` directly (service locator); `App.vue` is the shell, `Message.vue` renders turns, `Composer.vue` input, `HistoryPanel.vue` history, `ProviderSettings.vue` BYOK, `WriteProposalCard.vue` read-only proposal.
- Streaming: `ask` POST → realtime `nexmate_chat_delta` events → buffer/flush (rAF or 100ms) → final HTTP body reconciles; a `replace` event upgrades partial text to Markdown. The final response remains authoritative (`chatStore.ts:467-584`, `:698-797`).
- Interruption matrix: provider error vs stream interruption vs stale response is explicitly tracked and tested (`chatStore.ts:547-584`; `tests/streaming.spec.ts`).
- Turn supersession: a `conversationToken` invalidates stale starts/responses; `ensureNewConversation` dedupes in-flight starts (`chatStore.ts:602-629`, `:673`).

## Security posture

**Strong:**

- Exactly one `v-html` sink: `MarkdownBody.vue:36`, audited as the single raw-HTML boundary. No `innerHTML`/`insertAdjacentHTML`/`document.write` in `src/` (V: grep).
- `lib/markdown.ts` is escape-first: HTML escaping before regex formatting, placeholder-protected code blocks, `https?:`-only links, `rel="noopener noreferrer"`, table bounds (`lib/markdown.ts:17-192`; V). Hostile cases are tested in `tests/markdown-security.spec.ts`.
- Browser never holds the service key and never calls inference on Desk; only same-origin `/api/method/erpnext_ai_copilot.api.*` with CSRF (`services/gateway.ts:110-125`; V). The preview path is explicit and dev-only.
- Proposal card is display-only; `lib/writeProposal.ts` is a fail-closed exact-key validator; no approval/execution controls (`WriteProposalCard.vue:132-142`; V).
- BYOK key is a write-only password field; `has_key` is a boolean; the key is never echoed (`ProviderSettings.vue`, `types.ts`; V).
- Errors are sanitized in Desk: fixed strings for network failures; only `detail`/`message` from a body (`gateway.ts:45-64`, `:193-196`; V).

**Residual:**

- Settings actions surface `err.message` directly (`chatStore.ts:1211-1301`; V). These are Frappe responses; a server error could carry operator detail. Map to fixed strings.
- The legacy IIFE (`public/legacy/copilot.legacy.js`) has raw `innerHTML` sinks and is still shipped/reachable via `preview.html?legacy=1`; it is excluded from the assets manifest. Retire or gate it.
- The preview page allows `/tools/apply_edit` with `confirmed:true`; it is a development fixture, not a Desk path. Do not expose it in production.

## Verified bugs

### FE-01 — Duplicate message ids after consecutive errors (V, MEDIUM)

`appendError` allocates `id: last?.id || nextMessageId++` (`chatStore.ts:946-961`). If the last message is not an assistant message, it pushes a new error with the **previous** message's id. Two consecutive errors therefore produce duplicate `:key` values in `App.vue`'s message loop. Vue's behavior with duplicate keys is undefined/undefined-ish; at minimum it warns and can patch the wrong node.

**Fix:** always allocate `nextMessageId++` for a pushed error; merge by replace only for an assistant message.

### FE-02 — Delete-while-streaming can resurrect a deleted thread (V, MEDIUM)

`deleteConversation` lacks the `busy || streaming` guard used by `selectConversation` (`chatStore.ts:1127-1145` vs `:1099`). Deleting the active conversation mid-stream splices messages, calls `ensureNewConversation()` without bumping `conversationToken`, and lets the in-flight response overwrite `conversationId` and persist it (`chatStore.ts:738-740`, `:298-303`). The deleted thread can reappear.

**Fix:** refuse delete while busy/streaming, or abort and bump the token before opening a new thread.

### FE-03 — Preview Stop does not cancel the fetch (V, LOW/MEDIUM)

`chatRequest` does not pass the abort signal to `post()` in preview mode; Desk abort works because the Frappe call is a fetch with a signal. The preview Stop converts UI state but the upstream request continues. Thread the signal through `post()`.

### FE-04 — Hidden modal can suppress drawer shortcuts (V code, H impact)

`nativeModalOpen()` matches `.modal-dialog` as well as visible classes (`App.vue:160-168`). Bootstrap keeps modal markup in the DOM when hidden; a hidden modal can permanently block outside-click close, Alt+/ and Escape handling. Check visibility (`.modal.show`/backdrop) instead.

### FE-05 — Retry after an error loses the stream status/Retry affordance (V, LOW)

`appendError` converts the assistant message to `role:"error"`; `retryAnswer` later passes it to `askOrchestrate`, but `StreamStatus` renders only in the assistant branch (`Message.vue:224-228`). A failed retry can leave no retry button. Normalize the role on retry.

## Accessibility and UX

See `FRONTEND_UX/ACCESSIBILITY_AND_SECURITY.md`. Summary: strong dialog/inert/focus-restore work; gaps are no focus trap, menu arrow-key handling, a delete button with `title` but no `aria-label`, no `aria-live` region for streaming/final answers, and no IME composition guard on Enter (`Composer.vue:83`).

## Test coverage

16 Vitest specs, 161 direct `it(` call sites (V; 150 literal descriptions, 11 parameterized), 3,472 lines. The suite covers streaming race matrices, conversation switching, markdown security, drawer geometry, provider settings, gateway contract, proposal card, asset plugin, IIFE load and CSS contract. It is unusually good for a Desk widget.

Limits: fetch is a hand-rolled `ResponseLike`, jsdom has no layout, `matchMedia` is always false, `confirm` defaults true, rAF is a macrotask, and realtime transport is stubbed. Real-browser/Bench behavior remains unverified (consistent with `ARCHITECTURE.md`).

## Recommendations (R, ordered)

1. Fix FE-01 and FE-02; add regression tests.
2. Map settings errors to fixed strings; add a poisoned-server-error test.
3. Add a focus trap and menu keyboard handling; add `aria-live="polite"` for streaming/completion.
4. Add an IME composition guard on Enter.
5. Retire the legacy IIFE or move it out of the shipped assets.
6. Add a real-browser smoke test (Playwright) in the release pipeline; jsdom is not Desk.
7. Consider i18n only when a second locale is required; do not add a framework speculatively.

## Evidence limits

- The local Vitest suite, typecheck and Vite build were run on 2026-12-04 (178/178, clean, clean), but no real browser/Desk was available. jsdom behavior is not Desk behavior.
- Frontend code and test assertions are V; runtime behavior in a real Desk is not.
- The subagent's 177-case count includes parameterized/expanded cases; the direct call-site count is 161. Record the counting method in test evidence.
