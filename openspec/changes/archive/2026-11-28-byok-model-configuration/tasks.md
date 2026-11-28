# Tasks — byok-model-configuration

Implementation order: prerequisite launcher fix, Frappe records/API, provider
registry, inference/gateway, UI, tests, migration/deploy, docs. Live provider
calls remain the owner's key test; no production site is touched.

## 0. Prerequisite — Desk launcher discoverability

- [x] 0.1 Fix `addDeskEntry()` from `x-style-desk-chat-ui`: wait for
      `header.desktop-navbar` (or observe/retry) instead of falling back to
      a body-fixed button behind the avatar; insert a visible accessible
      launcher into the Desk navbar, re-add on route changes, keep the
      preview toggle.
- [x] 0.2 Add a visibility assertion (viewport bounding rect and not
      covered) to the Node/harness or live check; record the live result.

## 1. Frappe provider records

- [x] 1.1 Add `NexMate Provider Connection` DocType: owner/site, label,
      provider, encrypted `api_key`, consent, active model, test/sync
      metadata and child `NexMate Provider Model` rows (`model_id`,
      `label`, `enabled`, `source`); System Manager-only Desk permission;
      owner/site checks in the helper.
- [x] 1.2 Add `NexMate Settings` fields `lm_studio_base_url` and
      `custom_openai_base_url` beside the existing gate and endpoints;
      System Manager only.
- [x] 1.3 Add `provider_config.py`: fixed preset table, settings summary,
      owner-safe list/get/save/delete, model add/remove/enable, one active
      model, server-derived payload, probe payload, test/sync metadata,
      summaries with `has_key` and no key.
- [x] 1.4 Add whitelisted API methods `get_model_configuration`,
      `save_provider_connection`, `delete_provider_connection`,
      `save_provider_model`, `delete_provider_model`, `set_active_model`,
      `test_provider_connection`, `sync_provider_models`; enforce
      guest/extra-field/owner/gate rules; sanitized failures; no key echo.
- [x] 1.5 Add the idempotent patch that removes the superseded empty
      `NexMate Model Config` DocType/table.
- [ ] 1.6 Verify live: owner isolation, one active model, gate off,
      consent required for cloud, blank edit keeps key, clear disables,
      delete clears active, no key in any summary/error.

## 2. Provider registry and inference

- [x] 2.1 Add `rag/providers.py`: preset matrix, LiteLLM routes, base URL
      normalization, model discovery/parsers, error map, one
      `completion()` transmission site, `complete_text` and
      `stream_chat_completion`.
- [x] 2.2 Groq uses native `groq/<model>`; Anthropic discovery sends
      `x-api-key` + `anthropic-version`; Gemini discovery strips `models/`.
- [x] 2.3 Rewrite `rag/model_config.py` around the registry and
      provider/model payload; keep the server-default `.env` path flexible.
- [x] 2.4 Route `rag/generator._complete` through the adapter; keep the
      per-turn model context and single-transmission guard.
- [x] 2.5 Keep the per-request egress grant: local presets local; cloud
      presets require consent and the declared data classes.
- [x] 2.6 Validate `model_config` and provider probe payloads in
      `service/auth.py`; accept them only with a complete gateway envelope.
- [x] 2.7 Replace `/model/test` with service-authenticated
      `/provider/test` and `/provider/models`; add
      `service/provider_sync.py`; emit a sanitized `provider_error`
      control event from the streaming worker.
- [x] 2.8 Add tests: preset routes, `/v1` and trailing-slash
      normalization, headers, Gemini prefix, error codes, unknown
      providers, key not sent to local providers, server-default path.

## 3. Gateway

- [x] 3.1 Load the active connection/model in `ask()` only when the gate
      is enabled; add the bounded `model_config` envelope; keep the browser
      form and final response allowlists unchanged.
- [x] 3.2 Add owner-checked provider test/sync relays; restrict returned
      codes/models; no key or provider body to the browser.
- [x] 3.3 Preserve partial streamed answers on failure: publish
      `provider_error` with a code or `interrupted`; stop publishing
      destructive `reconcile`; persist the buffered final without painting
      over the partial.
