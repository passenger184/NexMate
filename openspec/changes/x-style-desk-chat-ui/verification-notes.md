# Verification notes — x-style-desk-chat-ui

**Status:** offline implementation complete (tasks 1–8), including the
owner's six-point correction round below; live verification (task 9) gated
and unchecked — the test Bench compose stack is stopped and no browser
exists in this environment. Nothing committed; nothing pushed.

## Owner correction round (2026-11-28, post-first-verification)

Six fixes applied after the owner's review of the first offline run; full
re-run green afterwards (761 Python tests OK / 1 skipped; Node harness
exit 0 with 99 PASS checks; `node --check` clean; openspec strict valid,
changes 3/3, specs 14/14; `git diff --check` clean).

1. **New-chat race (blocker).** `startNewChat` now clears
   `S.conversationId` synchronously via a shared `ensureNewConversation()`
   helper, and `chatRequest` awaits the pending start before dispatching,
   reading `conversation_id` at dispatch time — a send made while the new
   start is pending lands on the NEW thread, never the old one. Harness
   race case: send before `start_conversation` resolves → no ask fires;
   after it resolves → exactly one ask carrying the new id, and no ask
   ever targeted the old thread.
2. **Stale docs (blocker).** `DEVELOPMENT.md` and `README.md`
   start-fresh-resets and disabled-mode-selector wording replaced with
   new-chat-preserves-history, the explicit confirmed delete, and the
   capability pill.
