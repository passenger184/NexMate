## MODIFIED Requirements

### Requirement: Existing endpoint inventory retained
Existing direct routes SHALL remain present, except the retired session endpoints and the retired direct business-write execution routes: legacy direct `/orchestrate` `session_id` continuity and the JSON-backed session reset path SHALL be removed, and `/tools/erpnext_write/propose` and `/tools/erpnext_write/apply` SHALL be removed rather than retained as write entry points. Every other inference route except exact `/health` SHALL pass the service-authentication gate, including `/ask`, `/orchestrate`, every remaining `/tools/*` route, preview assets, API documentation and unknown paths. There SHALL be no broad path-prefix or OPTIONS bypass. Production/default/unknown environment requests SHALL require a valid configured credential. Passing the gate SHALL NOT waive endpoint validation, confirmed-edit/write safeguards, or confer end-user permissions or business-write authority.

The three legacy ERPNext read routes — `/tools/erpnext/schema`, `/tools/erpnext/document` and `/tools/erpnext/list` — SHALL be removed. They were deprecated and never conferred end-user authorization; removal is now sequenced because their replacement is the Frappe-native authorization boundary for business reads and the control-plane capability and policy gate for DocType metadata, and because retaining them preserved a route that returned a complete DocType document, including its `permissions` child table, to any service-credential holder with no user attribution. Requests to the removed paths SHALL be refused as unknown operations. The shared-credential read client SHALL be retained only for enumerated remaining consumers and SHALL NOT be reachable from any Frappe-attributed business-user path. No new ERPNext read endpoint, and no new credential consumer, SHALL be introduced.

The retired direct business-write routes SHALL NOT be replaced by an inference-side write endpoint. No inference route SHALL create, approve, reject, edit, or execute a business-write proposal, and a service credential SHALL confer no write authority. Business writes SHALL exist only through the session-authenticated Frappe proposal methods defined in `frappe-api-gateway`.

A credentialed request that carries no gateway envelope SHALL retain its legacy non-ERPNext behavior, but SHALL NOT reach ERPNext business-data reads, DocType metadata, or business writes by any route, because those operations require an authenticated Frappe session and are authorized only in the control plane. Such a request SHALL NOT be permitted to assert Frappe-derived authorization state: it SHALL be refused if it supplies an authorized-context field, an authorization scope, a write scope, or a conversation block, and none of those fields SHALL be consumed or forwarded.

#### Scenario: Direct legacy requests lack credentials
- **WHEN** unauthenticated production requests target `/ask`, `/orchestrate`, any remaining `/tools/*` route, assets or documentation
- **THEN** they are refused before endpoint work

#### Scenario: Authenticated direct tools retained
- **WHEN** a trusted server caller uses a valid credential on an existing direct tool endpoint
- **THEN** its existing validation and confirmation/flag safeguards still apply without new end-user authorization

#### Scenario: Path or method does not evade gate
- **WHEN** a protected request uses OPTIONS, an unknown path or a path merely beginning with `/health`
- **THEN** it does not receive the exact health authentication exception

#### Scenario: Route inventory comparison
- **WHEN** inference routes are compared before and after implementation
- **THEN** every previously existing route remains present behind its specified access rules, except the explicitly retired session-continuity, session-reset, legacy ERPNext read and direct business-write execution paths

#### Scenario: Legacy and gateway separation
- **WHEN** a valid direct legacy request has no gateway envelope
- **THEN** its legacy non-ERPNext behavior remains available under service access rules without authenticated user attribution, while a partial or malformed gateway envelope is refused and legacy `session_id` values confer no continuity

#### Scenario: Retired session paths stay gone
- **WHEN** a caller targets legacy `session_id` continuity or the removed session-reset path
- **THEN** the request is refused explicitly as an unknown/removed operation; no JSON session is created, read, or deleted and no continuity is silently provided

#### Scenario: Legacy ERPNext read routes retained but deprecated
- **WHEN** the route inventory is compared after this change
- **THEN** the three legacy ERPNext read routes are absent and requests to them are refused as unknown operations. The scenario name is retained verbatim because a modified requirement replaces the whole block and archiving refuses to drop an existing scenario name; the outcome it originally asserted, retention, no longer holds

