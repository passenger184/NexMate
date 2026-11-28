# model-configuration Specification

## Purpose
Per-user, Frappe-owned provider connections for NexMate: a fixed provider
matrix, one encrypted write-only credential per connection, many models
under it, administrator-controlled local/custom endpoints, explicit cloud
consent, a connection test and model sync, an active model used by the
gateway, and an in-drawer settings/model-selector UI.

## Requirements

### Requirement: Provider connections and model catalogs
Frappe SHALL store provider connections as owner- and site-bound
`NexMate Provider Connection` records. Each connection SHALL have a label,
one provider preset, an API key in a Frappe Password field, an explicit
`cloud_consent` flag, a consent timestamp, test/sync metadata, an
`active_model` field and child `NexMate Provider Model` rows (`model_id`,
`label`, `enabled`, `source` = `synced|manual`). Many models SHALL share one
connection credential. Listing, saving, deleting, model mutation and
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

### Requirement: Provider preset matrix
The system SHALL support exactly these provider presets: `ollama`,
`lm_studio`, `litellm_proxy`, `openai`, `anthropic`, `gemini`,
`openrouter`, `deepseek`, `groq` and `custom_openai`. Cloud presets SHALL use
fixed provider endpoints. `ollama`, `lm_studio`, `litellm_proxy` and
`custom_openai` SHALL obtain their base URL from `NexMate Settings`
(Ollama may fall back to the inference `OLLAMA_BASE_URL`). Groq SHALL use
LiteLLM's native `groq/<model>` route; Custom OpenAI-compatible SHALL use
`openai/<model>` with the administrator base URL.

#### Scenario: Full preset matrix offered
- **WHEN** the settings panel loads
- **THEN** every supported preset is listed and an unconfigured admin endpoint is shown as unavailable rather than offered as working

#### Scenario: Fixed cloud endpoint
- **WHEN** an OpenAI, Anthropic, Gemini, OpenRouter, DeepSeek or Groq connection is saved
- **THEN** no per-user base URL is stored or sent and the provider endpoint is fixed

#### Scenario: Administrator endpoint required
- **WHEN** a LiteLLM Proxy, LM Studio or Custom OpenAI-compatible endpoint is not configured
- **THEN** the connection cannot be activated or tested until the administrator configures it

### Requirement: API keys are write-only and never exposed
The browser SHALL submit an API key only to the Frappe save method. Frappe
SHALL store it encrypted in a Password field and SHALL return only whether
a key is present. The key SHALL never be returned in a list, summary,
error, telemetry event or chat response, and SHALL never be written to a
log. A blank key on an edit SHALL preserve the existing key; an explicit
clear SHALL remove it and clear the active model. Local presets SHALL NOT
store a key.

#### Scenario: Key never returned
- **WHEN** the settings panel loads, a connection is saved, or a test/sync runs
- **THEN** no response contains the key value and the UI shows only key-present state

#### Scenario: Blank edit keeps the key
- **WHEN** the user edits a saved connection without entering a new key
- **THEN** the existing encrypted key remains in use

#### Scenario: Clear revokes the key
- **WHEN** the user explicitly clears a saved cloud key
- **THEN** the key and active model are removed and later chats cannot use that connection

### Requirement: Administrator gate and endpoints
`NexMate Settings` SHALL expose `allow_user_model_configs` (default false,
System Manager only), `ollama_base_url`, `lm_studio_base_url`,
`litellm_proxy_base_url` and `custom_openai_base_url` (System Manager only).
While the gate is false, save/activate/test methods SHALL refuse and chat
SHALL ignore stored connections. Local/custom destinations SHALL be
administrator-configured, not per-user, so users cannot point inference at
arbitrary hosts.

#### Scenario: Disabled by administrator
- **WHEN** `allow_user_model_configs` is false and a user attempts to save, activate or test
- **THEN** the operation is refused and chat uses the server default

#### Scenario: Endpoint configured by administrator
- **WHEN** a local or custom connection is saved
- **THEN** its destination comes from the administrator setting, never from the browser's connection record

### Requirement: Explicit cloud consent and local default
`litellm_proxy`, `custom_openai` and every hosted preset SHALL require
`cloud_consent` before save and use. The UI SHALL name the data classes
being sent: the question/prompt, conversation history and retrieved company
content. Consent SHALL be per connection, revocable by clearing the key,
deleting the connection or switching to the server default, and checked by
inference before every provider call for the turn (answer, corrective retry,
NLU and condensation). Ollama and LM Studio SHALL be treated as local and
SHALL NOT require cloud consent. The existing deny-by-default egress policy
and the system default provider's grants SHALL remain unchanged.

#### Scenario: Cloud connection without consent refused
- **WHEN** a user saves a cloud connection without consent
- **THEN** the operation is refused and no chat call uses that connection

