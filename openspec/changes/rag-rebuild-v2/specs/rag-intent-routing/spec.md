## ADDED Requirements

### Requirement: Audience intent classification

The pipeline SHALL classify a request's intent into developer or employee and
route retrieval by `audience`: developer intent may retrieve `developer` and
`both` content, employee intent retrieves `employee` and `both` content. The
classification SHALL be recorded per query, SHALL be bounded to the retrieved
audience filter, and SHALL never grant permissions or widen an authorization
scope. Routing accuracy SHALL be measured on the golden set by category
(developer items are expected to route developer, ERPNext how-tos employee),
and the measured accuracy SHALL be reported with the phase evidence.

#### Scenario: developer question retrieves developer docs

- **WHEN** a question asks for a hook name or a Python API
- **THEN** it is classified developer and may retrieve `developer`/`both` chunks

#### Scenario: employee question excludes developer-only material

- **WHEN** a question asks how to submit a Purchase Order in the desk UI
- **THEN** it is classified employee and `developer`-only chunks are excluded

#### Scenario: intent never widens scope

- **WHEN** a classification would select a broader audience
- **THEN** the authorization scope still applies unchanged; intent is a routing hint, not authority
