# nexmate-chat-ui Specification

## Purpose
The Desk chat experience is a full sidebar assistant modeled on the X
(Twitter) Grok chat panel: a proper drawer with a real header, server-backed
conversation history, incremental answer delivery, truthful per-message
actions, and a scoped light/dark NexMate theme. Everything visible is backed
by real behavior; nothing is mocked, and no Desk styling leaks in or out.

## Requirements

### Requirement: Full-surface Desk chat drawer
The Desk chat surface SHALL be a full-height right-side drawer opened
through an accessible entry point in the Desk navbar/chrome — not a
floating test webpart, which SHALL NOT remain as a Desk product control —
with a compact header
providing the capability dropdown, history, expand/restore, new chat,
theme toggle and close, a
scrollable conversation area, and a floating rounded composer anchored at the
bottom. The default width SHALL be 440px constrained by the viewport with a
maximum near 80vw, resizable where the platform allows it, and narrow
viewports SHALL use a full-width layout. All NexMate styles SHALL be scoped
under the NexMate root using NexMate-owned CSS variables; NexMate SHALL NOT
redefine global `body`/`html`/`:root` selectors, Frappe component classes, or
the user's Desk theme, and Frappe dialogs and overlays SHALL remain usable
above the drawer per a documented layering scale. The theme toggle SHALL
switch only the NexMate surface between the approved light and dark token
sets, persist the user's explicit choice locally, and SHALL NOT change the
Desk theme. Reduced-motion preferences SHALL be honored, icon-only controls
SHALL have accessible names, and contrast SHALL meet WCAG AA for text and
controls in both themes.

#### Scenario: Drawer replaces the test webpart as the product surface
- **WHEN** the bundle is loaded in Desk
- **THEN** the chat opens through the Desk navbar/chrome entry point as a
  full-height right-side drawer with the header actions present and
  functional, the floating test toggle no longer exists in Desk, and the
  preview fixture retains its own toggle

#### Scenario: Theme scoping
- **WHEN** the user toggles the NexMate theme in either direction
- **THEN** only NexMate surfaces change, the Desk's own theme is untouched,
  and the choice persists across drawer reopens

#### Scenario: Desk overlays stay above the drawer
- **WHEN** a native Frappe dialog or notification opens while the drawer is open
- **THEN** it renders above the drawer and remains fully interactive

### Requirement: Conversation history surface
The drawer SHALL provide a history surface listing the authenticated user's
own Frappe-owned conversations for the current site, most recent first,
bounded to the most recent 50, each entry showing its creation date and a
snippet derived from the conversation's first user turn. Selecting an entry
SHALL load that conversation's bounded transcript (the gateway's
most-recent bounded window; older turns are not restorable in this
change) through the Frappe gateway
and make it the active thread; the UI SHALL NOT imply full-history
restoration. A search control SHALL filter the already
fetched list client-side and SHALL NOT imply server-side search. Deleting a
conversation SHALL be an explicit per-entry action that routes through the
owner-checked reset method only after UI confirmation, and the deleted thread
SHALL disappear from the list and become unusable thereafter. The list SHALL
show real loading, empty and error states, SHALL NOT fabricate conversations,
titles or dates, and SHALL NOT expose any other user's threads.

#### Scenario: History lists only the owner's threads
- **WHEN** an authenticated user opens the history surface
- **THEN** the entries are exactly their own conversations on the current
  site, most recent first, with real metadata and no fabricated entries

#### Scenario: Switching conversations loads the selected transcript
- **WHEN** the user selects a listed conversation
- **THEN** the drawer renders that conversation's bounded transcript and
  subsequent sends continue that thread

#### Scenario: Restore shows the bounded window, not full history
- **WHEN** the user selects a conversation holding more turns than the
  gateway's bounded restore window
- **THEN** only the most recent bounded window renders and the UI makes no
  full-history claim

#### Scenario: Explicit delete is confirmed and owner-checked
- **WHEN** the user confirms deletion of one of their listed conversations
- **THEN** the request goes to the owner-checked reset method only, and a
  foreign or already-deleted identifier produces a bounded refusal, never
  another user's data

#### Scenario: Search is honest
- **WHEN** the user types in the history search field
- **THEN** the visible list is filtered from the already fetched entries, and
  no server-side search request is issued or implied

### Requirement: New chat preserves history
Starting a new chat SHALL create a new owned conversation through Frappe and
SHALL NOT delete, reset or overwrite the previous thread. The previous thread
SHALL remain in the history surface. Server-side deletion SHALL be reachable
only through the explicit per-conversation delete action. New chat SHALL
always ensure a new owned conversation for subsequent sends: when no owned
conversation exists it SHALL create one through Frappe without issuing any
reset request.

