## MODIFIED Requirements

### Requirement: Desk cannot reach preserved direct paths
Desk SHALL send chat through authenticated Frappe only. It SHALL NOT call legacy/direct inference endpoints for approval/rejection, file/edit/Git/business operations or error fallback. Read-only code search/explain SHALL travel through the authenticated Frappe `ask` gateway to inference, never a direct browser-to-inference call. Desk reset and transcript restore SHALL go only to the Frappe-owned conversation methods, never to direct inference paths. Gateway scope SHALL also be enforced deterministically before natural-language orchestrator dispatch, not only in frontend handlers. ERPNext business reads and capability-gated DocType metadata SHALL be authorized only in the Frappe control plane, so a direct or unattributed request to inference cannot obtain either. Local start-fresh with no owned conversation SHALL make no deletion/ownership claim. Desk SHALL NOT receive the administrator-controlled metadata access policy, its mode, its configured DocTypes, or any indication of configuration authority through boot information or client-side configuration; the control plane determines all of these server-side.

#### Scenario: Desk actions and failure paths
- **WHEN** chat, tool slash commands, stale approval cards, or gateway failure are exercised in Desk
- **THEN** no direct browser-to-inference requests occur and unavailable operations do not execute

#### Scenario: Owned reset travels through Frappe
- **WHEN** a Desk user starts fresh on an owned conversation
- **THEN** the request goes to the Frappe-owned reset method only, deleting the owned thread server-side

#### Scenario: Natural language cannot reuse legacy tools
- **WHEN** Desk chat routes to code, write, proposal or metadata behavior through natural language, follow-ups or degraded routing
- **THEN** employees are refused before any code tool, developers receive read-only code search/explain through the authenticated Frappe gateway, and every write/edit/reset operation is refused before tool/client execution; metadata is resolved only in the control plane for a developer-capability user whose site's metadata policy permits the DocType

#### Scenario: Metadata policy is not exposed to the browser
- **WHEN** Desk boot information is produced
- **THEN** it contains no metadata access mode, no configured DocType list, and no indication of who may change the policy
