## MODIFIED Requirements

### Requirement: Deterministic backend chat-only execution guard
The `chat-only` execution scope SHALL be retired. The gateway SHALL instead carry a single generic authenticated execution scope that permits a credentialed, Frappe-attributed request to reach the inference and orchestration path, and that SHALL grant no capability by itself. Each NexMate operation SHALL be gated by its own explicit, deterministic, backend-code enforcement point applied BEFORE the operation executes, and no operation SHALL be reachable merely because the execution scope was accepted.

Business-record operations SHALL be gated by the Frappe-native authorization boundary in the control plane, which re-derives authorization from the live session user on every read. Capability-gated metadata operations SHALL be gated in the control plane by the user's derived capability and the site's administrator-controlled metadata access policy. Metadata authorization SHALL NOT be evaluated by inference, and inference SHALL NOT short-circuit a metadata request before the control plane evaluates it. Code reads, search, explain, file access, Git operations, business-write execution, proposal approval/rejection, apply and session reset SHALL remain denied on the gateway path, and that denial SHALL be enforced in backend code regardless of capability, natural-language wording, troubleshooting, follow-ups, model-selected routes, fallbacks or slash syntax. Denial SHALL precede execution, not filter results afterward. UI restrictions or model instructions alone SHALL NOT satisfy this requirement. Incidental live ERPNext version lookups SHALL continue to be suppressed on the gateway path, and the response SHALL use unavailable-version semantics without fabricating installed versions.

A gateway turn MAY produce a bounded, server-derived, non-executing business-write intent from which the Frappe control plane creates a pending proposal. That exception SHALL NOT permit write execution, approval, rejection, edit, or tool proxying: those SHALL occur only through separate session-authenticated Frappe methods. The intent SHALL be bounded by the server-derived `write_scope`, SHALL be revalidated by Frappe policy and permissions, and SHALL never be returned to the browser.

Conversational replies and existing cited RAG SHALL remain chat behavior, without claiming ACL retrieval or granting new private-corpus permission. Capability replies SHALL describe only the operations actually available to the requester's capability, including distinguishing metadata inspection from business-record lookups so that a capability reply does not advertise an operation the requester will be refused, and SHALL advertise business-write proposals only when the site's write policy currently permits them. Legacy direct tool access remains governed separately and SHALL NOT become a gateway fallback.

#### Scenario: Natural-language code or business request
- **WHEN** a gateway question selects code/search/explain/file/Git, write, proposal, apply, approval or reset behavior, including in developer mode
- **THEN** deterministic backend enforcement returns unavailable-in-Desk behavior before any corresponding tool or client call, except that a bounded non-executing write intent may become a pending Frappe proposal

#### Scenario: Forced routes and fallbacks
- **WHEN** routing or mocked model output forces code, write, proposal, unauthorized-metadata, troubleshooting-to-code or a fallback/follow-up tool path
- **THEN** operation-specific enforcement refuses it regardless of wording or slash syntax, and the generic execution scope alone does not permit it

#### Scenario: Incidental version lookup
- **WHEN** gateway chat takes a RAG or other path normally fetching ERPNext versions
- **THEN** no live ERPNext call occurs and the response uses unavailable-version semantics without fabricated installed versions

#### Scenario: Explicit operation or approval
- **WHEN** a gateway request attempts search/explain/file/edit/business-write-execution/reset/approval/rejection operation forwarding
- **THEN** it is refused with no tool endpoint proxy, no proposal state transition and no execution path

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

#### Scenario: Proposal creation is not execution
- **WHEN** a gateway turn produces a bounded, server-derived write intent
- **THEN** the control plane validates it, persists a pending proposal and returns the bounded projection, and no target document is created or changed

#### Scenario: Gateway cannot execute or decide a write
- **WHEN** a gateway request supplies or forwards fields, a snapshot, an approval decision, or an execution request for a business write
- **THEN** it is refused before any proposal state transition or target write

### Requirement: Durable tool proposal and approval via Frappe
Frappe SHALL expose authenticated, whitelisted methods to approve, reject, and query durable tool proposals for business writes and code edits, using standard Frappe authentication and session CSRF checks, and SHALL persist an immutable actor/site-bound proposal as defined in `durable-tool-execution` (exact payload/diff, target, reason, expiry, preconditions, correlation). Code-edit proposals MAY retain a Frappe-authenticated creation method. Business-write proposals SHALL be created inside the Frappe `ask()` control plane from a bounded, server-derived, non-executing intent; the browser SHALL NOT create a business-write proposal by submitting fields, a target, a snapshot, or a validation summary.

Business writes SHALL use dedicated session-authenticated methods: `get_write_proposal(proposal_id)`, `decide_write_proposal(proposal_id, decision, reason)`, and `execute_write_proposal(proposal_id)`. `ask` (which may create a proposal), `decide_write_proposal` and `execute_write_proposal` SHALL be POST-only, because Frappe's CSRF check does not cover GET. They SHALL derive actor and site from `frappe.session.user` and `frappe.local.site` and SHALL NOT require or accept `nexmate_service_key`, `_gateway_context`, an actor or site field, a client snapshot, fields, or a validation summary. The browser decision input SHALL be exactly `{proposal_id, decision, reason}` with `decision` one of `approve`, `edit`, `reject`, and execution input SHALL be exactly `{proposal_id}`. `edit` SHALL supersede the current proposal and require a new proposal, hash, and approval. Approval and rejection SHALL be explicit, durable, owner/site-bound, and one-shot. Execution SHALL only occur after stored approval, fresh policy, permission, Permission Level, expiry, snapshot, and target-version rechecks, and target locking, and SHALL be performed through the draft-only native ORM executor for business writes or the separate confined executor for code. Direct browser-to-inference tool, proposal, approval, or execution calls SHALL remain impossible.

