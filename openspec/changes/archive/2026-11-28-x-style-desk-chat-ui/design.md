# Design — x-style-desk-chat-ui

## Research: the X (Twitter) Grok chat surface

Observed behavior of the Grok chat panel in the X app / web (2026-11
sources: X Help Center "About Grok"; Prompt Architects "Grok Modes
Explained"; FelloAI and xAI on voice mode; Jin Grey and xAI Files docs on
attachments; TestingCatalog on history/images tab; r/grok threads on
message-action placement; plus the project owner's screenshot of the
target layout):

- **Entry and shell.** Grok lives in a dedicated panel opened from the X
  chrome; the chat is a full-height surface, not a floating widget.
- **Header row.** Top-right icons: chat **history** (clock), **share/
  export**, **new chat** (compose/square-pencil), and a collapse chevron.
- **History.** A list of past chats with rename/delete and a separate
  images tab; selecting an entry restores that chat.
- **Messages.** The user's message is a right-aligned rounded bubble on a
  neutral dark surface; the assistant's answer is plain left-aligned text
  with no bubble. Under the answer sits an action row: **regenerate**,
  **copy**, **share**, **like**, **dislike**. The user's own message
  offers edit and copy.
- **Composer.** A floating rounded field with the placeholder "Ask
  anything"; an attachment control (+/paperclip) on the left; a **mode
  selector pill** ("Fast", with a lightning bolt) that opens
  Auto/Fast/Expert/Heavy (tier-gated on X); a **voice** waveform button on
  the right; send appears while typing, replaced by **stop** during
  generation.
- **Delivery.** Answers stream in incrementally; stop generation is
  offered mid-stream. Voice mode is a separate full-screen session.
- **Share** generates a public URL for the conversation (publicly
  indexable — an anti-pattern for company ERP content).
- **Theme.** Follows the X app light/dark setting; dark is near-black.

## Feature mapping — Grok → NexMate

| Grok feature | NexMate decision | Where |
|---|---|---|
| Full-height chat panel | **Implement** — right-side Desk drawer, 440px default, resizable, responsive | D1 |
| Header: history / expand / new chat / collapse | **Implement** + theme toggle added (five actions) | D1 |
| History list with restore, delete | **Implement** — owner-bounded Frappe listing; explicit confirmed delete | D4, D6 |
| History search | **Implement, adapted** — client-side filter over the fetched bounded list; no server search claim | D6 |
| New chat (previous chat kept) | **Implement** — requires the one spec modification in this change | D4 |
| Streaming answers | **Implement** — true token streaming, relayed by Frappe realtime | D2 |
| Stop generating | **Implement, honest partial** — client-side discard; server may complete and persist; true cancellation stays HLD-open | D5 |
| Regenerate / copy on answers | **Implement** — copy is real clipboard; regenerate re-sends the stored question through the normal gateway path | D7 |
| Edit user message | **Defer** — would require history-rewrite semantics the conversation model forbids | D7 |
| Like / dislike | **Defer** — no feedback backend exists; a vote that goes nowhere is a fake control | D7 |
| Share (public URL) | **Defer, deliberately** — publishes ERP-adjacent conversation content publicly; contradicts the locality/consent posture | D7 |
| Attachments (+/paperclip, drag-drop) | **Defer** — no upload pipeline exists end-to-end | D7 |
| Voice mode (waveform) | **Defer** — no speech pipeline; no mic icon per the no-fake-controls rule | D7 |
| "Fast / Auto / Expert / Heavy" selector | **Adapt** — the real, server-derived NexMate capability (developer/employee) is shown as a non-selectable pill; no fabricated tiers | D8 |
| Near-black dark theme | **Adapt** — approved "Midnight Signal" midnight-indigo tokens, not X's palette or brand | D1 |

D1..D12 below record the decisions and their rationale chains. The
canonical token values are tracked in `docs/UI_VISUAL_SPEC_updated.md`
(updated by this change); the worktree's `nexmate-theme` skill is the
working reference they were authored in, and this design references the
tracked tables rather than duplicating every token.

## Decision record

