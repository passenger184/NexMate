# Verification notes — byok-model-configuration

## Environment and revision

- Date: 2026-11-28 (provider-connection upgrade).
- Worktree: `~/nexmate-chat-ui`, branch `feat/nexmate-chat-ui`; no commit,
  push or archive performed for this change.
- Test Bench: `frappe_docker_copilot_test`, site `frontend`,
  Frappe 16.31.0 / ERPNext 16.33.0 / app 0.1.0, mounted from
  `NEXMATE_APP_DIR=~/nexmate-chat-ui/frappe_app`.
- Inference: WSL FastAPI from the worktree; health 200.

## Offline evidence

- `python -m unittest discover -s tests`: **789 OK (1 skipped, 0 failures)**.
  New `tests/test_providers.py` covers the registry/routes, `/v1` and
  trailing-slash normalization, Anthropic `x-api-key` +
  `anthropic-version`, Gemini `models/` stripping, Ollama tags, error codes,
  timeouts and the single completion path. New
  `tests/test_provider_config.py` covers owner isolation, one credential with
  many models, cloud key/consent, local key refusal, one active model, clear
  key, discovery merge and gate-off fallback. Gateway/streaming/UI suites
  were updated for `/provider/test`, `/provider/models` and `interrupted`.
- Node harness: **123 PASS, exit 0**, including provider cards, connection
  save with key only to Frappe, Test & Sync status, grouped selector,
  partial+Retry and the existing history/streaming/hostile-input/launcher
  cases. `node --check` clean.
- `openspec validate byok-model-configuration --strict` valid; `--changes`
  5 passed / 0 failed; `--specs` 14 passed / 0 failed. One info records the
  archive-order dependency: the `nexmate-chat-ui` MODIFIED delta requires
  `x-style-desk-chat-ui` to be archived first.
- `git diff --check` clean. Secret scan: only synthetic values
  (`sk-test`, `sk-synthetic`); no real key, service credential or personal
  path entered by the agent.

## Previous flat-record test-Bench state

- The first BYOK implementation was migrated on `frontend` on 2026-11-28
  after a DB+files backup: the superseded `NexMate Model Config` table and
  the original three Settings fields were created; `allow_user_model_configs=1`
  and `litellm_proxy_base_url=http://localhost:4000` were set. The only
  test record was an Ollama model that was deleted; **no provider key was
  entered**. That table was empty when the provider-connection design
  replaced it.

## Test Bench migration and deploy (2026-11-28)

- DB+files backup completed (`20261128_200305-frontend`, database 978.2 KiB,
  public/private files included).
- `bench --site frontend migrate` exit 0; `NexMate Provider Connection` and
  `NexMate Provider Model` tables exist; the old `tabNexMate Model Config`
  table is gone (cleanup patch executed); Settings retains
  `allow_user_model_configs=1` and `litellm_proxy_base_url=http://localhost:4000`.
- New bundle/CSS copied to the frontend assets; bundle and CSS HTTP 200 and
  Desk HTTP 200. Backend restarted; FastAPI restarted from the worktree with
  the new modules; `/health` 200 and `/provider/test` without the service
  key 401.
- Live control-plane smoke through the real Frappe gateway and inference:
  created an Ollama connection (`NMC-00513`), `sync_provider_models`
  returned the sanitized `{"ok": false, "code": "unreachable",
  "detail": "timeout", "models": []}` (Ollama is down), the connection
  summary recorded `last_test_status=unreachable`, and the connection was
  deleted. No provider key was entered. This exercises the full
  gateway→inference→provider discovery path without claiming provider
  success. `/model/test` returns 404; `/provider/test` returns 401 without
  the service key and 200 with it (sanitized result).

## Live owner LiteLLM/DeepSeek test (2026-11-28)

The owner entered a LiteLLM virtual key and ran the panel live; no key was
read, printed or changed by the agent.

- Connection `NMC-00517` (`litellm_proxy`, endpoint
  `http://localhost:49015`) tested `connected`, synced 31 model IDs and
  activated `deepseek-v4.1-flash`. `cloud_consent` is true.
- LiteLLM's own `/model/info` maps that alias to
  `opencode_go/deepseek-v4.1-flash`; this is the upstream route configured
  in LiteLLM, not a NexMate fallback.
- FastAPI telemetry for conversation `NM-00512` records every model-backed
  turn as `model_provider=litellm_proxy`, `model_name=deepseek-v4.1-flash`,
  `error_type=null`; the Selling question used `route=rag`,
  `retrieval_used=true`, `confidence=high`, latency 16.3 s.
- The persisted answer lists the Selling module's customers, quotations,
  orders, invoices, pricing and reports, cites `[1]`/`[2]`/`[8]`, and was
  checked against `data/raw_docs/erpnext/selling.md` and
  `selling-settings.md`: the core content is correct and grounded, with an
  explicit statement that the passages do not enumerate every report.
- Key handling: the DocType column is only a placeholder; the encrypted value
  is the single 120-byte `__Auth` row for
  `NexMate Provider Connection`/`NMC-00517`/`api_key`. No key appeared in
  the settings response, conversation turns or FastAPI log.
- **Still not live-verified:** local Ollama/LM Studio generation, the other
  hosted presets, the manual-model fallback, a second-user owner negative,
  and a rendered-browser run of the full settings panel. The owner test used
  LiteLLM Proxy + DeepSeek only.

## Desk asset-resolution fix (2026-11-28)

Desk rendered `<script src="/copilot.bundle.js">` (404, HTML MIME) because the
monorepo keeps `public/` at the app root, so Frappe's manifest lookup could
not map `copilot.bundle.js` to `/assets/erpnext_ai_copilot/...`. `hooks.py`
now declares explicit asset URLs for both JS and CSS. The backend manifest
contains both mappings, the frontend manifest was synchronized, the site
cache and shared `assets_json` key were cleared, and the backend restarted.
Verified rendered Desk HTML now requests
`/assets/erpnext_ai_copilot/copilot.bundle.js` and
`/assets/erpnext_ai_copilot/copilot.css`; both return HTTP 200 with
`application/javascript` / `text/css`, and `/copilot.bundle.js` is 404.
`tests/test_frappe_isolation.py` pins the two hook values.

## Not yet verified / owner test pending

- **Live UI**: provider cards, Test & Sync, grouped selector and
  partial+Retry are Node-harness tested; no browser was available for a
  rendered UI run of this upgrade.
- **Real provider keys and answers**: the owner must enter local/hosted
  keys, run Test & Sync, set an active model and ask a grounded question.
  The LiteLLM base URL must be reachable from the FastAPI host; Ollama is
  unreachable from WSL (`http=000`).
- **Second-user owner isolation**: helper/API checks are offline-tested; a
  second authenticated user negative was not performed.
- **Archive order**: `x-style-desk-chat-ui` before
  `byok-model-configuration` because of the `nexmate-chat-ui` MODIFIED
  delta. No push/archive.
- No production migration, production write, system cloud-provider consent
  or release approval; M7 remains CLOSED and authoritative, U1–U10
  unchanged.
