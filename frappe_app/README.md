# NexMate Frappe application

The Frappe app half of NexMate. The Python package and Desk bundle are
`erpnext_ai_copilot`; `NexMate` is the product name and this is not a runtime
rename. The FastAPI inference service in the repository root is the other
half — the app alone does not provide answers.

## Install into a Bench

The repository root has no `setup.py`/`pyproject.toml`; plain
`bench get-app <repo-url>` against the root does not discover the app. Use
the `apps.json` `directory` method for the Docker build, or copy the app into
an existing Bench:

```bash
cp -R /path/to/NexMate/frappe_app /path/to/frappe-bench/apps/erpnext_ai_copilot
cd /path/to/frappe-bench
./env/bin/pip install -e apps/erpnext_ai_copilot
echo erpnext_ai_copilot >> sites/apps.txt
bench --site <site> install-app erpnext_ai_copilot
bench --site <site> migrate
```

Build the Vue bundle. The app root (not `frontend/`) holds
`package.json`/`yarn.lock`:

```bash
cd apps/erpnext_ai_copilot
corepack yarn install --frozen-lockfile
FRAPPE_BENCH_ROOT=/path/to/frappe-bench corepack yarn build
```

Preferred where the Bench image has Node/Yarn: `bench build --app
erpnext_ai_copilot --hard-link` (verified on the Phase 1 Bench). The Vite
command is the host-build fallback. When `FRAPPE_BENCH_ROOT` is set it writes
hashed files to `erpnext_ai_copilot/public/dist`, copies the preview copies
and merges `sites/assets/assets.json`; do not replace that manifest. A remote
Bench requires manually copying `public/dist`/`public/preview` and merging
only the two `copilot.bundle.*` keys; that is a workaround, not the
recommended installation.

## Desk behavior

- The Vue drawer calls only same-origin Frappe methods with session + CSRF.
  There is no browser-to-inference call and no service key in the browser.
- Frappe derives the authenticated user, site and persona, owns conversations
  and durable proposals, and authorizes ERPNext business reads and draft
  writes under native permissions.
- Inference receives a bounded server-authenticated envelope and returns
  answers plus an optional non-executing `write_intent`; it never executes a
  write.
- The proposal card is read-only. Decision/execution controls, a proposal
  list and `cur_frm` form proposals are deferred.

## Verified state

Bench install, packaged assets, boot injection and an authenticated `ask()`
were demonstrated on 2026-09-18; fresh-site install/migrate on 2026-09-19. A
dedicated disposable Frappe 16.31.0 / ERPNext 16.33.0 site passed the 11-test
live proposal lifecycle and rendered the read-only card in real Desk on
2026-11-29. Realtime on that site used the buffered fallback, and
multi-process concurrency, request-wrapper rollback, process-restart
retrieval and migration of an existing site remain unverified. Production
writes are denied/pending.

`pyproject.toml` declares dynamic versioning (`0.1.0` at
`erpnext_ai_copilot/__init__.py`) and Frappe `>=16`; the supported version
matrix and monorepo-to-Bench packaging policy remain open decisions.

See the repository root `README.md`, `ARCHITECTURE.md`, `SECURITY.md` and
`DEVELOPMENT.md`.