- [ ] 3.4 Verify live: active model included, gate off omitted,
      browser-supplied fields refused, no key in response/logs, test/sync
      uses the service credential.

## 4. UI

- [x] 4.1 Provider cards/tabs for the full matrix; unconfigured
      administrator endpoints are unavailable.
- [x] 4.2 Connection cards with provider, key-saved, consent and
      `Connected` / `Invalid key` / `Unreachable` / `Rate limited` /
      `Endpoint not configured` status.
- [x] 4.3 Connection form: label, write-only key (replace/clear), consent
      for external providers only, read-only endpoint note.
- [x] 4.4 Test & Sync Models, searchable model list, enable/disable,
      manual model entry, remove, set active.
- [x] 4.5 Grouped composer selector by connection with only enabled
      models, Server default and Configure providers shortcut.
- [x] 4.6 Mid-stream partial + Retry with code-specific messages; no
      destructive reconcile.
- [x] 4.7 CSS for provider cards, badges, model list and interrupted
      state using the existing Midnight Signal tokens.
- [x] 4.8 Node harness: settings/provider matrix, connection save, key
      handling, Test & Sync, grouped selector, partial+Retry; `node
      --check` clean.

## 5. Tests and validation

- [x] 5.1 Python suites for providers, provider records, gateway,
      inference/auth and streaming.
- [x] 5.2 Node harness green; `node --check`; `git diff --check`.
- [x] 5.3 `openspec validate byok-model-configuration --strict`,
      `--changes`, `--specs` after the artifact update.
- [x] 5.4 Secret scan: no key, service credential or provider secret in
      bundle, CSS, logs, docs, tests or screenshots.

## 6. Docs and decisions

- [x] 6.1 DECISIONS.md ADR: provider matrix, one connection/many models,
      encrypted write-only keys, admin endpoints, per-request consent,
      sanitized errors, partial+Retry, M7 unchanged.
- [x] 6.2 README/DEVELOPMENT: setup, migration, provider examples,
      discovery/manual fallback, test-site endpoints, key handling and
      owner test steps for cloud BYOK and local Ollama.
- [x] 6.3 docs/UI_SPEC.md: provider cards, Test & Sync, grouped selector,
      key handling, consent warning, partial+Retry.
- [x] 6.4 progress/CURRENT.md/JOURNAL.md/BLOCKERS.md.

## 7. Test Bench migration and deploy

- [x] 7.1 Back up `frontend`; `bench --site frontend migrate`; verify the
      two new DocTypes/tables, the Settings endpoint fields, and the
      legacy empty table removal.
- [x] 7.2 Set `allow_user_model_configs=1` and the test endpoints on
      `frontend` with owner approval; record non-secret values.
- [x] 7.3 Deploy the new bundle/CSS/backend/inference; restart the
      backend and FastAPI; verify settings/provider methods and asset
      delivery. No browser was available for a rendered UI run.
- [x] 7.4 Record dated evidence and limitations; live provider calls are
      the owner's key test, not an offline claim.

## 8. Live owner test (gated on real keys)

- [ ] 8.1 Local Ollama/LM Studio: save, Test & Sync, set active, ask; no
      cloud consent; manual model fallback if discovery fails.
- [ ] 8.2 Cloud BYOK (OpenAI/Anthropic/Gemini/OpenRouter/DeepSeek/Groq):
      key, consent, Test & Sync, set active, ask; verify the key is absent
      from DOM/responses and the answer is grounded.
- [ ] 8.3 LiteLLM Proxy and Custom OpenAI-compatible: admin endpoint,
      proxy key, model discovery/manual ID, consent, ask.
- [ ] 8.4 Switch back to Server default and disable the gate; verify the
      default path and revoked grants.
- [x] 8.5 Record dated live evidence and limitations. The owner's LiteLLM
      Proxy + `deepseek-v4.1-flash` test is recorded in
      `verification-notes.md`; other presets and local generation remain
      unverified. Commit/archive were explicitly authorized by the owner on
      2026-11-28.