3. **Streaming scope (blocker/decision).** Amended to match the code (the
   owner's amend option): the spec's delivery requirement now says
   retrieval-grounded (RAG) answers stream and every other route
   (ERPNext payload, code/explain, conversational) delivers the complete
   response through the same protocol (zero deltas, then final), with a
   matching scenario; README, UI_SPEC and design D2 say the same. The ADR
   already recorded this split.
4. **History keyboard.** History entries are focusable (`tabindex=0`,
   `role=button`, `aria-label` from the snippet) and Enter/Space selects;
   harness case added. The DOM stub gained `setAttribute`/`getAttribute`
   and now escapes attribute values on serialization, matching real DOM
   serialization (this is what keeps the hostile-markup checks honest with
   the aria-label present).
5. **Preview toggle CSS.** `#cp-toggle` (outside the NexMate root) now uses
   explicit Midnight literals instead of undefined `--nx-` variables; a
   static check asserts the rule carries literals and no `var(--nx-`.
6. **Minor.** The terminal `done` event is now published only after the
   assistant turn is durably persisted (moved from `_consume_stream`'s
   final handler to `ask()`), and only for turns that actually used the
   NDJSON protocol (`buffered_ok` fallthrough publishes nothing).
   Deleting the active conversation now ensures a fresh owned conversation
   (same `ensureNewConversation` path), so the next send is never
   stateless; the harness asserts the trailing start request.

No production code was adjusted to make a test pass in this round; the two
test-side corrections were harness-fidelity fixes (store-key deletion
semantics and DOM attribute serialization), not weakened assertions.


## Task 2.1 — realtime room behavior (verified from source/docs, 2026-11-28)

Recorded findings used by the gateway relay:

- `frappe.publish_realtime(event, message, user=U)` publishes to the
  **`user:{U}` room** — the authenticated user's private room, allowed
  without extra permission checks (`docs.frappe.io/framework/user/en/api/realtime`;
  room table lists `user:{username}` as the per-user room). The relay in
  `api.py:_publish_stream_event` therefore passes `user=<session user>`
  only, so events cannot cross users.
- The socket.io connection is **namespaced per site**: Frappe runs a Node
  socketio process beside the web workers, and Python publishes over a
  Redis pub-sub channel that the realtime server republishes to connected
  clients of that site. Deltas therefore cannot cross sites.
- The client subscribes with `frappe.realtime.on(STREAM_EVENT, handler)`
  and unsubscribes symmetrically; the bundle additionally filters events
  by active conversation id (display-only until the ask response).
- **Residual, live-only:** the `after_commit` timing for events published
  mid-request on the installed Frappe 16.31.0 was NOT verifiable offline
  (the pinned source is inside the stopped test-Bench containers). The
  relay does not depend on it for correctness — the final validated
  response is authoritative and deltas are display-only — but task 9.3
  verifies observed delivery timing live. If mid-request publishing proves
  impossible there, the recorded degraded design (buffered delivery with
  the stream plumbing retained) applies.

## Offline evidence (2026-11-28)

| Check | Result |
|---|---|
| Full Python suite (`unittest discover -s tests`) | **761 tests OK (1 skipped, 0 failures)** — baseline 698, +63 additive |
| `tests/test_streaming.py` (new) | 13 tests OK: sink scoping (answer leg only), buffered-retry marking, egress-before-call, NDJSON event shapes, read-request/error control events, bound breach → error, header-only trigger |
| Gateway listing tests | owner-only rows, cross-user/cross-site drops, sanitized unavailability, guest + extra-field refusal, snippet bounds |
| Gateway relay tests | delta relay to the session user only, no secret in events, final validation/persist-once, mid-stream failure → buffered re-request + reconcile, truncated stream retry, contract violation after deltas → error + no assistant turn, read_request event → authorized round, publish-failure tolerance, bound breach → buffered |
| Retired assertions (consciously rewritten, none weakened) | whitelist count 11→12; `start-fresh resets` → new-chat-preserves-history (Python bundle-guard + Node Desk checks); `S.els.mode.disabled` → capability pill; start_conversation count reflects the shared helper |
| Node harness | **exit 0** — Desk + preview fixtures incl. history (list/search/switch/confirmed delete), streaming display-only/replace/reconcile/foreign/stop/buffered-fallback, hostile snippet/delta/restore channels inert, static CSS-scoping assertions (no `:root`/`body` globals, core rules under `#cp-root`, dark via `data-nx-theme`, reduced motion) |
| `node --check frappe_app/public/js/copilot.bundle.js` | clean |
| Egress NoSwitchingGuard | still exactly one `completion(` site (`generator.py:239`; test line updated) |
| Blast radius | `erpnext_read.py`, `audit.py`, `doctype_meta.py` unmodified; no DocType change, no migration, no new dependency; envelope fields from the browser unchanged (`question`, `conversation_id`); response allowlist unchanged |

## Deliberately deferred (recorded, not implemented)

Voice input, file attachments, public share links, like/dislike voting,
model/mode switching (the composer shows the real server-derived
capability), editing past user messages, full-transcript history
pagination (restore stays at the gateway's bounded window — last 6 turns /
6000 chars today), reconnect/duplicate-event robustness beyond the minimal
display-only rules, server-side cancellation (stop is client-side; the
turn may still complete and persist), post-permission-change revocation
of delivered events, and R11 page hints / document context. Streaming
covers the RAG answer leg; ERPNext-payload and conversational turns arrive
as complete responses within the same NDJSON protocol (zero deltas, then
final).

## Environment observations (not product changes)

- Tests run from the worktree against the main checkout's `.venv`
  (`~/ERPNext-AI/.venv`); no second venv was created.
- Two transient test-authoring defects (newline-terminated NDJSON fixtures;
  sink-bound expectations) were fixed in tests only; production code was
  not adjusted to make tests pass.
- The Desk navbar entry falls back to a chrome-anchored launcher when no
  known navbar container matches (`body-fallback`, recorded at runtime via
  the launcher's class); the actual Desk injection point is confirmed in
  task 9.2.

## Test-Bench runbook (owner-verified, 2026-11-28)

Recorded exactly as the owner ran the live UI on the test Bench
(`frappe_docker_copilot_test`, site `frontend`, `http://localhost:8081`);
these are operator facts, not claims made by this change:

- Stack start with the host app dir mounted:
  `NEXMATE_APP_DIR=~/nexmate-chat-ui/frappe_app docker compose -f pwd.yml up -d`
- `bench build` needs node/yarn — the frappe/erpnext image lacks them; use
  a Node-enabled build image or install them. The raw-asset mapping used for
  the demo is a **test workaround, not the product build**.
- FastAPI inference (WSL side): `PROJECT_ROOT` → index, `NEXMATE_FRAPPE_SITE`
  → site, site_config `nexmate_service_key`, and
  `copilot_api_base=http://host.docker.internal:8000`.
- `localhost:8081` `/socket.io` needs Host/Origin aligned (or use the
  frontend hostname), else realtime falls back to buffered delivery.
- The test site needs a `NexMate Developer Role Rule`
  (target_role = System Manager): `NexMate Settings` saves with
  `metadata_access_mode=all` and no role rows, so Administrator currently
  derives `employee` (no implicit elevation).

Recon on 2026-11-28 (this environment): all eight Bench containers up;
`/api/method/ping` 200; inference `/health` 200 on WSL :8000;
`/socket.io/?EIO=4&transport=polling` 200 on :8081; gateway→inference 200
from inside the `frontend` container (`host.docker.internal:8000`);
**Ollama unreachable** (`http://172.30.224.1:11434`, http=000 timeout) from
both WSL and inside the container — streaming is therefore blocked, not
passed, until generation is reachable. The container-only `right:120px`
CSS and nginx asset patches used for the demo are NOT part of the fix and
are not committed; the launcher fix is the navbar-wait/placement code.

## Live verification — task 9, test Bench `frontend` (2026-11-28)

**Environment:** `frappe_docker_copilot_test` compose stack, site `frontend`
at `http://localhost:8081`, Frappe 16.31.0 / ERPNext 16.33.0 / app 0.1.0
(read live from `frappe.boot.versions`); the owner started the stack with
`NEXMATE_APP_DIR=~/nexmate-chat-ui/frappe_app` mounted and approved running
the updated app. Assets deployed into the container for the run via
`docker cp` of the committed bundle/CSS (test workaround per the runbook;
the demo's container-only CSS/nginx patches were overwritten for the run
and are not committed). Browser: ZCode in-app browser, authenticated as
`Administrator` (site default). Every check below was executed in the real
Desk page against the committed `3c3ad8e` code.

### Task 9.1 — PASSED
Owner started the full compose stack (all 8 containers up, db healthy) and
authorized the run.

### Task 9.2 — PASSED (all items)
- **Launcher visible/clickable, not covered (the fixed bug):** after
  deploying the committed bundle, `#cp-entry` sits inside
  `header.desktop-navbar` with `SPAN.avatar` as its next sibling (i.e.
  before the avatar/bell flex), `getBoundingClientRect` 1184,7 34×34 fully
  in viewport, and `document.elementFromPoint` at its center resolves to
  the button's own SVG — no body fallback, no cover. Clicking it opens the
  drawer with the input focused (screenshot captured).
- **Five header actions:** history / expand / new chat / theme / close all
  present and wired (ARIA names as specced).
- **Both themes, no Desk leakage:** dark → light → dark via the moon/sun
  toggle; `#cp-root[data-nx-theme]` flips, choice persists to
  `localStorage["copilot.theme"]`, and the Desk's own computed surfaces
  (`header.desktop-navbar`, `body` background) are byte-identical before
  and after the toggle. Screenshots captured for both themes.
- **Frappe dialogs above the drawer:** a live `frappe.ui.Dialog` renders at
  z-index 2000 over the drawer's 1061, on top of the backdrop, interactive
  (elementFromPoint resolves inside the dialog). Screenshot captured.
- **History owner-only:** the list shows exactly the session user's
  threads (Administrator's demo threads with real snippets — "What is a
  DocType?" ×2, "hi" — plus seeded empties); dates render human-readable
  ("06:30 PM" — the raw ISO `2026-11-28T18:30:08.079006` never appears);
  every entry is focusable (`tabindex=0`, `role=button`, `aria-label`).
- **Switching restores the transcript:** clicking the "hi" entry closes the
  overlay and renders that thread's turns (user bubble + assistant reply).
- **Bounded window live:** a fresh thread was driven to **12 stored turns**
  (static smalltalk turns need no model); `get_conversation` returned
  exactly the 6-turn tail and the UI rendered exactly 6 messages.
- **New chat preserves the prior thread:** new chat clears the view and
  creates a new owned conversation; the server-side listing went 7 → 8 with
  every previous thread still present (no reset call).
- **Confirmed delete:** confirm-accepted delete removed exactly one thread
  (rendered list and server listing agree, 8 → 7) with the owner's demo
  threads intact; **confirm-declined delete removed nothing** and the
  active thread survived; **deleting the active thread** ensured a fresh
  owned conversation (count back to 8, active id changed to the ensured
  thread — the next send is never stateless).

### Task 9.3 — BLOCKED (socket verified; streaming delivery not claimable)
- **Realtime socket: CONNECTED.** `frappe.realtime.socket.connected ===
  true` on `localhost:8081` and the `nexmate_chat_delta` subscription is
  registered from the drawer.
- **Streaming delivery: BLOCKED.** Ollama is unreachable at its configured
  `OLLAMA_BASE_URL` (`http://172.30.224.1:11434`, http=000 timeout) from
  WSL **and** from inside the Bench container, so no generation route can
  produce a streamed answer to deliver. Static smalltalk replies (no model)
  were exercised live as part of the bounded-window test. Per the owner's
  instruction this task stays **unchecked/blocked, not passed**.
- **Second-user negative:** not performed — the owner required being asked
  before creating a probe user, and none was created.

### Task 9.4 — BLOCKED (generation-dependent)
U5 business reads, Developer-capability metadata and employee denial flow
through routed chat turns whose NLU/answer legs need the model; with
generation unreachable they cannot be meaningfully verified live. The
offline suites cover them (657+ tests green on this code); live proof
awaits a reachable generation backend. Stale-card refusal is client-side
and offline-verified; no live claim is made. **Unchecked/blocked.**

### Task 9.5 — PASSED (evidence recorded; unchecked items stay unchecked)
Dated evidence recorded here and in `progress/CURRENT.md`,
`progress/JOURNAL.md`, `progress/BLOCKERS.md`; tasks 9.3/9.4 remain
explicitly unchecked with their blockers named.

### Remaining steps to close 9.3/9.4 (owner actions)
1. Make Ollama reachable from WSL: run it with `OLLAMA_HOST=0.0.0.0` (and
   `OLLAMA_ORIGINS=*` if needed) on Windows, restart it, confirm
   `curl http://172.30.224.1:11434/api/tags` works from WSL.
2. Reload the Desk, send a substantive question → deltas stream to the
   asking user; verify stop/reload semantics.
3. With the websocket container stopped: same question completes via
   buffered delivery.
4. On the owner's go-ahead, create a second test user (e.g. via
   `/app/user`), open a second browser profile as that user, and verify
   they receive none of the first user's events (and vice versa).
5. Then re-run: U5 business read, Developer-capability metadata (needs the
   `NexMate Developer Role Rule` from the runbook), employee denial,
   stale-card refusal.

No production-readiness, write or cloud-consent implication; M7 remains
closed and authoritative.
