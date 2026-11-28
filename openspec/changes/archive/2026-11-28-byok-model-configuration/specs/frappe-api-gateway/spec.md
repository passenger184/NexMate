## ADDED Requirements

### Requirement: Active provider model is server-derived
Frappe SHALL expose authenticated, owner-checked methods to list provider
connections and model catalogs, save a connection, save/remove a model,
delete a connection, set or clear the active model, and test/sync a
connection. The `ask()` method SHALL load the authenticated user's active
connection and enabled model itself and SHALL include a bounded
`model_config` in the upstream inference envelope only when the site
administrator has enabled user model configurations and an active
owner-bound model exists. The browser SHALL NOT supply provider, model,
base URL or API key to inference, and the final response allowlist SHALL
remain unchanged.

The `model_config` SHALL carry only the provider, model, administrator or
fixed base URL, the user key for that request and the cloud-consent flag.
It SHALL be accepted by inference only with a complete valid
service-authenticated gateway envelope; a no-envelope request carrying it
SHALL be refused. The key SHALL never be returned to the browser or written
to logs. Provider test/sync methods SHALL relay to the service-authenticated
`/provider/test` and `/provider/models` routes; the browser SHALL NEVER
call inference directly.

#### Scenario: Active model added to the envelope
- **WHEN** an authenticated Desk user with an active allowed model asks a question
- **THEN** the gateway adds that provider/model configuration to the service-authenticated upstream envelope

#### Scenario: No active model
- **WHEN** the user has no active model or the administrator gate is off
- **THEN** the gateway sends no model configuration and inference uses the server default

#### Scenario: Browser cannot supply a configuration
- **WHEN** a browser supplies provider, model, base URL, key or a configuration object
- **THEN** the gateway refuses the unsupported field and makes no upstream call with it

#### Scenario: Key is never returned
- **WHEN** any list, save, delete, activate, test or sync response is inspected
- **THEN** it contains no key value and no upstream provider response echo

#### Scenario: Provider routes are service-authenticated
- **WHEN** `/provider/test` or `/provider/models` is called without the service credential
- **THEN** it is refused before any provider request, and the browser has no path to call it
