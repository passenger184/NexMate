## MODIFIED Requirements

### Requirement: Installation does not regress gateway authentication and proposal flows
The `bench get-app`/`install-app`/`migrate` packaging change SHALL NOT regress `frappe-api-gateway` authentication, site binding, or durable proposal flows. After a fresh installation, `frappe-api-gateway` SHALL still enforce `Frappe` session `non-Guest`, `frappe.local.site` validated, `X-NexMate-Key` service authentication on `POST /api/method/erpnext_ai_copilot.api.ask` and the normalized write methods (`get_write_proposal`, `decide_write_proposal`, `execute_write_proposal`), and `actor/site` derived from `Frappe` (never browser `actor`/`site` fields). The retired M5 code-edit methods SHALL NOT be required or expected after install.

#### Scenario: Gateway still enforced after fresh install
- **WHEN** a fresh-installed site handles `POST /api/method/erpnext_ai_copilot.api.ask` with `Guest` or with browser-supplied `actor`/`site` fields
- **THEN** it is refused with `unsupported_gateway_fields` or `Authentication required` before any inference turn or proposal is created, and no `tabNexMate Tool Proposal` row is created
