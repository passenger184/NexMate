# Change A → Vue parity map

Phase 0 planning artifact, completed in Phase 2. The 138 check names below were extracted from the real `frappe_app/public/js/copilot.bundle.test.js` run on 2026-11-29. Every row is now `ported` to a Vue/Vitest test that passes (2026-11-29); no row was retired.

Status semantics:
- `planned`: destination identified; implementation and verification pending.
- `ported`: equivalent Vue/Vitest test implemented and green.
- `merged`: covered by a stronger combined test, with the original assertion named.
- `retired + reason`: observable behavior intentionally removed by owner decision; forbidden without written approval.

All 138 rows are `ported`. The legacy IIFE and its 138-check harness were retained through Phase 2 and removed on 2026-12-05 (task 2.15); the parity map remains the evidence that the Vue build covers every legacy behavior.

| # | Current check name | Destination test file | New test name | Status |
|---:|---|---|---|---|
| 1 | panel starts closed | `frontend/tests/preview.spec.ts` | panel starts closed | ported |
| 2 | toggle opens panel | `frontend/tests/preview.spec.ts` | toggle opens panel | ported |
| 3 | empty state chips present | `frontend/tests/preview.spec.ts` | empty state chips present | ported |
| 4 | history dates render human-readable, never raw ISO | `frontend/tests/message-rendering.spec.ts` | history dates render human-readable, never raw ISO | ported |
| 5 | confidence is checkmark row, not badge or banner | `frontend/tests/message-rendering.spec.ts` | confidence is checkmark row, not badge or banner | ported |
| 6 | route chip has no middle dot | `frontend/tests/message-rendering.spec.ts` | route chip has no middle dot | ported |
| 7 | no middle dots anywhere | `frontend/tests/message-rendering.spec.ts` | no middle dots anywhere | ported |
| 8 | pills carry [n] path in mono | `frontend/tests/message-rendering.spec.ts` | pills carry [n] path in mono | ported |
| 9 | http pill renders as link | `frontend/tests/message-rendering.spec.ts` | http pill renders as link | ported |
| 10 | version line comma-joined | `frontend/tests/message-rendering.spec.ts` | version line comma-joined | ported |
| 11 | code block has copy button | `frontend/tests/message-rendering.spec.ts` | code block has copy button | ported |
| 12 | no uppercase-tracking styles inline | `frontend/tests/message-rendering.spec.ts` | no uppercase-tracking styles inline | ported |
| 13 | pills precede confidence row in DOM order | `frontend/tests/message-rendering.spec.ts` | pills precede confidence row in DOM order | ported |
| 14 | answer actions row offers copy and regenerate | `frontend/tests/message-rendering.spec.ts` | answer actions row offers copy and regenerate | ported |
| 15 | diff rows carry gutter spans | `frontend/tests/message-rendering.spec.ts` | diff rows carry gutter spans | ported |
| 16 | write-card title not uppercased | `frontend/tests/message-rendering.spec.ts` | write-card title not uppercased | ported |
| 17 | approve adds sweep + committed ref | `frontend/tests/message-rendering.spec.ts` | approve adds sweep + committed ref | ported |
| 18 | write card shows lowercase mono action | `frontend/tests/message-rendering.spec.ts` | write card shows lowercase mono action | ported |
| 19 | server error shows HTTP detail only | `frontend/tests/message-rendering.spec.ts` | server error shows HTTP detail only | ported |
| 20 | send is icon-only accent arrow, not a filled Send button | `frontend/tests/message-rendering.spec.ts` | send is icon-only accent arrow, not a filled Send button | ported |
| 21 | header title shows the NexMate product name | `frontend/tests/message-rendering.spec.ts` | header title shows the NexMate product name | ported |
| 22 | no orange/teal/rust hexes or second accent anywhere served | `frontend/tests/message-rendering.spec.ts` | no orange/teal/rust hexes or second accent anywhere served | ported |
| 23 | low confidence is quiet inline danger row | `frontend/tests/message-rendering.spec.ts` | low confidence is quiet inline danger row | ported |
| 24 | nested bullets produce a nested list, not a flat one | `frontend/tests/message-rendering.spec.ts` | nested bullets produce a nested list, not a flat one | ported |
| 25 | no blank filler paragraphs around lists | `frontend/tests/message-rendering.spec.ts` | no blank filler paragraphs around lists | ported |
| 26 | ordered items keep their order in one list | `frontend/tests/message-rendering.spec.ts` | ordered items keep their order in one list | ported |
| 27 | short input is sent to the backend, not blocked | `frontend/tests/message-rendering.spec.ts` | short input is sent to the backend, not blocked | ported |
| 28 | no length-validation note appears | `frontend/tests/message-rendering.spec.ts` | no length-validation note appears | ported |
| 29 | CSS defines no global element or :root selectors | `frontend/tests/css-contract.spec.ts` | CSS defines no global element or :root selectors | ported |
| 30 | Core drawer rules are scoped under the NexMate root | `frontend/tests/css-contract.spec.ts` | Core drawer rules are scoped under the NexMate root | ported |
| 31 | No unscoped #cp-* rule blocks outside the root | `frontend/tests/css-contract.spec.ts` | No unscoped #cp-* rule blocks outside the root | ported |
| 32 | Dark theme is the NexMate attribute, never the Desk theme | `frontend/tests/css-contract.spec.ts` | Dark theme is the NexMate attribute, never the Desk theme | ported |
| 33 | Reduced motion is honored | `frontend/tests/css-contract.spec.ts` | Reduced motion is honored | ported |
| 34 | Preview launcher exception uses explicit literals (it sits outside the root) | `frontend/tests/css-contract.spec.ts` | Preview launcher exception uses explicit literals (it sits outside the root) | ported |
| 35 | Desk auto-starts an owned conversation on load | `frontend/tests/drawer-shell.spec.ts` | Desk auto-starts an owned conversation on load | ported |
| 36 | Desk opens from the persistent floating launcher (floating toggle absent) | `frontend/tests/drawer-shell.spec.ts` | Desk opens from the persistent floating launcher (floating toggle absent) | ported |
| 37 | Desk launcher is visible while the drawer is closed | `frontend/tests/drawer-shell.spec.ts` | Desk launcher is visible while the drawer is closed | ported |
| 38 | Desk entry opens the drawer | `frontend/tests/drawer-shell.spec.ts` | Desk entry opens the drawer | ported |
| 39 | Desk launcher hides while the drawer is open | `frontend/tests/drawer-shell.spec.ts` | Desk launcher hides while the drawer is open | ported |
| 40 | Desk header has history, expand, new chat, more and close actions | `frontend/tests/drawer-shell.spec.ts` | Desk header has history, expand, theme, settings and close actions | ported |
| 41 | Capability control is a visible text pill in the composer footer | `frontend/tests/capability-pill.spec.ts` | Capability control is a visible text pill in the composer footer | ported |
| 42 | Desk capability pill lives in the composer, labeled from boot | `frontend/tests/capability-pill.spec.ts` | Desk capability pill lives in the composer, labeled from boot | ported |
| 43 | Desk capability dropdown explains without offering a switch | `frontend/tests/capability-pill.spec.ts` | Desk capability dropdown explains without offering a switch | ported |
| 44 | Desk theme toggle switches NexMate theme only and persists | `frontend/tests/drawer-shell.spec.ts` | Desk theme toggle switches NexMate theme only and persists | ported |
| 45 | Desk settings icon opens the provider settings panel | `frontend/tests/provider-settings.spec.ts` | Desk settings icon opens the provider settings panel | ported |
| 46 | Desk settings lists provider connections and no key | `frontend/tests/provider-settings.spec.ts` | Desk settings lists provider connections and no key | ported |
| 47 | Desk model selector groups enabled models by connection | `frontend/tests/provider-settings.spec.ts` | Desk model selector groups enabled models by connection | ported |
| 48 | Desk disabled model is absent from the composer selector | `frontend/tests/provider-settings.spec.ts` | Desk disabled model is absent from the composer selector | ported |
| 49 | Desk provider picker offers the full preset matrix | `frontend/tests/provider-settings.spec.ts` | Desk provider picker offers the full preset matrix | ported |
| 50 | Desk provider card opens a fixed-provider connection form | `frontend/tests/provider-settings.spec.ts` | Desk provider card opens a fixed-provider connection form | ported |
| 51 | Desk settings key field is write-only and empty | `frontend/tests/provider-settings.spec.ts` | Desk settings key field is write-only and empty | ported |
| 52 | Desk save sends the key only to the Frappe save method | `frontend/tests/provider-settings.spec.ts` | Desk save sends the key only to the Frappe save method | ported |
| 53 | Desk key is not sent by listing or chat later | `frontend/tests/provider-settings.spec.ts` | Desk key is not sent by listing or chat later | ported |
| 54 | Desk connection offers Test & Sync Models | `frontend/tests/provider-settings.spec.ts` | Desk connection offers Test & Sync Models | ported |
| 55 | Desk Test & Sync reports Connected and model count | `frontend/tests/provider-settings.spec.ts` | Desk Test & Sync reports Connected and model count | ported |
| 56 | Desk model selector calls the owner-checked activate method | `frontend/tests/provider-settings.spec.ts` | Desk model selector calls the owner-checked activate method | ported |
| 57 | Desk settings close returns to chat | `frontend/tests/provider-settings.spec.ts` | Desk settings close returns to chat | ported |
| 58 | Desk employee chat uses only Frappe gateway | `frontend/tests/gateway-contract.spec.ts` | Desk employee chat uses only Frappe gateway | ported |
| 59 | Desk employee chat sends question/conversation only | `frontend/tests/gateway-contract.spec.ts` | Desk employee chat sends question/conversation only | ported |
| 60 | Desk synchronizes server-derived employee capability | `frontend/tests/gateway-contract.spec.ts` | Desk synchronizes server-derived employee capability | ported |
| 61 | Desk developer chat uses only Frappe gateway | `frontend/tests/gateway-contract.spec.ts` | Desk developer chat uses only Frappe gateway | ported |
| 62 | Desk developer chat sends question/conversation only | `frontend/tests/gateway-contract.spec.ts` | Desk developer chat sends question/conversation only | ported |
| 63 | Desk synchronizes server-derived developer capability | `frontend/tests/gateway-contract.spec.ts` | Desk synchronizes server-derived developer capability | ported |
| 64 | Desk refuses /read bare locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /read bare locally | ported |
| 65 | Desk refuses /read with arguments locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /read with arguments locally | ported |
| 66 | Desk refuses /search bare locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /search bare locally | ported |
| 67 | Desk refuses /search with arguments locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /search with arguments locally | ported |
| 68 | Desk refuses /explain bare locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /explain bare locally | ported |
| 69 | Desk refuses /explain with arguments locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /explain with arguments locally | ported |
| 70 | Desk refuses /edit bare locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /edit bare locally | ported |
| 71 | Desk refuses /edit with arguments locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /edit with arguments locally | ported |
| 72 | Desk refuses /newdoc bare locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /newdoc bare locally | ported |
| 73 | Desk refuses /newdoc with arguments locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /newdoc with arguments locally | ported |
| 74 | Desk refuses /editdoc bare locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /editdoc bare locally | ported |
| 75 | Desk refuses /editdoc with arguments locally | `frontend/tests/desk-command-refusal.spec.ts` | Desk refuses /editdoc with arguments locally | ported |
| 76 | Desk renderEditCard has no executable approve or reject controls | `frontend/tests/approval-cards.spec.ts` | Desk renderEditCard has no executable approve or reject controls | ported |
| 77 | Desk renderWriteCard has no executable approve or reject controls | `frontend/tests/approval-cards.spec.ts` | Desk renderWriteCard has no executable approve or reject controls | ported |
| 78 | Desk new chat starts a new owned thread and never resets the old one | `frontend/tests/conversation.spec.ts` | Desk new chat starts a new owned thread and never resets the old one | ported |
| 79 | Desk HTTP failure is sanitized without FastAPI fallback | `frontend/tests/conversation.spec.ts` | Desk HTTP failure is sanitized without FastAPI fallback | ported |
| 80 | Desk network failure is sanitized without FastAPI fallback | `frontend/tests/conversation.spec.ts` | Desk network failure is sanitized without FastAPI fallback | ported |
| 81 | Desk invalid JSON failure is sanitized without FastAPI fallback | `frontend/tests/conversation.spec.ts` | Desk invalid JSON failure is sanitized without FastAPI fallback | ported |
| 82 | Desk invalid envelope failure is sanitized without FastAPI fallback | `frontend/tests/conversation.spec.ts` | Desk invalid envelope failure is sanitized without FastAPI fallback | ported |
| 83 | Desk new chat while success is pending starts a fresh thread without reset | `frontend/tests/conversation.spec.ts` | Desk new chat while success is pending starts a fresh thread without reset | ported |
| 84 | Desk next chat uses fresh ID before old success settles | `frontend/tests/conversation.spec.ts` | Desk next chat uses fresh ID before old success settles | ported |
| 85 | Desk ignores stale success including state, UI and busy cleanup | `frontend/tests/conversation.spec.ts` | Desk ignores stale success including state, UI and busy cleanup | ported |
| 86 | Desk stale success cannot unblock a pending fresh request | `frontend/tests/conversation.spec.ts` | Desk stale success cannot unblock a pending fresh request | ported |
| 87 | Desk fresh response remains usable after stale success | `frontend/tests/conversation.spec.ts` | Desk fresh response remains usable after stale success | ported |
| 88 | Desk new chat while failure is pending starts a fresh thread without reset | `frontend/tests/conversation.spec.ts` | Desk new chat while failure is pending starts a fresh thread without reset | ported |
| 89 | Desk next chat uses fresh ID before old failure settles | `frontend/tests/conversation.spec.ts` | Desk next chat uses fresh ID before old failure settles | ported |
| 90 | Desk ignores stale failure including state, UI and busy cleanup | `frontend/tests/conversation.spec.ts` | Desk ignores stale failure including state, UI and busy cleanup | ported |
| 91 | Desk stale failure cannot unblock a pending fresh request | `frontend/tests/conversation.spec.ts` | Desk stale failure cannot unblock a pending fresh request | ported |
| 92 | Desk fresh response remains usable after stale failure | `frontend/tests/conversation.spec.ts` | Desk fresh response remains usable after stale failure | ported |
| 93 | Desk restores only the owner's thread on reload | `frontend/tests/conversation.spec.ts` | Desk restores only the owner's thread on reload | ported |
| 94 | Desk falls back to a fresh owned thread when restore is refused | `frontend/tests/conversation.spec.ts` | Desk falls back to a fresh owned thread when restore is refused | ported |
| 95 | History lists only the fetched conversations with snippets | `frontend/tests/conversation.spec.ts` | History lists only the fetched conversations with snippets | ported |
| 96 | History entries are keyboard-selectable (focusable, Enter/Space) | `frontend/tests/conversation.spec.ts` | History entries are keyboard-selectable (focusable, Enter/Space) | ported |
| 97 | History search filters locally without a request | `frontend/tests/conversation.spec.ts` | History search filters locally without a request | ported |
| 98 | Selecting a conversation restores its transcript and becomes active | `frontend/tests/conversation.spec.ts` | Selecting a conversation restores its transcript and becomes active | ported |
| 99 | Delete without confirmation issues no request | `frontend/tests/conversation.spec.ts` | Delete without confirmation issues no request | ported |
| 100 | Confirmed delete calls reset once and removes the entry | `frontend/tests/conversation.spec.ts` | Confirmed delete calls reset once and removes the entry | ported |
| 101 | Deleting the active conversation clears the view and ensures the next thread | `frontend/tests/conversation.spec.ts` | Deleting the active conversation clears the view and ensures the next thread | ported |
| 102 | race fixture boots with the first owned thread | `frontend/tests/conversation.spec.ts` | race fixture boots with the first owned thread | ported |
| 103 | Desk send during pending new chat is deferred until the start resolves | `frontend/tests/conversation.spec.ts` | Desk send during pending new chat is deferred until the start resolves | ported |
| 104 | Desk send during new chat targets the new thread, never the old one | `frontend/tests/conversation.spec.ts` | Desk send during new chat targets the new thread, never the old one | ported |
| 105 | Desk drawer floats bottom-anchored and below the Frappe modal layer | `frontend/tests/drawer-shell.spec.ts` | Desk drawer floats bottom-anchored and below the Frappe modal layer | ported |
| 106 | Desk resize clamps to 360-560 via clampDrawerWidth | `frontend/tests/drawer-shell.spec.ts` | Desk resize clamps to 360-560 via clampDrawerWidth | ported |
| 107 | Desk drawer height clamps to 420..viewport-24 via clampDrawerHeight | `frontend/tests/drawer-shell.spec.ts` | Desk drawer height clamps to 420..viewport-24 via clampDrawerHeight | ported |
| 108 | Desk vertical resize handles exist; height persists in copilot.height | `frontend/tests/drawer-shell.spec.ts` | Desk vertical resize handles exist; height persists in copilot.height | ported |
| 109 | Desk restores the persisted drawer height at boot | `frontend/tests/drawer-shell.spec.ts` | Desk restores the persisted drawer height at boot | ported |
| 110 | Desk clamps an out-of-bounds stored height to viewport-24 | `frontend/tests/drawer-shell.spec.ts` | Desk clamps an out-of-bounds stored height to viewport-24 | ported |
| 111 | Desk pin defaults to unpinned and persists once toggled | `frontend/tests/drawer-shell.spec.ts` | Desk pin defaults to unpinned and persists once toggled | ported |
| 112 | Desk pin toggles to pinned and persists | `frontend/tests/drawer-shell.spec.ts` | Desk pin toggles to pinned and persists | ported |
| 113 | Desk pinned drawer ignores outside clicks | `frontend/tests/drawer-shell.spec.ts` | Desk pinned drawer ignores outside clicks | ported |
| 114 | Desk unpinned drawer minimizes on outside click, state intact | `frontend/tests/drawer-shell.spec.ts` | Desk unpinned drawer minimizes on outside click, state intact | ported |
| 115 | Desk launcher restores the minimized drawer | `frontend/tests/drawer-shell.spec.ts` | Desk launcher restores the minimized drawer | ported |
| 116 | Desk Alt+/ closes the open drawer | `frontend/tests/drawer-shell.spec.ts` | Desk Alt+/ closes the open drawer | ported |
| 117 | Desk Alt+/ reopens the drawer | `frontend/tests/drawer-shell.spec.ts` | Desk Alt+/ reopens the drawer | ported |
| 118 | Desk header truncates instead of overlapping at minimum width | `frontend/tests/drawer-shell.spec.ts` | Desk header truncates instead of overlapping at minimum width | ported |
| 119 | Desk restores the persisted scroll position per conversation | `frontend/tests/drawer-shell.spec.ts` | Desk restores the persisted scroll position per conversation | ported |
| 120 | Desk renders markdown tables inert | `frontend/tests/drawer-shell.spec.ts` | Desk renders markdown tables inert | ported |
| 121 | Desk renders streamed deltas as display-only text | `frontend/tests/streaming.spec.ts` | Desk renders streamed deltas as display-only text | ported |
| 122 | Desk replace event swaps the rendered stream once | `frontend/tests/streaming.spec.ts` | Desk replace event swaps the rendered stream once | ported |
| 123 | Desk legacy reconcile keeps the rendered partial | `frontend/tests/streaming.spec.ts` | Desk legacy reconcile keeps the rendered partial | ported |
| 124 | Desk ignores realtime events for other conversations | `frontend/tests/streaming.spec.ts` | Desk ignores realtime events for other conversations | ported |
| 125 | Desk final response reconciles the stream | `frontend/tests/streaming.spec.ts` | Desk final response reconciles the stream | ported |
| 126 | Desk stop control replaces send during generation | `frontend/tests/streaming.spec.ts` | Desk stop control replaces send during generation | ported |
| 127 | Desk stop discards the in-flight view | `frontend/tests/streaming.spec.ts` | Desk stop discards the in-flight view | ported |
| 128 | Desk late response after stop is not rendered | `frontend/tests/streaming.spec.ts` | Desk late response after stop is not rendered | ported |
| 129 | Desk provider error keeps the partial and explains the code | `frontend/tests/streaming.spec.ts` | Desk provider error keeps the partial and explains the code | ported |
| 130 | Desk failed turn still offers Retry after cleanup | `frontend/tests/streaming.spec.ts` | Desk failed turn still offers Retry after cleanup | ported |
| 131 | Desk Retry re-sends and renders the recovered answer | `frontend/tests/streaming.spec.ts` | Desk Retry re-sends and renders the recovered answer | ported |
| 132 | Desk gate off hides saved models from the composer selector | `frontend/tests/streaming.spec.ts` | Desk gate off hides saved models from the composer selector | ported |
| 133 | Desk gate off explains the administrator disabled models | `frontend/tests/streaming.spec.ts` | Desk gate off explains the administrator disabled models | ported |
| 134 | Desk without realtime falls back to the buffered answer | `frontend/tests/streaming.spec.ts` | Desk without realtime falls back to the buffered answer | ported |
| 135 | History snippets render hostile markup inert | `frontend/tests/markdown-security.spec.ts` | History snippets render hostile markup inert | ported |
| 136 | Streamed deltas render hostile markup inert | `frontend/tests/markdown-security.spec.ts` | Streamed deltas render hostile markup inert | ported |
| 137 | Restored turns render hostile markup inert | `frontend/tests/markdown-security.spec.ts` | Restored turns render hostile markup inert | ported |
| 138 | Desk fixture never contacts FastAPI | `frontend/tests/gateway-contract.spec.ts` | Desk fixture never contacts FastAPI | ported |

