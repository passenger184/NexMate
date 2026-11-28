## Why

NexMate currently selects the generation model only through the inference
service's `.env`. Every Desk user gets the same model, there is no in-product
way to point at a local Ollama/LM Studio service, and no way for a user to
bring a key for a hosted provider. The project owner wants the standard
open-source chat pattern: one saved provider connection (one credential),
many models under it, a connection check and model sync, and a grouped model
selector — all with Frappe-owned, encrypted, write-only keys.

This change replaces the uncommitted flat `NexMate Model Config` design with
`NexMate Provider Connection` + child `NexMate Provider Model`, supported by a
single provider registry/adapter in inference. It is still BYOK, not a
blanket cloud consent: each connection is per-user, per-site, explicit and
revocable, and inference checks the grant before every provider call. M7
(release NOT READY, production writes DENIED/PENDING, system cloud/provider
consent NO GRANT) is unchanged.

The prerequisite launcher defect from `x-style-desk-chat-ui` is included: the
Desk launcher was appended before the v16 navbar existed and could sit behind
the avatar. That fix is already implemented in this change's task history.

## What Changes

- **NEW provider connections**: Frappe-owned, owner/site-bound
  `NexMate Provider Connection` records with one encrypted Password key and
  a child `NexMate Provider Model` catalog (`model_id`, `label`, `enabled`,
  `source`), plus `active_model`. Many models share one key. At most one
  connection per user/site has an active model.
- **NEW provider matrix**: Ollama, LM Studio, LiteLLM Proxy, OpenAI,
  Anthropic, Google Gemini, OpenRouter, DeepSeek, Groq and Custom
  OpenAI-compatible. Cloud presets use fixed provider endpoints. Local and
  custom endpoints remain administrator settings, never browser input.
- **NEW single provider registry** (`rag/providers.py`): one LiteLLM call
  site, `validate_connection()`, `fetch_available_models()`,
  `stream_chat_completion()`, `normalize_base_url()` semantics and a
  sanitized error map. Groq uses LiteLLM's native `groq/` route; Anthropic
  model discovery sends `x-api-key` + `anthropic-version`; Gemini discovery
  strips the leading `models/` prefix.
- **NEW model discovery and sync**: service-authenticated
  `/provider/test` and `/provider/models` replace `/model/test`. They contact
  only the provider models endpoint with the saved key and send no question,
  history or company content. The gateway merges discovered IDs into the
  child catalog; a manual model ID remains available when discovery is
  unsupported.
- **NEW gateway methods**: list the owner's connections and catalog, save a
  connection (key write-only, replace or clear), save/remove a model,
  set/clear the active connection+model, test and sync. The browser sends
  only owner-bound identifiers and never a provider endpoint.
- **NEW provider URL normalization**: trailing slashes collapse and `/v1` is
  added or removed exactly once per preset so completion and models URLs do
  not 404 on common base URL spellings.
- **NEW inference config**: the gateway loads the active connection and
  enabled model, decrypts the key for the turn, and sends a bounded
  `model_config` (provider, model, admin/fixed base, key, consent). The
  provider adapter routes it through LiteLLM and the existing egress guard.
- **NEW settings UX**: provider cards/tabs, connection cards with a "Key
  saved" badge and `Connected` / `Invalid key` / `Unreachable` status,
  "Test & Sync Models", searchable model list with enable/disable, manual
  model fallback, and a grouped composer selector with a "Configure
  providers…" shortcut. Cloud consent is required only for external
  providers.
- **NEW mid-stream recovery**: a provider error or dropped stream keeps the
  rendered partial text and offers Retry instead of wiping it. Retry
  re-sends the same question through the same gateway; the eventual answer
  is persisted server-side.
- **MIGRATION**: two new DocTypes, two new Settings endpoint fields, and an
  idempotent patch that removes the superseded empty flat table. The test
  Bench `frontend` migration and asset deploy are part of the tasks;
  production is not authorized.
- **OpenSpec/docs**: update this change's proposal, design, tasks and deltas;
  update the ADR/runbooks at implementation close.

## Capabilities

### New Capabilities

- `model-configuration`: provider connections, child model catalogs, the
  provider matrix, encrypted write-only keys, administrator endpoints, cloud
  consent, active selection, discovery/test, error categories and the
  settings/model-selector UI.

### Modified Capabilities

- `frappe-api-gateway`: the active provider connection and model are
  server-derived and owner-bound; provider test/sync methods are
  service-relayed; the browser allowlists and response allowlist remain
  unchanged.
- `provider-egress-policy`: local presets are local; `litellm_proxy`,
  `custom_openai` and all hosted presets require per-request cloud consent;
  the global deny-by-default table is unchanged.
- `nexmate-chat-ui`: the model selector is a real grouped control and
  mid-stream provider/drop failures preserve the partial answer with Retry.

## Impact

- `rag/providers.py`, `rag/model_config.py`, `rag/generator.py`,
  `rag/egress.py` — registry, per-request config, adapter call site, grant.
- `service/auth.py`, `service/main.py`, `service/provider_sync.py` —
  provider payload validation, `/provider/test`, `/provider/models`,
  provider-error control event.
- `frappe_app/erpnext_ai_copilot/provider_config.py`, new connection/model
  DocTypes, `NexMate Settings` fields, `api.py`, migration patch.
- `frappe_app/public/js/copilot.bundle.js`, `copilot.css`,
  `copilot.bundle.test.js` — provider settings, grouped selector,
  partial+Retry, tests.
- `tests/test_providers.py`, `tests/test_provider_config.py` and updated
  gateway/streaming/UI suites.
- OpenSpec artifacts, `DECISIONS.md`, `README.md`, `DEVELOPMENT.md`,
  `docs/UI_SPEC.md`, `progress/*`.
- One test-Bench migration and service restart; no production change.

## Security posture

- Keys remain Frappe `Password` fields, encrypted at rest, decrypted only in
  the Frappe request process, sent only in the service-authenticated
  gateway→inference envelope, held in memory for the turn, and never
  returned, logged, put in prompts/telemetry or stored in the browser.
- The browser never supplies provider, base URL or key to inference and
  cannot reach the provider test/sync routes. It names only owner-bound
  connection/model identifiers.
- Local/custom endpoints remain administrator settings. Users cannot create
  an arbitrary destination; cloud presets use fixed endpoints.
- Cloud consent is per connection, explicit, revocable by clearing the key,
  deleting the connection or switching to the server default, and checked
  before every provider call for the turn.
- The administrator gate defaults off. The test Bench is enabled explicitly
  for the owner's key test. No system-wide cloud grant, production write or
  release approval is created.
