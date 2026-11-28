## MODIFIED Requirements

### Requirement: Desk communicates only through Frappe
Desk chat SHALL use the authenticated Frappe method and SHALL NEVER directly
call inference, including on gateway failure, mode changes, slash commands,
approval/rejection handlers, transcript restore, conversation listing and
incremental delivery. Unavailable tools/cards SHALL be disabled/refused,
including stale cards. Starting a new chat SHALL create a new owned
conversation through Frappe and SHALL NOT delete or reset the previous
thread; server-side deletion of an owned thread SHALL happen only through
the explicit owner-checked reset action invoked after UI confirmation,
and new chat SHALL always ensure a new owned conversation through Frappe
for subsequent sends — when no owned conversation exists it SHALL create
one without issuing any reset request. Transcript restore and conversation listing SHALL read only
the owner's bounded transcript(s) through Frappe. Incremental chat updates
SHALL be delivered only through Frappe's realtime channel to the
authenticated user's private room; the Desk client SHALL NOT subscribe to
any other channel, SHALL treat realtime deltas as display-only until the
final validated response arrives, and SHALL fall back to the final response
alone when realtime delivery is unavailable. Standalone preview SHALL remain
separate under the dual explicit development configuration; it SHALL receive
no service credential, SHALL NOT enable Desk fallback, SHALL be stateless,
and SHALL NOT receive realtime events.

#### Scenario: Desk chat and failure
- **WHEN** Desk sends chat, requests conversation listing, or the Frappe
  gateway fails
- **THEN** traffic targets Frappe only and errors never trigger a direct
  FastAPI fallback

#### Scenario: Owned reset and stale approval card
- **WHEN** a Desk user explicitly confirms deletion of one of their owned
  conversations or invokes a stale approval/rejection/tool handler
- **THEN** the deletion goes to the Frappe-owned reset method only after
  confirmation, a stale handler executes no approval, and no direct
  inference request occurs

#### Scenario: Reset and stale approval card
- **WHEN** a Desk user invokes a stale approval/rejection/tool handler left
  over from before this change
- **THEN** only supported local UI behavior occurs: local transcript
  handling with no server deletion claim, and no direct inference request or
  approval is executed

#### Scenario: Preview isolation
- **WHEN** standalone preview is exercised under explicit development opt-in
- **THEN** no key is delivered to its browser, no thread is persisted, no
  realtime event is delivered to it, and the Desk-only-Frappe rule remains
  unchanged

#### Scenario: New chat preserves prior threads
- **WHEN** a Desk user starts a new chat while owning an existing
  conversation
- **THEN** Frappe creates or adopts a new owned conversation for the user,
  the previous thread is neither deleted nor modified, and only the explicit
  confirmed reset action can delete a thread

#### Scenario: Conversation listing is owner-bounded
- **WHEN** an authenticated user lists their conversations through Frappe
- **THEN** the result contains only their own conversations on the current
  site, bounded in count, with no other user's threads and no server secret

#### Scenario: Realtime deltas stay inside Frappe
- **WHEN** an answer is delivered incrementally to a Desk client
- **THEN** the deltas travel through Frappe's realtime channel to the
  requesting user's private room only, and the browser never opens a
  connection to inference
