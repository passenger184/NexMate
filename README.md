# NexMate — Your ERPNext AI Companion

NexMate is an AI assistant that lives inside the Frappe/ERPNext Desk. It
answers questions from documentation, your project's own code and company
knowledge, cites its sources, and can prepare **draft** ERPNext business
proposals for a human to review in Frappe. It is not a chatbot that happens
to know ERPNext: it is a tool-using assistant wired into one company's
ERPNext instance, with explicit authorization, audit and no browser-side
write path.

> **Status: development preview, not production-ready.** Business writes are
> draft-only and individually approved inside Frappe. Production write
> execution is not authorized. See [Project status](#project-status).

![NexMate Desk drawer with a pending business proposal](docs/assets/screenshots/desk-proposal.png)

## What it does

- **Cited answers in Desk** — hybrid BM25 + vector retrieval over public
  Frappe/ERPNext docs, this repository's code and docs, and resolved issues,
  answered only from retrieved passages with an honest low-confidence refusal.
- **Frappe-authorized ERPNext reads** — business-record reads run in the
  Frappe request process as the authenticated session user, with native
  permissions and field-level checks. The inference service cannot authorize
  a read.
- **Durable business-write proposals** — for an ask that clearly requests a
  create/update, inference returns a bounded, non-executing `write_intent`;
  Frappe validates policy, permission and schema, then persists an immutable
  proposal. The browser shows a **read-only** proposal card. Approval and
  execution happen only through the session-authenticated Frappe lifecycle,
  never from the card.
- **Frappe-owned conversations** — history, ownership and resets are
  Frappe records bound to the authenticated user and site.
- **Auditable execution** — proposals carry an expiry, idempotency key,
  target lock and correlated audit entries; failures and uncertain outcomes
  are surfaced rather than reported as success.
- **Provider choice** — local Ollama or a cloud provider through LiteLLM;
  local embeddings by default, with a deny-by-default provider-egress gate.
- **Code and retrieval tools** — direct read/search/explain and confirmed
  Git edit tools are available to the standalone service/preview. Desk chat
  offers **read-only** search/explain to role-derived developer capability;
  employees are denied, and Desk has no code edit/commit path.

## Screenshots

| Pending proposal (read-only) | Approved proposal (same proposal, replayed) |
|---|---|
| ![Pending proposal card](docs/assets/screenshots/desk-proposal.png) | ![Approved proposal card](docs/assets/screenshots/desk-approved.png) |

Captured from the disposable Desk verification on 2026-11-29. The card shows
the server projection; it has no approval, execution, edit or delete controls.
## Architecture

NexMate is two cooperating halves. **Both are required for the Desk
experience.**

```mermaid
flowchart LR
  subgraph Browser["Untrusted browser"]
    Desk["ERPNext Desk + NexMate drawer"]
    Preview["Standalone /ui preview (dev fixture)"]
  end

  subgraph Frappe["Frappe control plane (authenticated)"]
    API["NexMate Frappe API\nidentity, site, policy, proposals, audit"]
    DB[("ERPNext / MariaDB")]
  end

  subgraph Inference["Private inference service"]
    Orch["Orchestrator + NLU + retrieval"]
    Gen["LiteLLM generation"]
    Chroma[("Chroma + BM25")]
  end

  subgraph Providers["Model providers (policy-gated)"]
    Ollama["Local Ollama"]
    Cloud["Cloud LLM (explicit consent)"]
  end

  Desk -->|"same-origin Frappe methods + CSRF"| API
  Preview -->|"service credential (dev opt-in only)"| Orch
  API -->|"server-side credential, bounded envelope"| Orch
  API <--> DB
  Orch --> Gen
  Gen --> Ollama
  Gen --> Cloud
  Orch <--> Chroma
```

Detailed request, retrieval and proposal-lifecycle diagrams are in
[`docs/ARCHITECTURE_DIAGRAMS.md`](docs/ARCHITECTURE_DIAGRAMS.md). The
canonical design, trust boundaries and unresolved decisions are in
[`ARCHITECTURE.md`](ARCHITECTURE.md); policy is in [`SECURITY.md`](SECURITY.md).

## Project status

| Area | State |
|---|---|
| Cited public/company RAG | Implemented; live checks on historical benches |
| Frappe-authenticated Desk gateway, conversations | Implemented and live-verified |
| Frappe-authorized ERPNext business reads | Implemented; live two-user permission matrix verified 2026-09-27 |
| Durable draft proposals, locks, idempotency, audit | Implemented; **11/11 live lifecycle tests on Frappe 16.31.0 / ERPNext 16.33.0** (disposable site, 2026-11-29) |
| Read-only proposal card in real Desk | Implemented and live-verified (pending + approved) |
| Streaming / Frappe realtime | Implemented; realtime socket observed on an earlier Bench, streamed answer delivery not re-verified; buffered fallback when realtime is unavailable |
| Full NLU live matrix | Partial; no model is bundled and the last live run used a deterministic stub |
| Decision / execution UI, proposal list, `cur_frm` | Deferred |
| Full site isolation and ACL parity | Target direction; coarse retrieval ACL only |
| Production writes / release | **Not authorized / not ready** |

No part of this repository is a production-readiness certificate. See
[`EVALUATION.md`](EVALUATION.md) and [`progress/CURRENT.md`](progress/CURRENT.md)
for dated evidence and limitations.

## Requirements

- Linux or WSL2; Python **3.10+** (developed on 3.14)
- Node.js 22.22.2+ (or 24.15+) and Yarn 1.22 for the Vue frontend;
  verified locally with Node 24.19; CI targets Node 22 (not yet run)
- A Frappe/ERPNext v16 Bench (verified with Frappe 16.31.0 / ERPNext 16.33.0)
- A generation backend: local Ollama or a LiteLLM-supported cloud provider
- ~4 GB free disk for Python packages and the embedding model (~130 MB);
  the crawled corpus and vector store are small

## Quick start

### 1. Inference service

```bash
python3 -m venv .venv
source .venv/bin/activate

# CPU-only PyTorch avoids several GB of CUDA wheels.
pip install torch==2.13.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

cp .env.example .env
# set GENERATION_PROVIDER / GENERATION_MODEL, and either OLLAMA_BASE_URL
# or a cloud API key. Never commit .env.

# One-time documentation ingest (network + ~15 min):
python -m ingestion.scrape_or_load_docs
python -m ingestion.chunk_and_embed

# Authenticated service configuration:
# NEXMATE_SERVICE_KEY=<64 hex chars from `openssl rand -hex 32`>
# NEXMATE_FRAPPE_SITE=<exact frappe.local.site>
uvicorn service.main:app --host 127.0.0.1 --port 8000
```

`GET /health` is a public minimal liveness probe. Every other path is
authenticated. For a local-only unauthenticated preview, see
[`DEVELOPMENT.md`](DEVELOPMENT.md); never use that mode for a real site.

### 2. Frappe application and Desk UI

The app is the `frappe_app/` subdirectory. A plain `bench get-app <repo-url>`
does not discover the monorepo. The verified path is a manual copy into a
Bench (below); the repo's `apps.json` also declares `directory: frappe_app`
for the frappe_docker custom-image build, but no end-to-end custom-image build
has been run:

```bash
# From the repository root:
cp -R frappe_app /path/to/frappe-bench/apps/erpnext_ai_copilot
cd /path/to/frappe-bench
./env/bin/pip install -e apps/erpnext_ai_copilot
echo erpnext_ai_copilot >> sites/apps.txt
bench --site <site> install-app erpnext_ai_copilot
bench --site <site> migrate
```

Build the Vue bundle. The app root (not `frontend/`) holds
`package.json`/`yarn.lock`:

```bash
cd /path/to/frappe-bench/apps/erpnext_ai_copilot
corepack yarn install --frozen-lockfile
FRAPPE_BENCH_ROOT=/path/to/frappe-bench corepack yarn build
```

The preferred in-Bench build is `bench build --app erpnext_ai_copilot
--hard-link` where Node/Yarn are available in the build image; that path was
verified on the Phase 1 Bench and writes the hashed assets and manifest. The
Vite command above is the host-build fallback when the Bench image lacks
Node; with `FRAPPE_BENCH_ROOT` set it copies the preview assets and merges
`sites/assets/assets.json`. Do not replace that manifest; ERPNext's own keys
must remain. If the Bench is remote (as in the 2026-11-29 disposable run),
copy `public/dist` and `public/preview` into
`sites/assets/erpnext_ai_copilot/` and merge only the two `copilot.bundle.*`
keys; that manual transfer is a workaround, not the recommended installation.

### 3. Site configuration

```bash
bench --site <site> set-config nexmate_service_key '<same 64-hex key>'
bench --site <site> set-config copilot_api_base 'http://<inference-host>:8000'
bench --site <site> set-config nexmate_developer_roles '["System Manager"]'
```

In Desk, `NexMate Settings` is the administrator surface. Business-write
proposals stay disabled unless the site is explicitly configured for the
staging gate and an allowlist exists. Never enable writes against production.
The full configuration and staging procedure is in
[`DEVELOPMENT.md`](DEVELOPMENT.md).

## Configuration

| Where | Key | Purpose |
|---|---|---|
| inference `.env` | `GENERATION_PROVIDER`, `GENERATION_MODEL` | LiteLLM provider/model; never hardcoded |
| inference `.env` | `OLLAMA_BASE_URL` | local Ollama address (only for Ollama) |
| inference `.env` | `NEXMATE_SERVICE_KEY`, `NEXMATE_FRAPPE_SITE` | authenticated gateway boundary |
| Frappe `site_config.json` | `nexmate_service_key` | identical server-side secret; never in the browser |
| Frappe `site_config.json` | `copilot_api_base` | trusted inference base URL (server-resolved) |
| Frappe `site_config.json` | `nexmate_developer_roles` | explicit role names that select developer persona |
| Frappe `NexMate Settings` | metadata access, business-write policy, field rules | administrator-controlled policy, fail-closed |
| inference `.env` | `PROJECT_ROOT` | root for code read/search/edit tools |

Switching providers is an `.env` edit and a service restart, never a code
change. A cloud provider connection has a master consent switch and four
per-class switches — prompt text, conversation history, company
documents/code, and live ERP results. Every switch defaults off; the key is
not consent. Local providers (Ollama, LM Studio) need no cloud consent. The
drawer shows the current state as `Cloud: off`, `Local`, or the enabled
classes, and a cloud call is refused until the needed classes are enabled.

## Testing

```bash
# Python (stdlib unittest; dotenv disabled to test the real boundary)
PYTHON_DOTENV_DISABLED=1 python -m unittest discover -s tests

# Frontend (Vitest + Vue typecheck + production build)
cd frappe_app
corepack yarn install --frozen-lockfile
corepack yarn test
corepack yarn typecheck
corepack yarn build

# Retained vanilla-preview harness
node erpnext_ai_copilot/public/legacy/copilot.legacy.test.cjs

# OpenSpec
openspec validate --changes --strict
openspec validate --specs --strict
```

The live Frappe suite (`frappe_app/erpnext_ai_copilot/tests/test_live_write_lifecycle.py`)
is skipped by default and runs only on a disposable, configured Bench; see
`DEVELOPMENT.md` for the exact procedure.

## Security and privacy

- On the Desk path, browsers talk only to authenticated Frappe methods; the
  service credential never reaches the browser, and no browser→inference or
  browser→ERPNext write path exists. The standalone `/ui` preview is a
  development fixture that talks to inference directly under an explicit
  dual opt-in; it is not a production path.
- Frappe owns identity, site, policy, proposals, approvals and audit. The
  inference service has no workflow authority.
- Business writes are draft-only and human-approved. There is no automatic
  approval, no delete, and no production-write approval in this repository.
- Retrieval and provider calls are deny-by-default. Local embeddings are the
  default. A cloud connection requires the master switch plus the specific
  data-class switches; all default off, the key is not consent, and the
  selection is revocable on the next call. Secrets are excluded from prompts,
  retrieval, telemetry and Debug.
- Site-isolated private knowledge and full intra-site ACL parity are target
  requirements; the current retrieval ACL is coarse and documented as such.
- **Reporting a vulnerability:** do not open a public issue. Use GitHub's
  private security advisory for this repository. Details and current
  enforcement limits are in [`SECURITY.md`](SECURITY.md).

## Limitations

- One project/site today; no shared multi-workspace routing.
- Full per-site and per-user knowledge ACL parity is not delivered.
- Real-time delivery depends on Frappe realtime and falls back to a buffered
  answer; it was not re-verified on the last disposable site.
- The full live NLU matrix is incomplete; no model is bundled.
- Decision/execution UI, proposal list/restore and `cur_frm` form proposals
  are deferred.
- The standalone `/ui` preview is a development fixture, not a Desk
  replacement.
- A server-default cloud provider has no implicit grant; only a per-user
  connection with explicit switches can send cloud data. Local generation
  remains the default.
- Index lifecycle caveats remain: public rebuilds are destructive to the
  shared collection, the BM25 snapshot is process-scoped, and code edits do
  not refresh `our_code` chunks automatically. See `ARCHITECTURE.md`.
- Production deployment, Docker backend packaging and pre-existing-site
  migration are not yet release-gated.

## Roadmap

1. Decision/execution UI and proposal list against the existing API.
2. `cur_frm` non-persisting form proposals.
3. Real-time parity and streaming verification across deployment forms.
4. Full site-isolated knowledge, ACL parity and audited egress grants.
5. Release engineering: Bench/Docker parity, CI gates (now added), backup/
   restore, migration and rollback evidence.
6. MCP and a separate Developer Workbench remain deferred, separate
   approvals.

## Repository layout

```text
frappe_app/                  Frappe app, Vue Desk bundle, durable proposals/audit
service/                     FastAPI inference entry point and auth middleware
rag/                         retrieval, confidence, generations, egress, generation
orchestrator.py              seven-route orchestration and write intent extraction
tools/                       code read/search/edit and legacy service tools
ingestion/                   public-doc crawl, chunking, project corpus
evaluation/                  RAGAS harness and retrieval probes
tests/                       Python unittest suite
frontend/ (frappe_app)       Vue 3 Desk UI and Vitest suite
openspec/                    maintained requirements, changes and archive
docs/                        diagrams, visual reference, launch checklist
progress/                    dated evidence and blockers, not design authority
ARCHITECTURE.md              canonical high-level design
SECURITY.md                  standing policy and enforcement limits
DEVELOPMENT.md               operating, staging and live-verification runbook
EVALUATION.md                acceptance methods and evidence discipline
```

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). Security-sensitive changes and
business-write behavior need explicit review; do not weaken authorization,
audit, egress or approval controls to make a test pass.

## License

MIT. See [`LICENSE`](LICENSE).

## Documentation

- [`ARCHITECTURE.md`](ARCHITECTURE.md) — canonical HLD and unresolved decisions
- [`docs/ARCHITECTURE_DIAGRAMS.md`](docs/ARCHITECTURE_DIAGRAMS.md) — request, retrieval, proposal and trust diagrams
- [`SECURITY.md`](SECURITY.md) — standing policy and current enforcement
- [`DEVELOPMENT.md`](DEVELOPMENT.md) — setup, staging gate, live verification
- [`EVALUATION.md`](EVALUATION.md) — acceptance and evidence requirements
- [`ROADMAP.md`](ROADMAP.md) — historical acceptance and future gates
- [`CHANGELOG.md`](CHANGELOG.md) — dated changes
- [`docs/UI_SPEC.md`](docs/UI_SPEC.md) and [`docs/UI_VISUAL_SPEC_updated.md`](docs/UI_VISUAL_SPEC_updated.md) — Desk interaction and visual reference
- [`docs/OPEN_SOURCE_LAUNCH_SPEC.md`](docs/OPEN_SOURCE_LAUNCH_SPEC.md) — open-source launch checklist
