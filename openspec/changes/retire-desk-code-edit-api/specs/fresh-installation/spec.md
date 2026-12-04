## MODIFIED Requirements

### Requirement: Fresh installation is location-independent
The fresh installation SHALL NOT depend on `~/ERPNext-AI`, `config.PROJECT_ROOT`, WSL `172.30.224.1`, `localhost:8081`, or `frappe_docker_copilot_test` container names at runtime. The Frappe application SHALL resolve any remaining path through `frappe.get_app_path` or `site_config` `nexmate_code_root`, never via a hard-coded developer path. The retired Desk code-edit root resolver SHALL NOT be required.

#### Scenario: No developer path in runtime
- **WHEN** the fresh site calls an authenticated, owner-checked Frappe method via `bench --site <fresh-site> execute erpnext_ai_copilot.api.get_model_configuration`
- **THEN** the call succeeds without `ModuleNotFoundError: No module named 'config'` and returns no key material
