# docs/OPEN_SOURCE_LAUNCH_SPEC.md — Publishing NexMate Publicly

This project was built for one person's one project. Publishing it means
other people will install it against their own ERPNext instances, with
their own secrets, on their own machines. Everything here follows from
that shift. **The security audit section requires the user's own review
of the actual diff before pushing — do not treat an agent's "looks clean"
report as sufficient on its own for this one section.**

**Status: reference launch checklist, not a production-release certificate.**
Repository cleanup and CI landed 2026-11-29; the remaining items are tracked
in the checklist below. `ARCHITECTURE.md` is the sole canonical HLD; this
document owns launch preparation only. `DEVELOPMENT.md` owns the development/release
runbook, `EVALUATION.md` the acceptance gates, and `DECISIONS.md` decision
provenance. The 2026-09-17 documentation reconciliation does not perform
the audit below, install packages, verify Bench/Docker, or authorize a
release or production writes. Existing user-review requirements remain.

## 1. Security/privacy audit (do first, before anything else)

- Search the entire repo history (not just current files — `git log -p`
  or a secrets-scanning tool) for anything that looks like an API key,
  token, password, or credential — including ones that were later removed
  from a file but still exist in earlier commits.
- Search for hardcoded personal paths (e.g. `/home/<username>`,
  `C:\Users\<name>`, any Windows machine name) in code, docs, and
  committed data files — these should come from config/env, not be
  baked in anywhere.
- Review `data/` — nothing indexed from a real, non-test ERPNext instance
  should ship. `data/erpnext_writes.jsonl` and any real (non-"Copilot Test
  Customer") records must not be present in what gets pushed.
- Confirm `.env` was never committed at any point in history — if it was
  and later removed, the secret in it is still exposed in git history and
  must be treated as compromised (rotate it, don't just delete the file).
- Report findings as a list for the user to review personally — do not
  self-certify "safe to publish".
- Known historical exposure (2026-11-29 cleanup): the current tree redacts a
  personal email address from `progress/`, but the published history still
  contains it, and two obsolete `ragas` wheel blobs remain in earlier commits
  (about 508 KB). Removing either requires a history rewrite and explicit
  owner approval; routine cleanup does not rewrite published history.

## 2. Repository structure (packaging path verified for manual Bench install)

Two source areas in one repo:
- `frappe_app/` — nested `pyproject.toml`, the `erpnext_ai_copilot/` Python
  package and `public/` assets. A root-repository `bench get-app <repo-url>`
  installation is not supported by this layout; the **verified** recipe is the
  manual Bench copy documented in the root README and `frappe_app/README.md`
  (install/migrate verified 2026-09-19 and re-verified on the disposable site
  2026-11-29). `apps.json` declares `directory: frappe_app` for the
  frappe_docker custom-image build, but that end-to-end build was not run.
- The Python backend (RAG, orchestrator, tools, service) — currently run
  separately; Docker packaging and the target control-plane split remain
  future work.

README explains both halves and that BOTH are required for the sidebar to
work. An app installation alone does not provide the inference backend. The
monorepo-to-Bench path is documented and verified; a bare root
`bench get-app` is not promised.

## 3. Docker packaging for the backend (adoption blocker if missing)

Provide a `Dockerfile` + `docker-compose.yml` for the backend service
(FastAPI + Chroma + config), so a new adopter doesn't have to manually
replicate this project's entire manual venv/Ollama/WSL-networking setup
history just to get the backend running. Document how to point it at
their own ERPNext instance and their own generation provider (per
`ARCHITECTURE.md`'s current `.env`-driven generation config). Provider
configuration alone is not portable deployment or an authorization
boundary. The approved target is one application source across ordinary
Bench and Docker, authenticated Frappe control/state ownership and separate
private inference; protocol, executor placement and isolation topology
remain unresolved. Future verification must cover installation AND updates,
assets, compatibility, patches/migrate, backup/restore and rollback in both
environments. Do not create an environment-specific application fork.

## 4. Standard OSS files

- `LICENSE` — MIT (matches Frappe app convention; `bench new-app`
  defaults to it).
- `CONTRIBUTING.md` — added 2026-11-29: local tests, change proposal, code
  style and security expectations.
- `CODE_OF_CONDUCT.md` — added 2026-11-29 (Contributor Covenant 2.1).
- `.gitignore` — audited 2026-11-29; excludes `.env`/`.env.*`, `data/`,
  `__pycache__`, virtualenvs, node modules, generated Vite output, wheels,
  local tooling and root screenshots (documentation screenshots live under
  `docs/assets/`).

## 5. README rewrite (public voice, not internal build-log voice)

The README was rewritten 2026-11-29 as a newcomer-facing homepage: value
proposition, status matrix, verified quickstart, screenshots, architecture
diagrams, configuration, testing, security/privacy, limitations, roadmap and
documentation links. `docs/`, `progress/` and `DECISIONS.md` remain the
internal engineering record and are linked. No root `bench get-app` shortcut
is published; the verified manual Bench path and the configured-but-unverified
`apps.json` image path are documented.

## 6. CI

A GitHub Actions workflow was added 2026-11-29: Python unit tests, Vitest,
Vue typecheck, production build, the legacy harness and strict OpenSpec
validation. It uses no secrets and does not deploy. Local evidence at the
cleanup gate: Python 992 OK (1 skipped), Vitest 178/178, typecheck clean,
warning-free build, harness 134/0, OpenSpec 2/0 changes + 18/0 specs. The
workflow has not yet run on GitHub until the cleanup is pushed. Python lint
and typecheck tooling remain unconfigured; syntax checks are not lint.

## 7. Versioning

The original launch goal was a `v1.0.0` tag; it is not a release decision.
Current app metadata uses dynamic versioning (`0.1.0`) and now declares
Frappe `>=16`; the product target is v16. The supported matrix, versioning
policy and ordinary patch/upgrade path remain open. Bench install/migrate and
a real Desk render are verified (2026-09-18/19 and 2026-11-29); Docker
backend packaging and Bench↔Docker parity are not. Release requires explicit
approval after these gates; production writes require their own separate
approval under `SECURITY.md`.

## Explicit ordering

Section 1 (user-reviewed security/privacy audit), real Bench/Desk
verification and the release/deployment gates above must complete before
section 7 (tagging/publishing). Sections 2–6 may be planned alongside future
Bench verification in separately approved work. This checklist records no
new audit, test, installation or production-readiness result.