### D1 — The drawer is the product surface; Midnight Signal is the skin
The full-height drawer with the five header actions replaces the floating
test webpart as the Desk product UI, opened through an accessible entry
point added to the Desk navbar/chrome; the exact injection point is
inspected against the installed Desk at implementation and recorded, and
the floating `#cp-toggle` disappears in Desk while the preview fixture
keeps its toggle. Visual identity is the Midnight Signal direction
(midnight-indigo surfaces, electric-blue accent, violet undertone). Its
**canonical tracked home is `docs/UI_VISUAL_SPEC_updated.md`**, which this
change updates/supersedes with the full light and dark token tables — the
committed `AGENTS.md` authority chain (`UI_VISUAL_SPEC_updated.md` is the
canonical visual reference) keeps working because that canonical document
itself is updated; the worktree's `nexmate-theme` skill remains the
working reference the tokens were authored in, and `AGENTS.md`,
`.agents/` and `skills-lock.json` carry pre-existing uncommitted owner
work that this change does not modify. Tokens are scoped under the
NexMate root via `--nx-` variables. Rationale: the owner asked for the
X-style full sidebar, the Midnight Signal direction is the approved brand
work authored for exactly this purpose, and `docs/UI_SPEC.md`'s own
principle ("native to ERPNext, not bolted on") is preserved by scoping —
NexMate looks like NexMate inside Desk without touching Desk. The bundle
remains one dependency-free file: no framework, no component library, no
Tailwind preflight (skill §3/§14).

### D2 — True token streaming relayed by Frappe realtime (HLD R10 target)
`ARCHITECTURE.md`'s approved target names "streaming and Frappe realtime
delivery scoped to the authorized user/conversation"; local generation is
slow enough (tens of seconds observed) that incremental delivery changes
the product, not just the polish. Architecture:

1. **Inference streams the answer leg.** The generation call
   (`generator._complete`) gains a streaming mode (`litellm`
   `stream=True`). `/orchestrate` remains the only upstream route: when
   the request carries the server-constructed
   `Accept: application/x-ndjson` header, it responds with a bounded
   chunk stream (newline-delimited JSON events: `delta`, one optional
   `replace`, `final`); without the header, and for the read-request
   branches and error paths regardless of the header, every caller —
   legacy or gateway — receives today's JSON byte-compatibly. The
   header is transport metadata the gateway constructs itself; the
   browser can neither set nor influence it, and the form-field
   allowlist is unchanged. Streaming scope: only the RAG answer leg
   streams; ERPNext-payload, code and conversational routes return their
   complete response inside the same protocol (zero deltas, then final) —
   the spec, README and UI_SPEC state exactly that. Corrective passes keep
   their semantics: the first pass
   streams; if the citation/grounding gates trigger a rewrite, the
   corrected full answer is emitted as one `replace` event — the gates
   are unchanged, only the delivery is new. Egress checks, personas,
   version preamble and routing are untouched.
