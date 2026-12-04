## MODIFIED Requirements

### Requirement: Deterministic backend chat-only execution guard
The `chat-only` execution scope SHALL be retired. The gateway SHALL carry a single generic authenticated execution scope that permits a credentialed, Frappe-attributed request to reach the inference and orchestration path, and that SHALL grant no capability by itself. Each NexMate operation SHALL be gated by its own explicit, deterministic, backend-code enforcement point applied BEFORE the operation executes, and no operation SHALL be reachable merely because the execution scope was accepted.

Business-record operations SHALL be gated by the Frappe-native authorization boundary in the control plane, which re-derives authorization from the live session user on every read. Capability-gated metadata operations SHALL be gated in the control plane by the user's derived capability and the site's administrator-controlled metadata access policy. Metadata authorization SHALL NOT be evaluated by inference, and inference SHALL NOT short-circuit a metadata request before the control plane evaluates it. Code **search/read/explain** SHALL be available on the Desk path ONLY to a Frappe-role-derived `developer` capability; an `employee` SHALL be denied before any tool. File read, Git operations, code edit/commit/execution, business writes, proposals, apply, approval and session reset SHALL remain denied on the gateway path, and that denial SHALL be enforced in backend code regardless of natural-language wording, troubleshooting, follow-ups, model-selected routes, fallbacks or slash syntax. Denial SHALL precede execution, not filter results afterward. UI restrictions or model instructions alone SHALL NOT satisfy this requirement. Installed Frappe/ERPNext versions SHALL be supplied for Desk turns by the authenticated Frappe control plane in a bounded `version_info` block; inference SHALL validate it and use it only when `status=live`, otherwise the response SHALL use unavailable-version semantics without fabricated versions or a shared-credential lookup on Desk.

Conversational replies and existing cited RAG SHALL remain chat behavior, without claiming ACL retrieval or granting new private-corpus permission. Capability replies SHALL describe only the operations actually available to the requester's capability, including distinguishing read-only code search/explain from edits and metadata inspection from business-record lookups so that a capability reply does not advertise an operation the requester will be refused. Legacy direct tool access remains governed separately and SHALL NOT become a gateway fallback.

#### Scenario: Natural-language code or business request
- **WHEN** a gateway question from a developer selects code search/read/explain, or any capability selects file read, Git, edit, write, proposal, apply, approval or reset behavior
- **THEN** the developer code search/read/explain is served read-only, and every file/edit/Git/write/approval/reset operation is refused before any corresponding tool or client call

#### Scenario: Forced routes and fallbacks
- **WHEN** routing or mocked model output forces code, write, proposal, unauthorized-metadata, troubleshooting-to-code or a fallback/follow-up tool path
- **THEN** operation-specific enforcement refuses employees before any code tool, permits only read-only code search/explain for developers, and the generic execution scope alone does not permit any write or edit

#### Scenario: Incidental version lookup
- **WHEN** a gateway chat turn needs installed version context
- **THEN** Frappe supplies the bounded version block without a shared-credential lookup, and the response uses the live preamble or unavailable-version semantics without fabricating installed versions

#### Scenario: Explicit operation or approval
- **WHEN** a gateway request attempts file-read/edit/Git/business-write/reset/approval operation forwarding
- **THEN** it is refused with no tool endpoint proxy or execution path

#### Scenario: Authorized business read reaches the Frappe boundary
- **WHEN** a gateway turn requests an ERPNext business record read
- **THEN** the control plane authorizes and executes it under the live session user, and the result is minimized and audited

#### Scenario: Unauthorized business read refused
- **WHEN** a gateway turn requests a business record Frappe denies the session user
- **THEN** the read is refused before any field is returned, regardless of capability

#### Scenario: Capability-gated metadata reaches the control plane
- **WHEN** a developer-capability gateway turn requests DocType metadata
- **THEN** the control plane resolves the minimized metadata under the session user, the derived capability and the site's metadata access policy

#### Scenario: Metadata refused without developer capability
- **WHEN** a gateway turn requests DocType metadata and the session user lacks the developer capability
- **THEN** deterministic backend enforcement refuses before any metadata is resolved

#### Scenario: Metadata refused by policy
- **WHEN** a developer-capability gateway turn requests a DocType the site's metadata access policy does not permit
- **THEN** the control plane refuses before any metadata is resolved, for both the permissive and the restricted policy mode

#### Scenario: Inference performs no metadata authorization
- **WHEN** a turn requests DocType metadata
- **THEN** inference classifies and requests the metadata but performs no capability or policy decision, and the request reaches the control plane for authorization

#### Scenario: Execution scope is not a capability grant
- **WHEN** a request carries a valid generic authenticated execution scope
- **THEN** no ERPNext access, metadata access, write access, code execution or tool execution is thereby granted, and each remains separately gated
