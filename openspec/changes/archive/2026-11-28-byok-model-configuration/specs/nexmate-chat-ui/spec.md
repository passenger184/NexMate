## MODIFIED Requirements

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

## ADDED Requirements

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
