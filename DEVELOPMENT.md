# DEVELOPMENT.md — Environment & Workflow

Development runbook for NexMate. `ARCHITECTURE.md` is the sole canonical
HLD; `README.md` provides onboarding, `EVALUATION.md` defines acceptance,
and `progress/` records dated evidence. Commands below describe local
development, not a certified production deployment.

## Environment (WSL/Linux)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Copy and edit the env file — sets which generation provider/model to use
cp .env.example .env

# Run the FastAPI service
uvicorn service.main:app --host 127.0.0.1 --reload --port 8000
```

Do NOT install Ollama inside WSL if it's already installed and running on
Windows — see "Using Windows-hosted Ollama from WSL" below. Only run the
`curl ... ollama.com/install.sh` step if you specifically want a *second*,
WSL-local Ollama instance instead.

## Authenticated boundary configuration

Configure the boundary before using the service commands above. These are
operator instructions, not evidence of installation or production approval.
The original configuration documentation did not inspect actual `.env` or
site settings. In the 2026-09-17 acceptance session, the operator shell read
the adjacent `frappe_docker` `.env` through name-filtered output; nonsecret
values were visible and are not reproduced here. The target repository's
actual `.env` was not read; no credentials were used or changed.

| Inference environment key | Default and behavior |
|---|---|
| `NEXMATE_ENV` | `production`; only exact `development` can enable the exemption. Unknown values emit a safe diagnostic and never enable it. |
| `NEXMATE_DEV_UNAUTHENTICATED` | `0`; only exact `1` together with `development` allows missing-header requests. |
| `NEXMATE_SERVICE_KEY` | Unset; required for protected production calls. Exactly 64 hexadecimal characters, non-repetitive, generated from at least 32 random bytes. Blank is invalid. |
| `NEXMATE_FRAPPE_SITE` | Unset; gateway calls require an exact match to the authoritative `frappe.local.site`. Not a public URL, tenant selector or repository mapping. |

| Server-side Frappe site configuration | Default and behavior |
|---|---|
| `nexmate_service_key` | No usable default; must be the identical inference credential. Missing/invalid values refuse even if inference development access is enabled. |
| `copilot_api_base` | Required by the gateway; trusted HTTP(S) service base, resolved from the Frappe server. No URL credentials, query or fragment. Gateway appends `/orchestrate`, does not forward browser targets and does not follow redirects. |
| `nexmate_developer_roles` | `[]`; a JSON list of explicit role names. Only a matching actual user role selects developer persona. Malformed mappings log a safe code and use employee. No implicit Administrator/System Manager elevation. |
| `nexmate_inference_timeout` | `300` seconds; finite JSON number strictly greater than 0 and at most 900. Strings, booleans and null are invalid. |

| Desk-editable NexMate administrator surface | Default and behavior |
|---|---|
| `NexMate Settings` → `metadata_access_mode` | No permissive default: an absent, unset, invalid or unreadable policy **denies** metadata access. `all` permits any eligible existing DocType; `allowlist` permits only the DocTypes in `NexMate Metadata DocType Rule`. Development/testing posture is `all`; an administrator may choose `allowlist` for production. `all` exposes structural information from custom applications and is not automatically appropriate for production. Only System Manager may change it; Developer capability confers no configuration authority. Read uncached per decision; committed changes take effect on the next request. |

The gateway uses a 5-second HTTP connect timeout and the configured read
timeout. The read timeout limits waiting for response data, not total
request duration. It supplies neither cancellation nor retry semantics;
HTTP, timeout, transport, malformed/oversized-response and redirect failures
produce sanitized gateway errors with no unauthenticated or direct-browser
fallback. No automatic gateway retry is added. Upstream response size is
bounded to 1 MiB. Desk start-fresh does not cancel work already in progress.

### Provisioning, rotation and safe rollback

Provision a fresh secret through a trusted cryptographic random generator
and protected operator configuration workflow. Do not use a memorized value,
example/test credential or a repeated pattern. Runtime validation rejects
64-character hex strings composed of repeated blocks of length
1, 2, 4, 8, 16 or 32 (case-insensitive pattern check); this strength-shape
check cannot certify randomness. Credential comparison is constant-time over
exact bytes, so retain identical spelling/case on both servers.

Keep the credential only in protected inference environment configuration
and Frappe's server-side `site_config.json`. Do not print it in evidence,
command history, logs, prompts, boot data, browser storage or bundles; do
not stage/commit it. Use protected private transport and retain localhost
binding unless separately authorized network exposure is required. The
existing boot helper still exports the legacy address, not the key; Desk
ignores that address. The gateway has no address fallback from boot defaults.

Rotate both server settings during a controlled maintenance window and
reload the affected processes/configuration. There is one accepted key, no
secondary-key or unauthenticated fallback: a mismatch refuses service calls
and the gateway returns a sanitized failure. Review rollback by retaining
inference authentication and operation-specific backend enforcement gates, or disabling
Desk chat. Never restore an unauthenticated inference deployment, send the
key to a browser or enable production development bypass. Source review and
synthetic mismatch/failure tests are not a performed deployment rollback.

### Explicit standalone development and health

For unauthenticated preview or the credential-free legacy examples in
README, enable BOTH settings on the local service:

```bash
NEXMATE_ENV=development NEXMATE_DEV_UNAUTHENTICATED=1 \
  uvicorn service.main:app --host 127.0.0.1 --port 8000