The legacy M5 methods SHALL NOT remain a business-write path: `create_tool_proposal` SHALL accept code edits only, `approve_tool_proposal` and `reject_tool_proposal` SHALL refuse business-write proposals, and `execute_tool_proposal` SHALL refuse them before executor selection. Those methods remain session-reachable, so leaving them unguarded would bypass this whole contract.

#### Scenario: Durable proposal created via Frappe
- **WHEN** an authenticated Frappe user's turn yields a valid bounded write intent, or an authenticated code-edit proposal is created through its Frappe method
- **THEN** Frappe persists the immutable proposal with actor/site/expiry/correlation and returns the proposal identifier without executing it

#### Scenario: Approval required before execution
- **WHEN** a proposal exists but has not been explicitly approved by an authorized actor
- **THEN** any execution attempt is refused before tool invocation, even with a valid gateway envelope

#### Scenario: Direct inference proposal bypass refused
- **WHEN** a browser attempts to create or approve a proposal by calling inference directly
- **THEN** the request never reaches inference and no durable proposal is created or approved

#### Scenario: Session owner decides
- **WHEN** the authenticated owner calls `decide_write_proposal` with `approve`, `edit`, or `reject`
- **THEN** the decision is persisted exactly once by the session-derived actor, an `edit` supersedes with a new proposal required, and a `reject` returns a bounded reason to chat

#### Scenario: Browser cannot supply authority or payload
- **WHEN** a browser supplies fields, actor, site, snapshot, validation data, or decides another user's proposal
- **THEN** the method refuses the unsupported input before any state transition or write

#### Scenario: Execution rechecks before writing
- **WHEN** `execute_write_proposal` is called on an approved, unexpired proposal
- **THEN** Frappe rechecks the session identity, target permission and Permission Levels, current policy, snapshot hash, target lock, `modified`, and `docstatus` before the draft-only save, and refuses on any mismatch

#### Scenario: State-changing methods are POST-only
- **WHEN** a GET request targets `decide_write_proposal`, `execute_write_proposal` or `ask`
- **THEN** Frappe refuses it before the handler runs and no proposal is created, decided or executed

#### Scenario: Legacy M5 methods cannot write business data
- **WHEN** an authenticated user calls `create_tool_proposal`, `approve_tool_proposal`, `reject_tool_proposal` or `execute_tool_proposal` for a business write
- **THEN** the call is refused and no business-write proposal is created, decided or executed, while code-edit proposals keep their existing behaviour

## ADDED Requirements

### Requirement: Write scope and proposal projection are server-derived
The gateway SHALL derive a bounded `write_scope` per `ask()` containing only `schema_version` and `policy_version`. It SHALL be omitted when the site kill switch is off, the allowlist is empty, the policy is invalid, or the Phase 1 staging gate is not satisfied; its presence is the availability signal. It SHALL NOT be accepted from the browser and SHALL NOT authorize any write; Frappe SHALL revalidate policy and permissions when a write intent arrives. It SHALL carry no DocType list, field list, mode, limit, enable flag or policy content, so it is protocol metadata rather than administrator configuration and does not weaken the no-configuration rule for metadata or any other envelope field.

The gateway SHALL include at most one bounded `write_proposal` in the final `ask()` response containing exactly `proposal_id`, `conversation_id`, `schema_version`, `policy_version`, `status`, `action`, `doctype`, `docname`, `reason`, `expires_at`, a `preview` of `fields`, `diff`, and `validation`, plus `decision`, `decision_reason`, `can_decide`, and `can_execute`. It SHALL be `null` when no proposal exists. The internal write intent, raw field payload outside the bounded preview, approval snapshot, actor/site configuration, service key, and policy internals SHALL NOT be returned.

#### Scenario: Write disabled
- **WHEN** the site kill switch is off, the allowlist is empty, the policy is invalid, or the Phase 1 staging gate is not satisfied
- **THEN** `write_scope` is absent, no proposal is created, and the capability reply does not advertise business writes

#### Scenario: Proposal projection is bounded
- **WHEN** a pending proposal is returned from `ask()`
- **THEN** it contains exactly the declared projection and no internal snapshot, key, actor/site override, or unbounded intent

#### Scenario: Write scope is not authorization
- **WHEN** inference receives a present `write_scope`
- **THEN** it may formulate an intent only; Frappe independently enforces policy and permission, and no write occurs without approval and execution

#### Scenario: Write scope carries no configuration authority
- **WHEN** the gateway envelope is constructed
- **THEN** `write_scope` contains only `schema_version` and `policy_version`, with no DocType list, field list, mode, limit, enable flag or policy content, and it grants no authority

#### Scenario: No proposal
- **WHEN** the turn produces no write intent, or the intent is refused by Frappe
- **THEN** `write_proposal` is `null` and no proposal is persisted
