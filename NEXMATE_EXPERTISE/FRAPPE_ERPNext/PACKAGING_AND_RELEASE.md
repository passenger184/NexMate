# Packaging and Release Assessment

**Date:** 2026-12-04
**Scope:** Bench app packaging, asset build, CI, Docker, versioning and release evidence.
**Status:** V for repository facts; P for Frappe practice; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Current packaging

- The app lives in `frappe_app/`; `apps.json` declares `directory: frappe_app` for a Docker custom image (`apps.json`; V).
- `frappe_app/pyproject.toml` uses Flit with a dynamic version; `erpnext_ai_copilot/__init__.py` declares `0.1.0`; Python `>=3.10`, Frappe `>=16` (`pyproject.toml:7-16`; V). This is metadata, not a tested support matrix.
- The verified install path is a manual copy into a Bench:
  `cp -R frappe_app apps/erpnext_ai_copilot`, pip install -e, append to `apps.txt`, `bench install-app`, `bench migrate` (README; V).
- Plain `bench get-app <repo-url>` does not discover the monorepo; this is documented and was proven as a negative control (M6).
- Asset build: Vite 8.4.0 + a custom plugin writes `assets.json` and copies preview assets; `bench build --app erpnext_ai_copilot --hard-link` is the preferred in-Bench path. A remote-Bench manual copy of `public/dist` and `public/preview` plus a two-key `assets.json` merge is a documented workaround (README; V).
- Docker: no `Dockerfile` or Compose file exists in the repository. The `apps.json` custom-image path has never been built end to end (V; README says so).

## CI

`.github/workflows/ci.yml` defines three jobs:

1. **Python:** Ubuntu, Python 3.13, CPU torch 2.13.0, `pip install -r requirements.txt`, `python -m unittest discover -s tests` with offline HF/transformers flags. It does **not** discover `frappe_app/erpnext_ai_copilot/tests` and does not run the live suite.
2. **Frontend:** Node 22, Yarn 1.22.22, install/test/typecheck/build, then the legacy harness (`node --check` + execute).
3. **OpenSpec:** Node 22, `@fission-ai/openspec@1.13.0`, strict changes/specs validation.

**Observed state (2026-12-04):** the latest `main` CI run (46289164850) failed in 5 seconds; all three jobs have no steps and the recorded annotation is "The job was not started because your account is locked due to a billing issue." This is an account block, not a workflow defect (V: `gh run view`; `progress/CURRENT.md`). Nine Dependabot PRs are open and their CI runs also fail for the same reason.

CI is therefore **written but not proven**. No test result in this audit is CI evidence.

## Gaps

### PKG-01 — No lint, typecheck or coverage for Python (V, MEDIUM)

The Python job runs unit tests only. There is no `ruff`, `mypy`, `flake8` or coverage threshold (V: repository grep). Frontend has `vue-tsc`; Python does not. Add at least a linter and a coverage floor.

### PKG-02 — No Docker build (V, HIGH for release)

The repository claims a Docker packaging direction but has no Dockerfile/Compose and no build job. Bench↔Docker parity is unproven. This blocks G6.

### PKG-03 — No backup/restore/upgrade/rollback evidence (V, HIGH)

There is no migration/rollback runbook evidence for a pre-existing site, no backup/restore test and no versioned patch policy. The disposable site was fresh. U8 remains open.

### PKG-04 — Version matrix is a declaration (V, MEDIUM)

`Frappe >=16`, Python `>=3.10`, dynamic `0.1.0`; the only verified environment is Frappe 16.31.0 / ERPNext 16.33.0. There is no CI matrix, no compatibility test and no release version policy. Pin a support matrix and test it.

### PKG-05 — Live suite not in CI (V, HIGH)

`test_live_write_lifecycle.py` is skip-gated on `NEXMATE_LIVE_FRAPPE=1` + `NEXMATE_LIVE_SITE` and is never run by CI. The most valuable tests are the least automated. Add a `workflow_dispatch` or scheduled disposable-site job.

### PKG-06 — Asset build workaround can drift (V, MEDIUM)

The remote-Bench manual copy/merge is fragile and easy to get wrong. Prefer a single reproducible build artifact and a manifest merge test (the frontend already has `assets-plugin` tests; extend them to the install path).

## Recommended release gates (R)

1. CI green on a real GitHub runner (resolve the billing block).
2. Lint + typecheck + coverage floor.
3. Fresh Bench install and update from the same commit; `bench migrate` exit 0; real Desk assets/boot.
4. Docker image build from `apps.json`; same app behavior as Bench.
5. Backup/restore, upgrade from the previous version, and rollback with evidence.
6. Live write suite on a disposable site in CI.
7. Version policy and supported matrix documented in `DEVELOPMENT.md` and `DECISIONS.md` (U8).

## Evidence limits

- No Bench or Docker engine was available; no Bench install, Docker build or migration was run. The local Python/Node suites and Vite build did run.
- CI state is observed from GitHub; logs are unavailable because the jobs never started.
- The 2026-09-18/19 and 2026-11-29 install/migrate results are reported evidence, not reruns.