#### Scenario: New chat keeps the old thread
- **WHEN** a user with an active conversation starts a new chat
- **THEN** a new conversation identifier is used for subsequent sends and the
  previous conversation remains listed and restorable

#### Scenario: New chat with no owned conversation
- **WHEN** a user with no owned conversation starts a new chat
- **THEN** a new owned conversation is created through Frappe and no
  reset/deletion request is issued

### Requirement: Incremental response delivery through Frappe realtime
Retrieval-grounded (RAG) chat answers SHALL be delivered incrementally while
they are generated: inference streams that answer leg, the Frappe gateway
relays deltas via Frappe's realtime channel to the authenticated user's
private room, and the client renders them as they arrive. Every other answer
route — ERPNext payload answers, code/explain and conversational replies —
SHALL deliver its complete response through the same protocol (zero deltas,
then the final event), and no streaming claim SHALL be made for those
answers. Events SHALL be published only to the
requesting user's room, SHALL carry only display content for that user's own
conversation (delta text, at most one full-replacement text when a
corrective regeneration triggers, and a terminal event emitted only after
the final response is persisted), SHALL carry no
secret, credential, authorization state or envelope internals, and SHALL be
bounded in chunk count and total size. The final gateway response SHALL still
be validated against the existing response-field allowlist and persisted as
today, SHALL remain the source of truth, and SHALL reconcile the rendered
text on arrival. The client SHALL treat realtime deltas as display-only until
the final response arrives, SHALL fall back to rendering only the final
response when realtime delivery is unavailable, and SHALL NOT subscribe to
any non-Frappe channel. Answers generated without a conversation identifier
(stateless turns) MAY use buffered delivery.

#### Scenario: Answer streams to the requesting user only
- **WHEN** a user's question streams an answer through Frappe realtime
- **THEN** the events are delivered only to that authenticated user's room,
  carry only that conversation's display text, and no other user receives them

#### Scenario: Non-streaming routes deliver the complete response
- **WHEN** a turn takes the ERPNext-payload, code or conversational route
- **THEN** the same protocol carries zero deltas and one final event, and no
  streaming claim is made for that answer

#### Scenario: Final response reconciles the stream
- **WHEN** the final validated response arrives after the deltas
- **THEN** the rendered message is replaced by the final answer text with its
  sources, confidence and route metadata, which remain the source of truth

#### Scenario: Realtime unavailable
- **WHEN** the realtime channel is unavailable when an answer is requested
- **THEN** the answer is still delivered complete through the normal gateway
  response and the chat remains usable

#### Scenario: Corrective regeneration replaces rendered text
- **WHEN** the generation path triggers a corrective rewrite after deltas
  were already delivered
- **THEN** a single replacement event carries the corrected full answer and
  the client replaces the rendered text with it

#### Scenario: Events carry no secrets
- **WHEN** any realtime chat event is inspected
- **THEN** it contains no service credential, no authorization scope, no
  envelope internals and no content from other conversations

### Requirement: Untrusted content renders inert
History snippets, restored transcript turns, streamed deltas and final
answers SHALL all pass through the existing escape-first renderer before
insertion into the drawer; none SHALL be inserted as raw HTML. Rendered
output SHALL be limited to the renderer's supported markdown subset, code
blocks and citation pills. A hostile snippet, restored turn or streamed
delta containing markup, script or event-handler content SHALL render as
inert text with no script execution, no network activity and no DOM
injection outside the renderer's own output.

#### Scenario: Hostile history snippet
- **WHEN** a conversation snippet shown in the history list contains HTML,
  script or event-handler markup
- **THEN** it renders as inert text, no script runs, and no element outside
  the renderer's output is created

#### Scenario: Hostile restored turn
- **WHEN** a restored transcript turn contains hostile markup
- **THEN** it renders inert through the same escape-first renderer as a
  live answer

#### Scenario: Hostile streamed delta
- **WHEN** a streamed delta contains hostile markup
- **THEN** it renders inert and cannot break out of the streaming message
  container

### Requirement: Stop semantics are honest
During generation the composer SHALL offer a stop control. Activating stop
SHALL immediately stop rendering and discard the in-flight view locally, and
SHALL NOT present the discarded partial text as a final answer. The
server-side turn MAY still complete and persist; reloading the conversation
SHALL show whatever was actually persisted. True server-side cancellation
remains future work and SHALL NOT be claimed.

#### Scenario: Stop discards the in-flight view
- **WHEN** the user activates stop while an answer is streaming
- **THEN** rendering stops at once, the partial text is not presented as a
  final answer, and the conversation reloads consistently with what the
  server persisted