## Additional required tests

| New test | Destination | Status | Purpose |
|---|---|---|---|
| Hostile write-preview payload | `frontend/tests/write-preview.spec.ts` | ported | Prove `renderWriteCard()` no longer inserts raw JSON as HTML |
| Markdown URL scheme allowlist | `frontend/tests/markdown-security.spec.ts` | ported | Reject non-HTTP(S) links (`javascript:`, `data:`, `vbscript:`, `file:`) |
| Malformed/overbound tables | `frontend/tests/markdown-security.spec.ts` | ported | Preserve 50×12 bounds and plain-text fallback |
| Streaming batch flush | `frontend/tests/streaming.spec.ts` | ported | Preserve order with one rAF batch per burst |
| Long-answer performance fixture | `frontend/tests/streaming.spec.ts` | ported | Record `renderMarkdown` invocations (120 → 1) and jsdom cost; no Vue-render or frame-rate claim |
| Scoped subscription cleanup | `frontend/tests/gateway-contract.spec.ts` | ported | No realtime/listener leak after conversation switch/unmount; `effectScope`/`onScopeDispose` owns the realtime disposer |
| Error boundary | `frontend/tests/drawer-shell.spec.ts` | ported | Bounded UI, no raw stack trace |
| Focus and ARIA IDs | `frontend/tests/drawer-shell.spec.ts` | ported | Stable ids, unique document ids, focus handoff; `useId` names the composer hint relationship |
| Header restyle (owner-directed): expand releases the inline width | `frontend/tests/drawer-shell.spec.ts` | ported | `#cp-expand` toggles `.cp-expanded`; a width drag and only a width drag releases it |
| Header restyle (owner-directed): distinct pinned state | `frontend/tests/drawer-shell.spec.ts` | ported | `.cp-pinned` class + `aria-pressed` + accurate label; accent-filled chip in the CSS source |

Row 40 note (owner-directed header restyle, 2026-11-29): the `⋯` overflow menu
and the header `+` (New chat) were removed. Theme and Model settings are now
direct header buttons (`#cp-theme`, `#cp-settings-btn`); New chat moved to the
composer row as `#cp-fresh` and keeps the same id, label and `freshChat()`
action, so the new-chat behavior checks in `conversation.spec.ts` are
unchanged. Rows 44 and 45 run against the direct header buttons.
