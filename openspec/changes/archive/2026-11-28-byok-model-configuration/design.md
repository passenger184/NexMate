# Design — byok-model-configuration

## Research and industry shape

The BYOK upgrade was checked against four open-source chat platforms on
2026-11-28:

| Project | Connection / key model | Discovery | What we adopt | What we reject |
|---|---|---|---|---|
| Open WebUI | Administrator-managed connections (`OPENAI_API_BASE_URLS` / `OPENAI_API_KEYS`, `OLLAMA_BASE_URLS`), workspace model presets, access control | Provider `/models` and Ollama tags; searchable model selector | Connection vs. model separation; admin-gated local/custom endpoints; grouped/searchable selector | Admin-only BYOK (we need per-user keys) and browser→provider traffic |
| LobeChat | Provider cards; key/proxy URL; **Check**; model list fetch/add; per-agent model | Provider model list + manual add; local Ollama/LM Studio modes | Provider cards, Check/Test, model sync + manual ID, enable/disable, grouped picker | Client-side key storage and direct browser→local mode |
| LibreChat | `librechat.yaml` custom endpoints: `apiKey`, `baseURL`, `models.default`, `models.fetch`, `modelDisplayLabel`; SSRF `allowedAddresses` | `/models` with explicit fallback | Endpoint/model config shape, fetch-vs-manual, display labels, SSRF allowlist concept, partial+retry | User-supplied arbitrary base URLs, client-entered keys, Redis resumable streams |
| Zola | Server-side encrypted per-user `user_keys` (`encrypted_key`/`iv`), env fallback; one key → many models | Static map + Ollama detection; server `/api/chat` | Server-side encrypted key per provider, one key for many models, server proxy | Static-only model map (we add discovery + manual fallback) |

**Decision:** keep NexMate's server-side encrypted, Frappe-owned key model
(the Zola analogue) and adopt the connection → model catalog → check/sync →
grouped selector UX from the others. Do not copy browser-local keys or a
browser→local request mode.

Provider routes checked against LiteLLM docs:
`litellm_proxy/`, `ollama_chat/`, `lm_studio/`, `openai/`, `anthropic/`,
`gemini/`, `openrouter/`, `deepseek/`, `groq/`, and `openai/` with an
administrator `api_base` for Custom OpenAI-compatible.

## Decision record

### D1 — Frappe owns connections, keys and the active model
One `NexMate Provider Connection` carries `owner_user`, `site`, `label`,
`provider`, `api_key` (Password), `cloud_consent`, `consent_at`,
`active_model`, test/sync metadata and child `NexMate Provider Model` rows.
The gateway loads the caller's active connection and enabled model, decrypts
the key for that request, and sends a bounded `model_config` to inference.
Inference persists nothing. This preserves the control-plane/inference split
and avoids a second credential store.

### D2 — One key, many models; one active model per user/site
Models are child rows (`model_id`, `label`, `enabled`, `source` =
`synced|manual`), not separate records. Activating a model clears
`active_model` on every other connection for the same user/site. A blank
`active_model` means the server default. This removes the old
one-key-per-model duplication.

### D3 — Keys are write-only
The browser sends a key only to Frappe's save method. Frappe stores it
encrypted. Every list/summary returns `has_key` only. A blank key on edit
preserves the saved key; `clear_key` removes it and clears the active model.
The key is decrypted only for the gateway envelope or an owner-checked
connection probe; it is never returned, logged, echoed in a provider error,
placed in telemetry or stored in browser storage.

