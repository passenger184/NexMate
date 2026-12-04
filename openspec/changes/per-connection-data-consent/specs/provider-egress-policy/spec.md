## MODIFIED Requirements

### Requirement: Deny-by-default enforcement boundary
All provider calls — generation, corrective retries, NLU, condensation, embeddings, and evaluation/judge paths — SHALL pass a single enforcement boundary that permits transmission only under an explicit grant and otherwise refuses (never silently downgrades, reroutes, or switches providers). Absence of a grant SHALL deny. Configuration of a provider name, model or credential SHALL NOT itself create a cloud grant; only a local generation provider may be granted by the local-default configuration.

#### Scenario: Ungranted transmission refused
- **WHEN** a provider call has content but no matching grant
- **THEN** it is refused before transmission with a safe code

#### Scenario: No silent fallback
- **WHEN** the granted provider is unavailable
- **THEN** the call fails safely rather than switching to another provider

#### Scenario: Configured cloud provider is not consent
- **WHEN** a cloud provider is named in configuration but no connection/class grant exists
- **THEN** the call is refused before transmission

### Requirement: Data-class grants
Grants SHALL identify permitted data classes, recipient providers, and purpose. Classified content (prompts, history, company documents/code/resolutions, live results, embeddings, telemetry, Debug data) SHALL inherit the strictest applicable restriction on mixed requests. Grant checks SHALL consider locality, the connection master switch, the selected classes and revocation state before sending. A grant for one provider SHALL NOT apply to another provider.

#### Scenario: Mixed request inherits strictness
- **WHEN** a request mixes public and company content
- **THEN** the company-content restriction governs the whole transmission

#### Scenario: Revoked grant denies
- **WHEN** the master switch or a class is turned off, or the connection/key is removed
- **THEN** subsequent calls are refused without restart or redeploy

#### Scenario: Provider isolation
- **WHEN** a grant was issued for provider A
- **THEN** a call to provider B is refused

### Requirement: Secret exclusion
Secrets, credentials, API keys, and transport headers SHALL be excluded from every provider payload regardless of ordinary content approval. The active BYOK key SHALL be included in the egress secret scan for the turn. Transport authentication material SHALL NOT enter model context.

#### Scenario: Secrets never transmitted
- **WHEN** payloads are inspected across all provider paths, including retries and evaluation
- **THEN** no secret or credential material is present even when the surrounding content is permitted

#### Scenario: Active key never enters a prompt
- **WHEN** the active BYOK key appears in a message or generated prompt
- **THEN** the call is refused before transmission

### Requirement: Per-request BYOK cloud grant
Inference SHALL treat the active user provider connection as a request-scoped egress grant. Ollama and LM Studio SHALL be treated as local and SHALL NOT require a cloud grant. Every other preset SHALL be permitted only when the gateway supplies `cloud_consent` true and a non-empty `data_classes` selection drawn from prompt, history, company_content and live_result; every provider call in that turn SHALL check the exact class. A missing master, missing class, unknown class or false grant SHALL deny the call before any transmission. Clearing the key, deleting the connection, turning off the master or a class, or clearing the active model SHALL revoke the grant for subsequent requests. The server-default cloud provider SHALL have no implicit grant. The BYOK grant SHALL NOT authorize another user, another site, another provider, the system default provider, or any purpose outside the request's model configuration. A connection test or model discovery SHALL send no user content and SHALL NOT require cloud consent.

#### Scenario: Consented cloud call
- **WHEN** a user's active cloud connection has the master and the needed class on
- **THEN** each provider call in that turn carries the matching per-request grant for only those classes

#### Scenario: Missing consent denies before transmission
- **WHEN** a cloud connection has no master consent or the grant does not cover a data class
- **THEN** inference raises the egress refusal before the provider call and sends nothing

#### Scenario: Local preset stays local
- **WHEN** Ollama or LM Studio is active
- **THEN** the call is local and no cloud grant is required or implied

#### Scenario: Revocation takes effect on the next request
- **WHEN** the user turns off the master/class, clears the key, deletes the connection or clears the active model
- **THEN** the next ask has no matching grant and does not use that provider

#### Scenario: System default unchanged
- **WHEN** no user model is active
- **THEN** only the local generation provider retains its local-default grants; a configured cloud provider has no grant