```

Before starting, remove the blank `NEXMATE_SERVICE_KEY=` line copied from
`.env.example` and unset any inherited environment value, or supply a valid
key. Merely leaving the line blank is invalid; merely unsetting the shell
variable is insufficient if dotenv reloads a blank assignment. The exemption
requires no credential header and a valid or genuinely unset key. Supplied
invalid/empty/duplicate/nonmatching credentials still refuse in development;
a supplied header with an unset key cannot authenticate. Origin, Host,
forwarded headers, browser path and localhost never enable this exemption.

Exact `/health` always returns only `{"status":"ok"}`, including with
missing/invalid key configuration. It is public minimal liveness, not
readiness: it does not test providers, ERPNext, authorization or indexes.
The ordinary service startup still loads the index. Every other HTTP path
passes authentication, including `/ask`, `/orchestrate`, all current
`/tools/*`, `/ui` assets, API docs, unknown paths and OPTIONS; `/health/` and
other prefix matches are not exempt.

### Desk scope and transitional state

Desk uses only authenticated Frappe `erpnext_ai_copilot.api.ask`, relying on
standard non-guest authentication and session CSRF checks. The server
constructs user/site/mode, the retrieval authorization scope, and exact
`execution_scope="frappe-attributed"`; inference requires service authentication
and validates the complete envelope and fixed site before history/routing/
retrieval. Partial or invalid envelopes cannot downgrade to legacy mode,
even under development exemption.

Backend request-local enforcement denies the `code` route pre-entry in both
personas and routes `erpnext` turns to the Frappe control plane for
authorization, including natural-language,
troubleshooting, rewritten follow-ups and degraded routing. A request without
a complete valid envelope is refused if it carries an authorized-context
field, an authorization scope, or a conversation block. Incidental
ERPNext version lookups are suppressed; versions report unavailable.
Existing conversational/cited cached RAG continues, not live file tools.
Retrieval is authorization-scoped (site/visibility/roles pre-filtered
before fusion), not full ERPNext permission parity. The gateway exposes the `ask` proposal projection plus the session-authenticated
`list_write_proposals` / `get_write_proposal` / `decide_write_proposal` /
`execute_write_proposal` methods. The Desk proposal inbox (POST-only,
owner/site-bound, opened from the header) lists the owner's pending and
approved proposals, restores the exact bounded projection, and offers approve,
request-changes, reject and a separately confirmed execute for an approved,
`can_execute` proposal; the payload card itself stays read-only. There are no
`cur_frm` proposals and no gateway tool/reset operations. The Desk capability pill shows the server-derived persona
(developer/employee) and is not a selectable control; a browser-supplied mode
is refused as an unsupported field.

Desk slash commands and stale approval/rejection cards are unavailable.
New chat starts a new owned conversation and never deletes or modifies the
previous thread — history lists, restores and (only via the explicit,
confirmed reset action) deletes the caller's own threads; the transcript
restores from the owner's thread on reload within the gateway's bounded
window. Old responses are ignored
locally, not cancelled remotely. Caller-owned `session_id` continuity is
retired: legacy identifiers are refused explicitly, and the JSON session
store is removed (leftover files are never read; preview is stateless).
Preview retains tool behavior behind the dual opt-in, never as Desk fallback.

This increment is not full G2/M2, production readiness, a corpus permission
grant, release/production-write approval or private-data cloud consent.
On 2026-09-17 the user explicitly authorized the handoff (task 7.3) despite
pending Bench verification (6.3). The next milestone requires a separately
approved `frappe-owned-conversation-state` change: Frappe-owned persistent
records, authenticated user ownership, site association, persistence across
inference restarts, removal of caller-controlled session ownership, explicit
migration/compatibility and eventual removal of the JSON store. This is a
handoff only, not successor creation or implementation; remaining HLD
contracts and real Bench/Desk evidence stay open.

## Using Windows-hosted Ollama from WSL

Ollama on Windows listens on `127.0.0.1:11434` by default, which is
Windows' own loopback address — WSL2 is a separate lightweight VM and
cannot reach `127.0.0.1` on Windows through that address by default (this
is different from the reverse direction: Windows *can* reach WSL2 services
via `localhost` automatically). Two things need to happen:

1. **Make Ollama listen on all interfaces, not just localhost.** On
   Windows, set an environment variable and restart Ollama:
   - Open "Edit environment variables for your account" (Windows search),
     add a new variable `OLLAMA_HOST` with value `0.0.0.0`.
   - Quit Ollama fully (check the system tray) and reopen it so it picks up
     the new setting.

2. **Find the address WSL should use to reach Windows**, and try in this
   order:
   - First just try `http://localhost:11434` from WSL (`curl
     http://localhost:11434` ) — recent WSL versions with "mirrored"
     networking mode make this work directly. If you get a response, use
     `OLLAMA_BASE_URL=http://localhost:11434` in `.env` and you're done.
   - If that fails, get the Windows host IP from inside WSL:
     ```bash
     cat /etc/resolv.conf | grep nameserver
     ```
     Use that IP as `OLLAMA_BASE_URL=http://<that-ip>:11434` in `.env`.
   - Verify with `curl http://<that-ip>:11434` from WSL — you should get
     Ollama's "Ollama is running" response.

Once `OLLAMA_BASE_URL` in `.env` points at a reachable address, `litellm`
will use it automatically for `GENERATION_PROVIDER=ollama` — no code
changes needed.

## Switching the generation provider/model

Edit `.env` and restart the service — nothing else changes:

```bash
# Local, via your existing Windows Ollama install
GENERATION_PROVIDER=ollama
GENERATION_MODEL=llama3.1:8b
OLLAMA_BASE_URL=http://localhost:11434   # or the host IP, see above

# OR: cloud, via Claude
GENERATION_PROVIDER=anthropic
GENERATION_MODEL=claude-sonnet-4-5
ANTHROPIC_API_KEY=sk-ant-...

# OR: cloud, via OpenAI
GENERATION_PROVIDER=openai
GENERATION_MODEL=gpt-4o-mini
OPENAI_API_KEY=sk-...
```

To try a different local Ollama model, pull it once (on Windows, since
that's where Ollama runs): `ollama pull mistral:7b`, then set
`GENERATION_MODEL=mistral:7b` in `.env` and restart the service. No
reinstall of Ollama itself is ever needed to change or add models.

## Coding standards

- Python: type hints on public functions, docstrings on modules and
  non-trivial functions.
- No bare `except:` — catch specific exceptions, log and surface failures
  per `AGENTS.md`'s "fail loud" principle.
- Config (model names, chunk size, k, file paths) lives in one place
  (`config.py` or `.env`), not scattered as magic numbers.
- Commit incrementally per milestone (ingestion working, retrieval working,
  API working, UI working) — not one giant commit at the end.

## Project structure

Historical phase specs preserve their original layouts, not current work
prohibitions. The accepted sequence was public RAG, code tools, company
knowledge, memory, ERPNext reads, orchestration, employee mode, and ERPNext
writes (Phases 1–8). Follow `ROADMAP.md` and the approved OpenSpec change
for post-roadmap scope; `ARCHITECTURE.md` alone defines the HLD.

## Release and deployment lifecycle — target, not delivered

The approved direction is one NexMate application source for ordinary Bench
and Docker, with authenticated Frappe control/state ownership and separate
private inference. Docker packaging, root-repository Bench installation,
real Desk assets and install/update parity remain unverified; a proxy is
not a substitute for the target authorization boundary.

Future release gates: Git source -> packaged Frappe app -> tests/lint and
compatibility checks -> Bench/Docker install/update plus patches/migrate ->
backup/restore and rollback verification -> explicitly approved release.
These are future checks, not commands run or gates passed by this document.
`frappe_app/pyproject.toml` currently uses dynamic versioning from
`frappe_app/erpnext_ai_copilot/__init__.py` (`0.1.0`) and declares Frappe
`>=16`, matching the v16 product target. The supported version matrix,
versioning policy and monorepo-to-Bench packaging path remain unresolved;
normal Frappe patches/migrate are the target migration mechanism.
See `EVALUATION.md` for acceptance and `docs/OPEN_SOURCE_LAUNCH_SPEC.md`
for the future launch checklist. Release approval does not authorize
production writes; `SECURITY.md` still governs them.

## Running the test set

See `EVALUATION.md` for the question set, historical phase acceptance and
future production gates. Test results must identify their date and scope;
mocked routing or stub-DOM checks are not real Bench/Desk verification.

Use the configured project `.venv`, not an unrelated system interpreter.
The documented Python discovery command after activating it is:

```bash
python -m unittest discover -s tests
```

The Vue checks are:

```bash
cd frappe_app
corepack yarn typecheck
corepack yarn test
corepack yarn build
```

The Vitest suite boots the real bundle against a jsdom stub for the Desk
drawer (navbar entry, history, realtime deltas, send/stop, hostile-input
inertness, static CSS-scoping assertions on the stylesheet source) and the
stateless preview. jsdom cannot exercise computed styles: live
stacking/leakage and theme checks are the change's gated live-verification
section, not harness claims. Streaming prerequisites:
the socket.io/websocket service must run on the Bench for delta delivery;
the trigger is the server-constructed `Accept: application/x-ndjson`
header on `/orchestrate` (never browser input), and without realtime the
complete buffered answer still arrives through the normal response.

## Permanent local live environment (127.0.0.1:8099)

`http://localhost:8099` is the owner-facing disposable live site
(`nexmate-live.localhost`, Frappe 16.31.0 / ERPNext 16.33.0, MariaDB 11.8,
Redis). It runs only in the private Docker Engine inside the NexMate WSL
distro, published on the loopback interface, and keeps its site volumes across
deploys. It is not production: never point it at production data, enable
production writes or expose it on a LAN interface.

- Stack definition: `scripts/live/compose.yaml`. Named volumes and the
  `nexmate_live` project are stable, so deployments preserve the site
  database and uploaded files; long-running services use
  `restart: unless-stopped`.
- Deploy the current checkout with `scripts/deploy-live.sh`. It brings the
  stack up, builds the Vue bundle on the host (the Frappe image ships no
  Node/Yarn), replaces the copied `public/dist` and `public/preview` assets,
  updates only the two `copilot.bundle.*` keys in
  `sites/assets/assets.json`, runs `bench migrate` and `clear-cache`,
  restarts frontend/backend/websocket, and fails unless
  `http://localhost:8099/` and both bundle files return HTTP 200.
- Auto-deploy: `scripts/live/auto-deploy.sh` runs as the
  `nexmate-live-deploy` systemd service in the NexMate WSL distro. It polls
  `origin/main` every 60 seconds, fast-forwards the watcher-owned checkout
  `/home/nexmate/nexmate-deploy`, and runs the deploy script. Never edit or
  push from that checkout; push to GitHub and let the watcher deploy.
- Secrets: `/home/nexmate/nexmate-live/.env` (untracked, mode 600) holds
  `DB_ROOT_PASSWORD` and `SITE_ADMIN_PASSWORD`; generate them once with
  random values. The deploy script never prints them. Sign in to Desk as
  `Administrator` with the site admin password.
- First run needs the pinned images (`frappe/erpnext:v16.33.0`,
  `mariadb:11.8`, `redis:6.2-alpine`) and enough disk for the Frappe image
  and volumes. The one-shot `create-site` service creates the site, installs
  `erpnext` and `erpnext_ai_copilot`, then migrates.
- Manual reset, destroying this disposable site only:
  `docker compose --project-directory /home/nexmate/nexmate-live --env-file
  /home/nexmate/nexmate-live/.env -f scripts/live/compose.yaml down -v`.
- Desk and the Copilot drawer load from the app bundle; a generated answer
  additionally needs the separate FastAPI inference service and an enabled
  provider connection, which this stack does not start.
- The image cannot run `bench build` (no Node/Yarn); the host build plus
  copied `dist` is a local verification workaround. The product path remains
  `bench build` (`R06`/`frappe-app-packaging`).

### Disposable Bench and asset caveats

The live stack is also a disposable verification Bench. Use only a dedicated
site; never migrate or activate writes on a shared or production site.

- `bench build` needs Node/Yarn, which the frappe/erpnext image does not
  ship. The live stack therefore builds on the host with `corepack yarn
  build` and copies `public/dist` and `public/preview` into the shared assets
  volume. This is a **local verification workaround, not the product build**;
  the product path stays `bench build` (`R06`/`frappe-app-packaging`).
- Desk includes the bundle through bare `app_include_js` / `app_include_css`
  names resolved by `assets.json` to the hashed build output. With the approved
  shared assets volume, `bench build --app erpnext_ai_copilot --hard-link`
  writes those files; that is the product path. The 2026-11-29 disposable run
  first established the manual copy now automated by
  `scripts/deploy-live.sh`; that remains a test workaround, not the install
  path.
- Before Phase 1 packaging verification, back up the backend and frontend
  `/home/frappe/frappe-bench/assets` trees. Initialize the shared assets
  volume only from the running ERPNext 16.33.0 backend tree or an
  ERPNext-version-matched builder; never initialize it from the retired
  `frappe_docker-assets-init` image. After mounting the shared volume, verify
  that backend and frontend resolve the same `assets.json` inode/content and
  that the Frappe/ERPNext keys are still present. To roll back, detach the
  shared volume, restore each backed-up assets tree, and restart only the
  affected services during the approved maintenance window.
- The FastAPI inference service needs `PROJECT_ROOT` pointing at
  the index, `NEXMATE_FRAPPE_SITE` set to the site, the site_config
  `nexmate_service_key`, and the site configured with
  `copilot_api_base=http://<reachable-host>:8000`. The permanent live stack
  does not start inference. On a Docker Desktop host `host.docker.internal`
  is available; on the plain WSL Docker Engine add
  `extra_hosts: ["host.docker.internal:host-gateway"]` or use the bridge
  gateway address, then verify `/health` from inside the backend container.
- The frontend `/socket.io` needs Host/Origin aligned (or the frontend
  hostname), otherwise realtime falls back to the buffered delivery path.
- The test site needs a `NexMate Developer Role Rule`
  (target_role = System Manager): `NexMate Settings` saves with
  `metadata_access_mode=all` and **no role rows**, and the default derives
  `employee` for everyone — including Administrator (no implicit
  elevation).
- Generation reachability: Ollama must be reachable from the inference
  process at its configured `OLLAMA_BASE_URL` (for example
  `http://<host>:11434`). When it is unreachable, streaming answers are
  blocked (recorded per change, never claimed) while the drawer, history and
  theme surface remain verifiable.

### Live write-lifecycle verification

Use a dedicated disposable site with the app installed and migrated. On the
2026-11-29 run this was Frappe 16.31.0 / ERPNext 16.33.0 with MariaDB 11.8;
the suite is version-agnostic within the v16 target.

```bash
# In the Bench environment (from the sites directory so Frappe log paths
# resolve, using the Bench virtualenv):
NEXMATE_LIVE_FRAPPE=1 NEXMATE_LIVE_SITE=<disposable-site> NEXMATE_LIVE_SITES_PATH=/path/to/frappe-bench/sites ./env/bin/python -m unittest erpnext_ai_copilot.tests.test_live_write_lifecycle -v
```

Prerequisites: the site is configured for the **staging** write gate, with a
`NexMate Settings` Customer rule and writable fields; the suite creates and
removes its own users, custom permlevel probe and business records. It is
skipped without the environment flag. Do not run it against a site you do not
own or against production. The suite does not test multi-process workers,
Frappe request-wrapper rollback, process-restart retrieval or a second real
site. For the read-only card, build the frontend and open Desk as described
above; approval and execution controls are intentionally absent.

### Provider settings (BYOK) on the test Bench

Provider connections are a normal Frappe migration plus an administrator
gate. Test-site steps (owner approval required; no production):

```bash
# 1. Back up, then migrate the new DocTypes, Settings fields and the
#    legacy empty-table cleanup patch
docker exec <backend> bash -lc 'cd /home/frappe/frappe-bench &&   bench --site frontend backup --with-files &&   bench --site frontend migrate'

# 2. Enable and set the administrator endpoints (System Manager / test only)
bench --site frontend execute frappe.db.set_single_value   --args '["NexMate Settings","allow_user_model_configs",1]'
bench --site frontend execute frappe.db.set_single_value   --args '["NexMate Settings","litellm_proxy_base_url","http://localhost:4000"]'
# Optional local/custom endpoints: lm_studio_base_url, custom_openai_base_url.
# ollama_base_url may stay blank to use the inference OLLAMA_BASE_URL.
```

Then restart the backend and the FastAPI service so the new gateway and
inference modules load. In the drawer, the gear opens **Provider settings**;
add a connection, run **Test & Sync Models**, enable a model, then **Use**.
The active model is sent by the gateway in the service-authenticated
envelope; the browser never sends provider, base URL or key to inference.

A cloud connection's **Cloud data consent** section has a master switch and
four class switches (prompt text, conversation history, company
documents/code, live ERP results). All default off, including for existing
connections after migration; the saved key is not consent. Turning the
master off forces every class off. Local Ollama/LM Studio needs no consent.
The composer shows `Cloud: off`, `Local`, or the enabled classes. A cloud
call is refused until the needed class is enabled; a provider test still
works with consent off because it sends only the key to the models endpoint.

- **Matrix:** Ollama, LM Studio, LiteLLM Proxy, OpenAI, Anthropic, Gemini,
  OpenRouter, DeepSeek, Groq and Custom OpenAI-compatible. Groq uses
  `groq/<model>`; Custom OpenAI-compatible uses `openai/<model>` with the
  administrator base URL.
- The LiteLLM base URL is the address **reachable from the FastAPI host**
  (`http://localhost:4000` if LiteLLM runs in the same WSL host; use the
  Windows host address if it runs on Windows). It is an administrator
  setting, not a per-user field.
- Ollama uses the administrator endpoint or, when blank, the inference
  `OLLAMA_BASE_URL`; it needs no key. LM Studio uses its administrator
  endpoint and no key.
- Hosted presets use fixed endpoints and the user's key.
- Cloud consent is per connection. Inference checks the request grant for
  prompt, history, company content and live results on every call. Clearing
  the key, deleting the connection or disabling the gate revokes it.
- Keys are write-only: enter a key to save/replace it; leave the field blank
  on edit to keep the stored key. The list shows only "Key saved"/"No key".
- Test & Sync sends no question or company content; it is
  service-authenticated and the browser cannot call it. Discovery results
  merge into the model list; a manual model ID is always available.
- Common base URL spellings (trailing slash, with or without `/v1`) are
  normalized per preset. A 404 during completion usually means the wrong
  model ID or admin endpoint; the UI reports `Invalid key`, `Model not
  found`, `Rate limited`, `Unreachable` or `Endpoint not configured`.

## Index generations and egress grants (operator runbook)

Retrieval serves one active index generation (`data/generations/`, pointer
`active.json`); the pre-generation store is `gen-0-legacy`. The steps below
are operator actions from the repo root with the project `.venv` (never from
Bench containers):

```bash
# 1. Backfill ACL metadata onto the live collection (vectors untouched),
#    keeping a JSONL metadata backup for rollback:
.venv/bin/python -c "
from rag import generations
generations.backfill_acl_metadata('erpnext_docs', 'frontend',
    backup_path='/tmp/gen1-metadata-backup.jsonl')"

# 2. Seed a staged copy, write its manifest, verify, and publish:
.venv/bin/python -c "
from rag import generations
from rag.retriever import current_fingerprint
fp = current_fingerprint()
generations.seed_staged_from('erpnext_docs--gen-2', None)  # or drop corpora
generations.write_manifest('gen-2', parent='gen-1-m4', sources={...},
    fingerprint=fp, acl_schema_version=1,
    counts=generations.count_by_source(generations._client().get_collection('erpnext_docs--gen-2')))
generations.publish_generation('gen-2',
    lambda: generations.verify_generation('gen-2', fp))"
```

Scoped rebuilds drop corpora in `seed_staged_from`, then run the matching
pipeline with `--collection <staged>` (`ingestion/chunk_and_embed.py`,
`ingestion/ingest_project.py --site <site>`). Rollback reactivates the
parent generation (`rollback_generation()`); a generation retired by
`revoke_generation()` refuses both rollback-to and republication. The
running service picks up pointer changes on the next retrieval without a
restart; verify with per-corpus counts plus the fixture suites in
`tests/test_acl_retrieval.py`.

Egress grants default to the configured generation provider's standard
purposes plus local embeddings/eval; anything else is denied until
explicitly granted. Production cloud grants remain a `DECISIONS.md`
approval — never infer them from configuration, and never authorize a paid
call by testing (the marker harness uses mocked transports only).

For the boundary's offline verification, dotenv loading must be disabled
(`PYTHON_DOTENV_DISABLED=1`) and model/network integrations kept mocked;
these commands do not authorize live model or deployment checks. Reported
2026-09-17 results and remaining review gates are in `progress/CURRENT.md`.
The user-supplied 2026-09-17 tooling inspection covered root/nested
pyproject/package metadata, Makefiles, tasks, CI, scripts and documentation.
`frappe_app/pyproject.toml` contains packaging only; `.opencode` package
dependencies are agent tooling, not application lint/typecheck tooling.

| Application check | Configuration status |
|---|---|
| Python lint | Not configured |
| Python typecheck | Not configured |
| JavaScript lint | Not configured |
| JavaScript typecheck | Configured: `cd frappe_app && corepack yarn typecheck` (`vue-tsc`) |

## Durable tool execution and audit ledger — M5 cutover (operator runbook)

Durable execution replaces process-local RAM proposals with Frappe-owned
`NexMate Tool Proposal` records (DocTypes `NexMate Tool Proposal` and
`NexMate Audit Entry`, plus `data/durable_proposals/` and `data/audit_ledger/`
fallback for offline tests). The cutover below is an operator action from the
repo root with the project `.venv` (never from Bench containers); it does
not authorize a live Bench migration, restart, or production-write approval.

```bash
# 1. Verify the new DocTypes and fallback stores are present (no DB write yet)
ls frappe_app/erpnext_ai_copilot/erpnext_ai_copilot/doctype/nexmate_tool_proposal/
ls frappe_app/erpnext_ai_copilot/erpnext_ai_copilot/doctype/nexmate_audit_entry/
ls tools/contracts.py  # explicit tool contracts frozen

# 2. In a Bench with the app installed, migrate the DocTypes (creates tables)
bench --site <site> migrate
# or: bench --site <site> --force migrate  # only if the site is already on current

# 3. Seed the audit ledger fallback (no production grants changed)
#    No separate seed step is required: the ledger is append-only via
#    proposals/audit modules. Verify fallback is writable:
.venv/bin/python -c "from frappe_app.erpnext_ai_copilot import proposals, audit; proposals.clear_fallback(); audit.clear_fallback(); print('fallback ready')"

# 4. Verify durable lifecycle offline (dotenv disabled, mocked transports):
PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m unittest tests.test_durable tests.test_audit_ledger tests.test_debug_transparency tests.test_legacy_replacement tests.test_contracts
# Expected: 35 tests OK (1 skipped due to dirty tree when the working tree is not clean)

# 5. Legacy RAM proposals are not migrated — they become durably expired on first
#    restart after cutover. The prior JSONL `data/erpnext_writes.jsonl` remains
#    readable for history, not authoritative. No silent carryover.
```

Legacy RAM proposals are not imported; they are treated as `expired` and
re-proposed via the durable path, preserving the immutable-payload guarantee.
Retention and repair are Frappe-owned: audit entries are redacted and
retention/deletion per policy is enforced via the `NexMate Audit Entry`
DocType; a proposal that succeeds but whose audit cannot persist is marked
`audit_pending` and reconciled by a repair job before claiming a complete
transaction. The confined code/Git executor remains the only path that can
write a file and commit (root-contained, tracked-not-ignored, clean-tree,
per-edit atomic commit for exactly the approved diff); inference never
acquires ambient write authority. No production grants, MCP, Workbench, or
search-engine changes are part of this cutover.

### Uncertain create reconciliation (Phase 1A, manual)

An update reconciles automatically by read-back. A create whose result name is
unknown stays `uncertain` and its target lock is held for the bounded TTL. Do
not re-run it.

1. Fetch the owned proposal and read the exact approved fields, owner (`actor`),
   site, expiry and approval snapshot.
2. Search the target DocType for a draft matching **every** approved field
   value, the owner and the creation window. Treat zero or multiple matches as
   inconclusive.
3. Reconcile with evidence; never replay:

```python
from erpnext_ai_copilot import proposals
proposals.reconcile_proposal(
    proposal_id,
    outcome="succeeded",          # or "failed"
    details={"actor": "...", "evidence": "..."},
    read_back_fn=lambda record: (exactly_one_match, {"docname": name}),
)
```

`succeeded` is refused without read-back, and a read-back that does not confirm
leaves the proposal `uncertain` — it is never silently promoted. `failed`
records an explicit failure. Every reconciliation is audited.

Per explicit user acceptance, task 6.1 is complete with these four checks
reported as **not configured**, not passed. Do not invent/install a tooling
stack or request commands again for this acceptance. Syntax checks are not
lint/typecheck. Supplied offline evidence: 191 Python tests OK in 1.628s,
64 Node checks pass (26 preview + 38 Desk), and `node --check` passes for
both bundle and harness. Python emitted a Starlette/httpx deprecation
warning; no dependencies were changed. Exact command and evidence limitations
are recorded in `progress/CURRENT.md`; no tests were rerun by this docs pass.

### Bench verification limitation — 2026-09-17

User-supplied inspection found a Bench at
a developer Bench (for example `/path/to/frappe-bench`), with apps
`crm`, `erpnext`, `frappe`, `hrms` and `sites/development.localhost`, but no
`erpnext_ai_copilot` app directory. `bench`, `chromium` and `google-chrome`
were absent from PATH. The observed `ss` output showed only DNS listeners,
not app listeners; the bounded no-proxy curl to `http://127.0.0.1:8081`
returned exit 7, connection refused, HTTP 000. Docker ps/version/compose
could not execute `/usr/bin/docker` (Input/output error), so container
status cannot be determined from that CLI; this is not evidence of no
containers globally.

Task 6.3 remains unchecked: all real authentication/CSRF, Desk actions,
assets, preview and minimal-health integration checks remain unverified.
Synthetic tests do not substitute. No install, start, configuration change,
migration, login, browser, model or ERP data action was performed. The
user-authorized acceptance/handoff records 20/21 tasks complete, with only
6.3 open; it does not pass full G2/M2 or production readiness.
