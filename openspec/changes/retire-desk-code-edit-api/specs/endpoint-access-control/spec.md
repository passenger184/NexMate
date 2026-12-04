## ADDED Requirements

### Requirement: Desk code-edit methods are absent
The Frappe application SHALL NOT expose `create_tool_proposal`,
`approve_tool_proposal`, `reject_tool_proposal`, `get_tool_proposal` or
`execute_tool_proposal`, or any equivalent session-reachable create, approve or
execute method for a code edit. The Desk chat SHALL retain no code edit,
commit or execution path. A request to a removed method SHALL be unknown.

#### Scenario: Removed method is unknown
- **WHEN** an authenticated user requests one of the removed Frappe methods
- **THEN** the method is not found and no proposal or file write occurs

#### Scenario: No hidden executor
- **WHEN** the Frappe API source is inspected
- **THEN** it contains no code-root resolver, Git executor or `force_uncertain` branch

### Requirement: Standalone preview edit flow
The standalone preview SHALL use `tools/edit.py`: project-root scoped,
clean-tree, tracked-not-ignored, unique-match, explicit `confirmed=true`, and
one-file atomic commit. It SHALL NOT use Frappe proposal records or a Desk
session. Propose and apply SHALL be POST-only, and a path outside the project
root SHALL be refused before any write.

#### Scenario: Confirmation required
- **WHEN** a preview proposal is applied without `confirmed=true`
- **THEN** it is refused and no file is written

#### Scenario: Path escape refused
- **WHEN** a preview proposal targets a path outside the project root
- **THEN** it is refused before any write

#### Scenario: GET refused
- **WHEN** a preview proposal endpoint is called with GET
- **THEN** the request is rejected
