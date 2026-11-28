## ADDED Requirements

### Requirement: Per-request BYOK cloud grant
Inference SHALL treat the active user provider connection as a
request-scoped egress grant. Ollama and LM Studio SHALL be treated as local
and SHALL NOT require a cloud grant. `litellm_proxy`, `custom_openai` and
every hosted preset SHALL be permitted only when the gateway supplies
`cloud_consent` true, and every provider call in that turn (answer,
corrective retry, NLU and condensation) SHALL check the grant for the
declared data classes: prompt, conversation history and company content.
A missing or false grant SHALL deny the call before any transmission.
Clearing the key, deleting the connection or clearing the active model
SHALL revoke the grant for subsequent requests.

The global deny-by-default grant table, the system default provider's
grants, local embeddings and local evaluation SHALL remain unchanged. The
BYOK grant SHALL NOT authorize another user, another site, the system
default provider, or any purpose outside the request's model configuration.
A connection test or model discovery SHALL send no user content.

#### Scenario: Consented cloud call
- **WHEN** a user's active LiteLLM, Custom OpenAI-compatible or hosted connection has cloud consent
- **THEN** each provider call in that turn carries the per-request grant for the declared data classes

#### Scenario: Missing consent denies before transmission
- **WHEN** a cloud connection has no consent or the grant does not cover a data class
- **THEN** inference raises the egress refusal before the provider call and sends nothing

#### Scenario: Local preset stays local
- **WHEN** Ollama or LM Studio is active
- **THEN** the call is local and no cloud grant is required or implied

#### Scenario: Revocation takes effect on the next request
- **WHEN** the user clears the key, deletes the connection or clears the active model
- **THEN** the next ask has no grant and does not use that provider

#### Scenario: System default unchanged
- **WHEN** no user model is active
- **THEN** the existing deny-by-default grants for the server default provider remain exactly as before