### D4 — Fixed provider matrix; admin-controlled endpoints
| Preset | LiteLLM route | Endpoint | Key | Cloud consent | Discovery |
|---|---|---|---|---|---|
| `ollama` | `ollama_chat/<model>` | `NexMate Settings.ollama_base_url`, else inference `OLLAMA_BASE_URL` | no | no | `GET /api/tags` |
| `lm_studio` | `lm_studio/<model>` | `lm_studio_base_url` | no | no | `GET /v1/models` |
| `litellm_proxy` | `litellm_proxy/<model>` | `litellm_proxy_base_url` | yes | yes | `GET /v1/models` |
| `openai` | `openai/<model>` | fixed `https://api.openai.com/v1` | yes | yes | `GET /v1/models` |
| `anthropic` | `anthropic/<model>` | fixed provider endpoint | yes | yes | `GET /v1/models` |
| `gemini` | `gemini/<model>` | fixed Gemini API | yes | yes | `GET /v1beta/models` |
| `openrouter` | `openrouter/<model>` | fixed OpenRouter API | yes | yes | `GET /api/v1/models` |
| `deepseek` | `deepseek/<model>` | fixed DeepSeek API | yes | yes | `GET /models` |
| `groq` | `groq/<model>` | fixed Groq API | yes | yes | `GET /models` |
| `custom_openai` | `openai/<model>` | `custom_openai_base_url` | yes | yes (unknown endpoint) | `GET /v1/models` |

No browser-supplied base URL is accepted. Local/custom destinations are
administrator settings; cloud presets are fixed. This is the SSRF boundary.

### D5 — One registry/adapter, one transmission site
`rag/providers.py` owns the preset table, URL normalization, model
discovery, error mapping, `complete_text()` and
`stream_chat_completion()`. `rag/generator._complete` keeps the prompt,
egress and grounding gates and calls the adapter; the LiteLLM
`completion()` call remains in one module so the single-transmission guard
still has one place to audit. Provider-specific behavior:
- Groq uses `groq/<model>` (LiteLLM's native route).
- Anthropic discovery uses `x-api-key` and `anthropic-version: 2023-06-01`.
- Gemini discovery strips `models/` from returned IDs so `gemini/<id>`
  routes cleanly.
- `api_base` normalization adds/removes `/v1` exactly once per preset.

### D6 — Discovery, manual fallback and sync
`POST /provider/test` validates connectivity only; `POST /provider/models`
validates and returns normalized IDs. Both are service-authenticated and
send no prompt/history/company content. The gateway merges discovered IDs
into the child catalog, preserving existing rows, `enabled` choices and
manual entries. A manual model ID is always available when discovery is
unsupported or incomplete.

### D7 — Cloud consent per connection
`litellm_proxy`, `custom_openai` and every hosted preset require
`cloud_consent` at save and a request-scoped egress grant in inference.
Ollama and LM Studio are local and require neither. The UI names the data
classes: prompt, conversation history, retrieved company content. Clearing
the key, deleting the connection or switching to the server default revokes
later use. The existing global deny-by-default table is unchanged; the BYOK
grant is an additive, revocable exception for the request only.

### D8 — Administrator gate and endpoints
`NexMate Settings.allow_user_model_configs` (default false) and the
`ollama_base_url`, `lm_studio_base_url`, `litellm_proxy_base_url` and
`custom_openai_base_url` fields are System Manager only. While the gate is
false every save/activate/test method refuses and chat uses the server
default. The test Bench enables it explicitly for the owner's test.

### D9 — Active config is server-derived
`ask()` loads the active connection/model itself. The browser form-field
allowlist is unchanged; a browser-supplied provider/base/key/model config is
refused as unsupported. The final response allowlist is unchanged and never
echoes the key or provider config.

### D10 — Sanitized errors
Provider failures map to bounded codes: `invalid_key` (401/403),
`model_not_found` (404 or model-related 400), `rate_limited` (429),
`unreachable` (timeout/connection), `bad_base_url` (404 on discovery or
missing admin endpoint) and `provider_error`. Provider bodies, headers and
keys are never returned or logged. The UI maps each code to a clear message.

### D11 — Mid-stream partial + Retry
A provider error event is relayed to the drawer with its code; a dropped or
truncated stream is relayed as `interrupted`. In both cases the client keeps
the rendered partial text and shows Retry. The gateway may still persist the
authoritative buffered answer, but it does not publish `reconcile` to erase
what the user already saw and the client does not paint the buffered final
over the partial. Retry re-sends the same question through the same gateway
and authorization; no blind server replay.

### D12 — Migration is additive and reversible
Two new DocTypes and two new Settings endpoint fields migrate normally. The
uncommitted flat `NexMate Model Config` table was empty on the test site; an
idempotent patch removes it. Deleting a connection or disabling the gate
restores the server default. No production migration/write or system cloud
grant is authorized.
