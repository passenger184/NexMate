## MODIFIED Requirements

### Requirement: Provider connections and model catalogs
Frappe SHALL store provider connections as owner- and site-bound
`NexMate Provider Connection` records. Each connection SHALL have a label,
one provider preset, an API key in a Frappe Password field, a master
`cloud_consent` switch, four independent class switches
(`consent_prompt`, `consent_history`, `consent_company_content`,
`consent_live_result`), a consent timestamp, test/sync metadata, an
`active_model` field and child `NexMate Provider Model` rows (`model_id`,
`label`, `enabled`, `source` = `synced|manual`). Every consent switch SHALL
default off; a saved key SHALL NOT imply any consent. Many models SHALL share
one connection credential. Listing, saving, deleting, model mutation and
activation SHALL be owner-checked for the authenticated user on the current
site; foreign or missing identifiers SHALL be refused without revealing the
record. At most one connection per user/site SHALL have an active model.

#### Scenario: One credential, many models
- **WHEN** a user adds several models to one saved provider connection
- **THEN** all models use the same encrypted credential and the key is not duplicated per model

#### Scenario: Owner-only mutation
- **WHEN** a user lists, edits, deletes or activates a connection or model
- **THEN** only that user's records on the current site are affected and a foreign identifier is refused

#### Scenario: One active model
- **WHEN** the user activates a model under a connection
- **THEN** that model becomes the only active model for the user/site and the previous connection's active model is cleared

#### Scenario: Server default
- **WHEN** the user has no active model or model configuration is disabled
- **THEN** the next chat uses the server-configured default model

### Requirement: Explicit cloud consent and local default
Every cloud connection SHALL carry a master switch ("Allow this connection to
process data in the cloud") and four independent class switches: prompt text,
conversation history, company documents/code, and live ERP results. Every
switch SHALL default off. Saving a cloud key with the master off SHALL be
allowed; using the connection SHALL be refused until the master and the
specific data class are enabled. The provider credential SHALL NOT itself be
consent. Turning the master off SHALL force every class off. The UI SHALL name
the provider and warn that enabled classes leave the machine. Local providers
(Ollama, LM Studio) SHALL require no cloud consent. A grant SHALL apply only to
its provider, only to the selected classes and only to the current request;
revocation SHALL affect the next call. Provider A's grant SHALL NOT authorize
provider B. The server-default cloud provider SHALL have no implicit grant;
local generation remains the default. No per-call approval modal SHALL be
introduced.

#### Scenario: Cloud connection without consent refused
- **WHEN** a user attempts to use a cloud connection whose master switch is off
- **THEN** the chat call is refused before transmission and the connection remains saved

#### Scenario: Cloud consent carried per request
- **WHEN** an active cloud connection has the master and selected classes on
- **THEN** every provider call in that turn carries the per-request grant for only those classes

#### Scenario: Cloud connection saved without consent
- **WHEN** a user saves a cloud connection with a key and the master off
- **THEN** the connection is saved, every class is off, and no chat call uses it

#### Scenario: Per-class consent carried per request
- **WHEN** an active cloud connection has the master and selected classes on
- **THEN** the gateway sends only those classes and every provider call in that turn carries the matching grant

#### Scenario: Missing class denies before transmission
- **WHEN** a cloud connection's grant does not cover a data class used by the turn
- **THEN** inference raises the egress refusal before the provider call and sends nothing

#### Scenario: Local preset needs no cloud consent
- **WHEN** Ollama or LM Studio is active
- **THEN** the call is local and no cloud consent is required

#### Scenario: Revocation takes effect on the next request
- **WHEN** the user turns off the master or a class, clears the key, deletes the connection or clears the active model
- **THEN** the next ask carries no matching grant and does not send that data

#### Scenario: Server-default cloud has no implicit grant
- **WHEN** `GENERATION_PROVIDER` names a cloud provider and no user connection grant exists
- **THEN** the call is refused rather than using configuration as consent

### Requirement: Model settings and grouped selector UI
The Desk drawer SHALL provide a settings action and an in-drawer provider
settings panel with provider cards, saved connection cards, a key-saved
badge, test status, Test & Sync Models, a searchable model list with
enable/disable, manual model entry, and delete. For a cloud connection it
SHALL provide a **Cloud data consent** section with a master switch and four
class switches, all default off, disabled class switches until the master is
on, and a warning naming the provider. The connection card and the composer
SHALL show `Local`, `Cloud: off`, or the selected classes. The composer SHALL
provide a model selector grouped by provider connection, listing only enabled
models plus Server default, with a Configure providers shortcut. Every
rendered control SHALL perform its real behavior; the key input SHALL be
write-only and masked.

#### Scenario: Settings icon opens the panel
- **WHEN** the user activates the settings action in the drawer header
- **THEN** the provider settings panel opens with saved connections, status and Server default

#### Scenario: Consent defaults off
- **WHEN** a user opens a new cloud connection form
- **THEN** the master and all four class switches are unchecked and the class switches are disabled

#### Scenario: One-click per-class enable
- **WHEN** the user turns the master on and selects the needed classes
- **THEN** the save carries exactly those class flags and the chat label shows them

#### Scenario: Grouped selector switches the active model
- **WHEN** the user chooses an enabled model in the composer selector
- **THEN** the owner-checked activate method runs and the next chat uses that model

#### Scenario: No fake providers or models
- **WHEN** the settings panel and selector are inspected
- **THEN** only supported presets and actually enabled models are offered and unconfigured endpoints are not presented as working