2. **The gateway relays.** `ask()` keeps its exact contract: it sends
   the same bounded `/orchestrate` request with the server-constructed
   `Accept: application/x-ndjson` header for conversation turns,
   publishing each bounded delta via
   `frappe.publish_realtime("nexmate_chat_delta", {...}, user=<session
   user>)`, assembles the full text, validates the assembled final
   payload against the existing response allowlist and bounds, persists
   the assistant turn, emits a terminal event, and returns the normal
   response. On any stream failure — including after deltas were already
   published — it re-requests the turn over the buffered path; that
   buffered response is authoritative (validated and persisted exactly
   as today), and a reconcile event tells the client to replace or
   discard the already-rendered deltas. The final response — not the
   stream — is the source of
   truth. Verified room behavior (from the Frappe source/docs, recorded
   at implementation in the change's verification notes):
   `publish_realtime(..., user=U)` delivers to the `user:{U}` room — the
   authenticated user's private room — and the socket.io connection is
   namespaced per site, so events cannot cross users or sites; the
   remaining implementation check is `after_commit` behavior for events
   published mid-request on the installed Frappe 16.31.0 (task 2.1).
3. **The client renders deltas as display-only**, reconciles on the
   final response, and falls back to buffered rendering when
   `frappe.realtime` is unavailable (socket.io down, no connection).

The read-request round trip is unaffected: a turn that needs an
authorized ERPNext read returns the short JSON read-request branch, not a
stream; only the answer leg streams. Bounds: delta events ≤ ~512 per
answer and total streamed text ≤ the existing 1 MiB response bound;
exceeding them degrades to buffered delivery, never truncation of the
final answer.

### D3 — Security boundaries are unchanged by streaming
Desk still talks only to Frappe (realtime is Frappe's own channel). The
browser envelope still carries only `question` + `conversation_id`; no
new browser-supplied field exists. The response allowlist, size bounds,
CSRF, guest refusal and forged-field refusal are untouched. Realtime
events go only to the requesting user's private room (`user=<session
user>`), carry only that conversation's display text, and never carry
secrets, scopes or envelope internals. Inference gains no Frappe session
and no publish authority — it streams to the gateway over the existing
authenticated server-to-server link. Egress policy is unchanged: the
same egress checks run before the same generation call; streaming adds a
private gateway→browser leg, not a new provider path.

### D4 — New chat preserves history (the one spec behavior change)
The current gateway spec mandates that start-fresh deletes the owned
thread ("Start-fresh SHALL invoke the owner-checked server-side
reset"). X-style history requires the opposite: new chat starts a new
thread and the old one stays listed. The gateway requirement
"Desk communicates only through Frappe" is modified accordingly;
deletion moves to an explicit, UI-confirmed per-conversation reset in
the history drawer, which keeps the existing owner-checked
`reset_conversation` method exactly as specced (`frappe-owned-conversation-state`
is not modified). Rationale: on X, new chat never destroys prior chats;
accidental permanent deletion from the composer is a UX hazard the owner
explicitly does not want; and the modification is confined to one
requirement that no pending change touches.

### D5 — Stop is honest partial cancellation
Client-side stop aborts the in-flight fetch and the stream subscription
and discards the partial view; the server-side turn may still complete
and persist, and a reload shows what was persisted. This is stated in the
spec rather than claimed as cancellation. True server-side cancellation
(worker cooperative cancel, orphan reconciliation) is an HLD-open item
(R10/G3: "cancellation ... need explicit behavior") and stays out of
scope.

### D6 — History listing without a migration
`conversations.list_for_user(user, site, limit=50)` reads the owner's
`NexMate Conversation` rows (site+owner equality enforced exactly like
`get_owned_doc`), most recent first, and derives each entry's snippet
from the conversation's first user turn. No new DocType field, no
migration, no settings change. The UI fetches the bounded list once per
history open; search filters that list client-side. Transcript restore
stays bounded by the existing gateway window (most recent 6 turns /
6000 characters today); the UI copy must not imply full-history
restoration, and full-transcript pagination is deferred follow-up work.
Renaming, pinning
and server-side search are deferred (no title field exists; fabricating
one is a schema change with no owner ask).

### D7 — Message actions: implement copy + regenerate, defer the rest
Copy reuses the existing clipboard helper. Regenerate re-issues the
stored user question of the displayed turn through the normal
`ask()` path on the same conversation — identical authorization,
audit and persistence as a typed send; the new pair is appended and no
persisted turn is rewritten (the conversation model is append-only;
bounded storage already trims oldest-first). Edit-user-message,
like/dislike, share, attachments and voice are deferred with the reasons
in the mapping table; per the no-fake-controls rule they are not
rendered at all.

### D8 — The mode pill shows the real capability
Grok's Fast/Expert/Heavy selector has no honest NexMate analog: there is
one generation provider and the only server-derived user state is the
capability. The composer shows a non-selectable pill with the
server-derived capability (from the response `mode` field), tooltips
"Assigned by your Frappe roles". No tier selector is rendered. If a real
selection surface (e.g. answer-length or depth) is ever approved, it is a
separate change with a real backend switch.

### D9 — Page/document context is deferred, not smuggled in
Grok is context-aware of the post you're viewing; NexMate's equivalent
(R11 page hints → Frappe validates → minimal fields) is target behavior
with an unimplemented validation contract. This change does not add the
context card or any page-context envelope field; the browser envelope
stays `question` + `conversation_id`. A follow-up change owns R11.

### D10 — Preview remains the offline test fixture
The standalone preview page and the dual-environment bundle behavior
stay, because the Node harness (26 preview + 38 Desk checks today)
depends on them and no browser exists in this environment. The product
deliverable is the Desk drawer; preview gets the same visual rebuild so
the harness exercises the real surface, and it gains no realtime events
(preview is stateless; its chat delivery is buffered).

### D11 — Layering, motion and accessibility are verified against Desk
Z-index: a documented NexMate layering scale (drawer < NexMate popovers
< Frappe dialogs), with the concrete values checked against the
installed Desk's dialog/notification z-indexes at implementation rather
than assumed. Motion: short ease-out slide transitions, reduced-motion
fallbacks, no decorative animation. Accessibility: accessible names on
every icon-only control, visible focus, Escape-to-close with focus
restoration, AA contrast in both themes (skill §12/§13 checklist).

### D12 — Rollback is a plain revert
No schema, migration, settings, dependency or envelope change exists in
this change, so rollback is reverting the bundle/CSS/backend commit. The
streaming relay degrades safely: a gateway from before this change never
publishes events, and a client from before this change ignores them.
`SECURITY.md`'s rollback requirement (retain authentication and gates or
disable the feature) is satisfied: the gates are untouched.

## Alternatives rejected

- **SSE from FastAPI straight to the browser.** Rejected: a direct
  browser→inference channel violates the M2 boundary the whole project
  is built on; realtime through Frappe is the HLD-sanctioned Desk
  transport.
- **WebSocket from the gateway instead of publish_realtime.** Rejected:
  reimplements Frappe's socket.io infrastructure; publish_realtime over
  the user's existing authenticated socket needs no new server process,
  port or auth surface.
- **A dedicated `/orchestrate/stream` route.** Rejected: it would need a
  second MODIFIED requirement on "Authenticated constructed chat
  request", which the unarchived
  `retire-chat-only-developer-capability-model` delta already owns — a
  merge-order hazard when archiving both changes. A server-constructed
  `Accept: application/x-ndjson` header on the existing route provides
  the same content negotiation with no envelope change, no new endpoint
  and no spec collision; the header is transport metadata the gateway
  sets itself and is unreachable from the browser.
- **Simulated (pacing) streaming of an already-complete answer.**
  Rejected: dishonest theater; the observed 45s generation latency is
  exactly what real streaming solves.
- **Streaming the corrective retries live.** Rejected: the citation/
  grounding gates exist because small models skip citations; streaming
  a first pass that is then silently rewritten is acceptable (one
  `replace` event), but streaming each retry would multiply confusing
  replacements. One replacement maximum keeps the display coherent.
- **Keeping start-fresh-delete and adding a separate "archive".**
  Rejected: two destructive/non-destructive new-chat variants is worse
  than the X model the owner asked for; delete belongs on the history
  entry where intent is explicit.

## Risks and open questions

- **publish_realtime behavior on the pinned Frappe version.** Room
  targeting (`user=` → the `user:{user}` private room) and the per-site
  socket.io namespace are verified from the Frappe source; what remains
  to verify on the installed 16.31.0 is `after_commit` behavior for
  mid-request publishing (task 2.1) plus socket.io container health in
  the live environment; if events cannot be emitted mid-request, the
  design degrades to
  buffered delivery with the stream plumbing retained, and the
  limitation is recorded — the change never ships fake streaming.
- **Reconnect and duplicate events.** The client rules here are minimal
  (display-only until the final response reconciles; stale-conversation
  events ignored). Robust reconnect, deduplication and delivery after
  permission revocation remain R10-open work and are recorded as
  deferred, not delivered.
- **Long-request transaction lifetime:** `ask()` already commits the
  user turn before the upstream call; the assistant turn commits after
  the final validation. Realtime publishing is transaction-independent
  (Redis pub-sub), so deltas do not depend on the request transaction.
- **socket.io process availability** varies by deployment; the fallback
  requirement covers it, and live verification checks both paths.
- **Real-browser verification** (the standing Task 16.3 gap) needs the
  test Bench running and a browser in the environment; both are absent
  today. Live tasks are gated on owner-provided environment, mirroring
  the house pattern.
