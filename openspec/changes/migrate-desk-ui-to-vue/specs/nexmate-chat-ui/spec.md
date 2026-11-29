## MODIFIED Requirements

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

The client MAY batch realtime deltas for rendering, but it SHALL preserve event
order, conversation isolation, partial-answer behavior,
and final-response reconciliation. Completed messages SHALL NOT be rerendered
merely because a new delta arrives in the active message.

Realtime events carry only a conversation identifier. A late event from an
earlier turn in the **same** conversation is therefore indistinguishable from
the current turn's event and SHALL NOT be claimed as filtered client-side; the
final response for the active request remains authoritative for that request.
Filtering same-conversation late events requires server-supplied per-turn
correlation, which this change does not add.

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

#### Scenario: Long streamed answer reconciles without dropping deltas
- **WHEN** a long answer streams through Frappe realtime
- **THEN** the displayed text preserves delta order, ignores events for other
  conversations, and is replaced by the validated final response for the
  active request. A late event from an earlier turn in the same conversation
  cannot be told apart from the current turn's event, because events carry
  only a conversation identifier; that limitation is documented rather than
  claimed as protection.

### Requirement: Untrusted content renders inert

History snippets, restored transcript turns, streamed deltas and final
answers SHALL all pass through the existing escape-first renderer before
insertion into the drawer; none SHALL be inserted as raw HTML. Rendered
output SHALL be limited to the renderer's supported markdown subset — now
including simple **Markdown pipe tables** (header row, delimiter row,
bounded cell content, rendered as inert table markup) — code blocks and
citation pills. A hostile snippet, restored turn or streamed delta
containing markup, script or event-handler content SHALL render as inert
text with no script execution, no network activity and no DOM injection
outside the renderer's own output; a malformed table SHALL render as
plain text rather than broken markup.

The escape-first renderer SHALL be the only producer of HTML for untrusted
chat, history, streamed, tool, or proposal content. Write-preview payloads
SHALL be rendered as text through interpolation or text nodes and SHALL NOT
be inserted as raw HTML.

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

#### Scenario: Markdown table renders and stays inert
- **WHEN** an answer contains a well-formed pipe table or a hostile table
  containing markup
- **THEN** the well-formed table renders as an inert table inside the
  answer, the hostile table renders as inert text, and neither creates
  script execution or DOM injection outside the renderer's output

#### Scenario: Hostile write-preview payload
- **WHEN** a write proposal preview contains hostile markup
- **THEN** the preview displays the payload as inert text and no hostile element
  or script is created