### Requirement: Message actions are real
Assistant messages SHALL offer copy (real clipboard write) and regenerate.
Regenerate SHALL re-issue the stored user question of the current turn
through the same gateway path and authorization as a normal send, producing a
new answer pair appended to the conversation; it SHALL NOT rewrite, delete or
reorder prior persisted turns. The composer's grouped model selector defined
by the model-configuration capability is a real control backed by the
owner-checked active connection/model and is permitted. A control whose
backing behavior is not implemented in this change SHALL NOT be rendered at
all rather than rendered disabled or decorative; specifically no share link,
attachment picker, voice control or feedback voting SHALL be shown, and no
fabricated model tiers or provider options that are not actually configured
SHALL be offered.

#### Scenario: Regenerate re-issues the question
- **WHEN** the user regenerates an assistant answer
- **THEN** the original question is sent again through the normal gateway
  path and the new answer is appended after the existing turns

#### Scenario: No fake controls
- **WHEN** the message actions row, model selector and composer are inspected
- **THEN** every rendered control performs its real behavior, controls for
  unimplemented capabilities (share, attachments, voice, voting) are absent,
  and the model selector offers only Server default and enabled models from
  the user's saved connections

### Requirement: Capability indicator is truthful
The capability indicator SHALL live in the drawer **header** as a dropdown
control labeled with the requester's NexMate capability (developer or
employee) as derived server-side from Frappe roles. The initial Desk value
SHALL come from the authenticated user's capability carried in Desk boot
information; the boot payload SHALL carry the derived capability value and
SHALL NOT carry any metadata access policy, configured DocType list or
indication of configuration authority. Every response SHALL reconcile the
indicator from its existing `mode` field, which remains the authoritative
per-request value. Opening the dropdown SHALL reveal an explainer stating
what the current capability may do, what distinguishes the other capability
(Employee: documentation answers and authorized ERPNext record lookups;
Developer: additionally DocType schema inspection, subject to the site's
administrator-controlled metadata access policy), and how assignment works
(an administrator names real Frappe roles in the server-managed developer
role configuration; there is no implicit elevation and capability never
widens ERPNext authorization). The dropdown SHALL NOT offer client-side
capability switching in Desk: Desk sends no browser capability field, and a
browser-supplied mode or capability field remains refused by the gateway.
The standalone preview fixture MAY switch between developer and employee
inside the same dropdown for offline dual-persona testing; preview is
stateless and never gateway-attributed. The indicator SHALL NOT advertise
provider, model or speed tiers that do not exist and SHALL NOT imply that
the capability widens ERPNext authorization. The composer SHALL NOT carry
any capability element.

#### Scenario: Capability reflects server derivation
- **WHEN** a response arrives
- **THEN** the indicator shows the server-derived capability from the
  response, and it cannot be changed from the client

#### Scenario: Initial value comes from boot, not stale client state
- **WHEN** the drawer is built in Desk before any response exists
- **THEN** the indicator shows the capability derived server-side and
  delivered in Desk boot information, never a value remembered from a
  previous session

#### Scenario: Boot carries the capability but no policy configuration
- **WHEN** Desk boot information is produced
- **THEN** it contains the authenticated user's derived capability and no
  metadata access mode, no configured DocType list, and no indication of
  who may change the policy

#### Scenario: The dropdown explains without switching
- **WHEN** the user opens the capability dropdown in Desk
- **THEN** it shows the current capability, the Developer/Employee
  difference, and how assignment works, and it offers no Desk-side
  capability switch

#### Scenario: Preview may switch for offline testing
- **WHEN** the standalone preview fixture uses the same dropdown
- **THEN** it may switch developer/employee locally for dual-persona
  testing without any gateway attribution

### Requirement: Mid-stream failures preserve the partial answer
When a streamed answer fails mid-answer, the drawer SHALL keep the partial
text already rendered and SHALL show a bounded failure reason and a Retry
action. It SHALL NOT discard the partial text or paint the buffered final
answer over it. Retry SHALL re-send the same question through the same
gateway authorization and start a new streamed turn. A provider failure
SHALL map to a clear message for its sanitized code: invalid key, model not
found, rate limited, unreachable or endpoint not configured.

#### Scenario: Provider error keeps the partial
- **WHEN** the provider returns an authentication, model, rate-limit or connectivity error after deltas were rendered
- **THEN** the partial text remains visible, the reason is shown, and Retry is offered

#### Scenario: Retry recovers
- **WHEN** the user activates Retry and the provider succeeds
- **THEN** the same question is sent through the gateway and the recovered answer is rendered in a new streamed turn

#### Scenario: No destructive reconcile
- **WHEN** the gateway falls back to a buffered response after a dropped stream
- **THEN** the drawer keeps the partial view and does not erase it with a reconcile event