#### Scenario: Cloud consent carried per request
- **WHEN** an active consented cloud connection is used
- **THEN** every provider call in that turn carries the per-request grant and a missing grant denies the call before transmission

#### Scenario: Local preset needs no cloud consent
- **WHEN** Ollama or LM Studio is active
- **THEN** the call is local and no cloud consent is required

### Requirement: Server-derived active model
The gateway SHALL load the authenticated user's active connection and
enabled model and include a bounded, server-derived `model_config` in the
downstream envelope only when the administrator gate is enabled and an
active model exists. The browser SHALL NOT supply provider, base URL, model
or key to inference. The final response allowlist SHALL be unchanged and
SHALL NOT echo the configuration or key.

#### Scenario: Active model used
- **WHEN** an authenticated user with an active enabled model asks a question
- **THEN** the gateway includes that owner-bound provider/model configuration in the service-authenticated envelope

#### Scenario: Browser cannot choose a provider
- **WHEN** a browser submits provider, base URL, model or key fields
- **THEN** the gateway refuses the unsupported fields and never forwards them

### Requirement: Connection test and model discovery
Frappe SHALL expose owner-checked test and sync methods. Inference SHALL
expose service-authenticated `/provider/test` and `/provider/models` routes.
The test SHALL contact only the provider's models endpoint with the saved
key, send no question, history or company content, consume no generation
tokens and return only a sanitized status code. Discovery SHALL normalize
model IDs per preset, including stripping the Gemini `models/` prefix, and
SHALL support a manual model ID fallback when discovery is unsupported. The
browser SHALL never call inference directly.

#### Scenario: Test and sync confirm connectivity
- **WHEN** the user runs Test & Sync Models on a saved connection
- **THEN** the provider models endpoint is contacted with the stored key and the UI receives a sanitized status plus model IDs

#### Scenario: Test failure is sanitized
- **WHEN** the provider rejects the key, rate limits, is unreachable, or the endpoint is wrong
- **THEN** the UI receives `invalid_key`, `rate_limited`, `unreachable`, or `bad_base_url` and the key is not exposed

#### Scenario: Manual model fallback
- **WHEN** discovery is unavailable or incomplete
- **THEN** the user can add and enable a model ID manually and it is usable for chat

### Requirement: Model settings and grouped selector UI
The Desk drawer SHALL provide a settings action and an in-drawer provider
settings panel with provider cards, saved connection cards, a key-saved
badge, test status, Test & Sync Models, a searchable model list with
enable/disable, manual model entry, and delete. The composer SHALL provide
a model selector grouped by provider connection, listing only enabled
models plus Server default, with a Configure providers shortcut. Every
rendered control SHALL perform its real behavior; the key input SHALL be
write-only and masked.

#### Scenario: Settings icon opens the panel
- **WHEN** the user activates the settings action in the drawer header
- **THEN** the provider settings panel opens with saved connections, status and Server default

#### Scenario: Grouped selector switches the active model
- **WHEN** the user chooses an enabled model in the composer selector
- **THEN** the owner-checked activate method runs and the next chat uses that model

#### Scenario: No fake providers or models
- **WHEN** the settings panel and selector are inspected
- **THEN** only supported presets and actually enabled models are offered and unconfigured endpoints are not presented as working

### Requirement: Provider mapping and URL normalization
Inference SHALL map each preset to its LiteLLM route and normalize common
base URL spellings (trailing slash, `/v1` once) so completion and model
discovery do not 404. Anthropic discovery SHALL send `x-api-key` and
`anthropic-version: 2023-06-01`; Gemini discovery SHALL use the Gemini API
key and strip the `models/` prefix. The server default SHALL continue to use
the existing environment configuration when no user model is active.

#### Scenario: Preset routes correctly
- **WHEN** a connection is used for chat
- **THEN** the model string and endpoint match the preset table (for example `groq/<model>` or `openai/<model>` with the custom base)

#### Scenario: Base URL variants work
- **WHEN** an administrator saves a base URL with or without a trailing slash or `/v1`
- **THEN** completion and discovery use the normalized endpoint without duplicating `/v1`

### Requirement: Migration and rollback
The change SHALL add two DocTypes and two Settings endpoint fields through
a normal Frappe migration, and an idempotent patch SHALL remove the
superseded empty flat model-config table. Existing users and conversations
SHALL continue to use the server default until they activate a model.
Disabling the gate or deleting a connection SHALL restore the server
default without a destructive rollback. No production migration, production
write or system cloud consent SHALL be authorized by this change.

#### Scenario: Default preserved
- **WHEN** the migration runs and no user model exists
- **THEN** chat continues with the server default model

#### Scenario: Gate off restores default
- **WHEN** the administrator disables user model configurations
- **THEN** stored connections are ignored and chat uses the server default
