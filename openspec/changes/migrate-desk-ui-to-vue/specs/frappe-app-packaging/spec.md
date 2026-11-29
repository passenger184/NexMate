## ADDED Requirements

### Requirement: Frontend assets use the standard Frappe package layout

NexMate frontend source and generated assets SHALL live under the standard
Frappe application package directory, including
`frappe_app/erpnext_ai_copilot/public/`. `hooks.py` SHALL reference native bundle
names resolved through Frappe's asset manifest rather than hard-coded served
asset URLs.

#### Scenario: Standard public directory is used
- **WHEN** the application is installed in a Bench
- **THEN** its frontend assets are discoverable under
  `apps/erpnext_ai_copilot/erpnext_ai_copilot/public/`

#### Scenario: Hooks use manifest-resolved bundle names
- **WHEN** Desk loads the NexMate bundle
- **THEN** `app_include_js` and `app_include_css` resolve the built hashed assets
  through `assets.json`

### Requirement: Native Bench and approved Docker builds produce serveable hashed assets

On a standard Bench, running `bench build --app erpnext_ai_copilot` SHALL
compile the Vue frontend, merge the NexMate keys into `sites/assets/assets.json`
without replacing existing Frappe/ERPNext entries, and make the Desk assets
available without manual file copies or manual manifest edits.

On the approved Docker topology, the shared assets volume SHALL be initialized
from an asset tree matching the deployed Frappe and ERPNext versions before the
app build. Running `bench build --app erpnext_ai_copilot --hard-link` SHALL
place real files in the shared assets volume, preserve existing Frappe/ERPNext
asset entries, and make the same asset tree visible to backend and frontend
without a frontend app mount or per-build `docker cp`.

The standalone preview SHALL remain available from the FastAPI `/ui` mount.

#### Scenario: Clean standard Bench build
- **WHEN** an operator runs `bench build --app erpnext_ai_copilot` from a clean
  app-assets state on a standard Bench
- **THEN** hashed JS/CSS are registered in `assets.json`, existing non-NexMate
  keys are preserved, and the assets are served successfully without manual
  `assets.json` changes

#### Scenario: Approved Docker shared-volume build
- **WHEN** the shared assets volume is initialized from an asset tree matching
  the deployed Frappe and ERPNext versions and the operator runs
  `bench build --app erpnext_ai_copilot --hard-link`
- **THEN** backend and frontend resolve the same `assets.json` inode and content,
  the NexMate keys point to Vite `/dist/` hashes, and Desk serves the assets
  without a frontend app mount or per-build `docker cp`

#### Scenario: Preview remains served
- **WHEN** an operator opens `/ui/preview.html`
- **THEN** the page and its Vue assets return HTTP 200 from the FastAPI preview
  mount