#### Scenario: Legacy read routes confer no user authorization
- **WHEN** a caller reaches one of the removed legacy ERPNext read paths with a valid service credential
- **THEN** the call is refused as an unknown operation and confers no end-user authorization, exactly as it never did while retained

#### Scenario: Unattributed request cannot obtain DocType metadata
- **WHEN** a credentialed request with no gateway envelope requests a DocType's schema, fields or permissions
- **THEN** it is refused before any metadata is retrieved, and no DocType document is returned

#### Scenario: Unattributed request cannot assert authorization state
- **WHEN** a credentialed request with no gateway envelope supplies an authorized-context field, an authorization scope, a write scope, or a conversation block
- **THEN** the request is refused and none of those fields is consumed, forwarded, or treated as Frappe-derived authorization

#### Scenario: User read path does not use legacy ERPNext read routes
- **WHEN** an authenticated Desk user triggers an ERPNext business read
- **THEN** the read is served by the Frappe-native authorization boundary and not by the legacy routes or the shared-credential read client

#### Scenario: Underlying client retained for enumerated consumers
- **WHEN** the shared-credential read client is still required by an enumerated remaining consumer
- **THEN** it is retained rather than deleted, and no Frappe-attributed business-user path remains connected to it

#### Scenario: Direct write execution routes are gone
- **WHEN** a caller targets `/tools/erpnext_write/propose` or `/tools/erpnext_write/apply`
- **THEN** the route is unavailable and no business-write proposal is created, approved, or executed through inference

### Requirement: Frappe-authorized tool execution on every entry point
Every tool execution path, including replacements for legacy/direct `/tools/*` endpoints, SHALL require Frappe-derived identity/site/permission and durable proposal approval before execution, never client-supplied mode, LLM classification, or post-execution filtering. The gateway envelope SHALL be validated like chat envelopes, and execution SHALL recheck authorization immediately before acting. Use of a durable proposal on an unauthorized site or by a non-owner SHALL be refused before retrieval or execution.

For a business write, creation, approval, edit/rejection, and execution SHALL be session-authenticated Frappe methods; the browser SHALL supply only the owned proposal identifier, a bounded decision, and an optional bounded reason. Execution SHALL recheck the live session identity, target permission and Permission Levels, current policy, approval snapshot, expiry, target lock, and target version/`docstatus` immediately before acting, and SHALL refuse a stale, expired, conflicting, replayed, or snapshot-mismatched proposal without overwriting the target. Every denial SHALL be audited.

Side-effecting operations are the subject of this requirement. Authorized ERPNext business reads and capability-gated DocType metadata are not tool execution: they SHALL be served by the Frappe control plane under the live session user, SHALL NOT require, create or execute a durable proposal, and SHALL NOT share the write approval lifecycle. Their authorization SHALL still be re-derived from Frappe on every request rather than carried in a proposal or asserted by inference. For metadata, the re-derived authorization SHALL include the site's administrator-controlled metadata access policy, which SHALL NOT grant, widen or substitute for ERPNext business-record authorization.

#### Scenario: Unauthorized tool path refused before execution
- **WHEN** a caller presents a durable proposal owned by another user or bound to another site
- **THEN** Frappe refuses before any tool invocation, with no state change and with the denial audited

#### Scenario: Legacy direct tool replacement requires durable approval
- **WHEN** a legacy direct `/tools/*` call is replayed without a Frappe persistent proposal and explicit approval
- **THEN** it is refused before execution, even with a valid service credential, and the caller is directed to the Frappe durable flow

#### Scenario: Reads and metadata are not tool execution
- **WHEN** an authorized ERPNext business read or a permitted developer-capability metadata request is performed
- **THEN** it proceeds without a durable proposal and creates no proposal or execution record, while still being authorized against the live session user and, for metadata, the site's metadata access policy

#### Scenario: Legacy direct write replacement requires Frappe
- **WHEN** a legacy direct `/tools/erpnext_write/*` call is attempted with a valid service credential
- **THEN** it is unavailable, no write is executed, and no inference-side substitute path exists

#### Scenario: Stale or replayed approval refused
- **WHEN** an approved proposal is replayed, its target or policy snapshot changed, its expiry passed, or another operation holds the target lock
- **THEN** execution is refused without overwriting the target and the refusal is audited
