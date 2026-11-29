# Contributing to NexMate

Thanks for taking the time to improve NexMate. This project is a working
development preview with a security-sensitive boundary; a change that makes a
test pass by weakening authorization, audit or egress is not a valid change.

## Before you open a PR

- For a bug, include the exact command, the output and the versions of
  NexMate, Frappe, ERPNext and Python.
- For a behavior change or a new capability, open an issue or an OpenSpec
  change first. Post-roadmap work needs an approved, bounded scope.
- Do not include `.env` files, API keys, service keys, tokens, database dumps,
  real company data, or machine-specific paths.

## Development setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install torch==2.13.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

cp .env.example .env   # local only; never commit it
```

Frontend (Vue 3 + Vitest + Vite) and the Frappe app:

```bash
cd frappe_app
corepack yarn install --frozen-lockfile
corepack yarn test
corepack yarn typecheck
corepack yarn build
```

A Frappe Bench and a migrated site are required only for the Frappe app and
the live suite. The Python and frontend suites run without a Bench.

## Tests

Run the smallest relevant suite first, then the full checks:

```bash
PYTHON_DOTENV_DISABLED=1 python -m unittest discover -s tests
cd frappe_app && corepack yarn test && corepack yarn typecheck
node frappe_app/erpnext_ai_copilot/public/legacy/copilot.legacy.test.cjs

# OpenSpec CLI (Node):
npm install --global @fission-ai/openspec@1.13.0
openspec validate --changes --strict && openspec validate --specs --strict
```

The live Frappe lifecycle suite is skipped by default. It requires a
disposable, pre-configured site; the procedure is in `DEVELOPMENT.md`. Never
run it against a shared staging or production site.

## Code conventions

- Python: type hints on public functions, module/class docstrings, no bare
  `except`, config in `config.py` or `.env` — not scattered constants.
- Keep provider/model selection configurable; never hardcode credentials or
  providers.
- Frontend: match the existing Vue/TypeScript and Midnight Signal token
  patterns; keep styles scoped under `#cp-root`; no unrelated Desk overrides.
- Security-sensitive behavior (auth, egress, ACLs, proposal execution, audit)
  needs a regression test and an explicit note in the PR.

## OpenSpec and documentation

Behavioral changes use `openspec/changes/<change>/` with proposal, design,
tasks and spec deltas. Update `ARCHITECTURE.md` only for the canonical HLD;
keep `progress/` dated and factual. Mark a task complete only with evidence.

## Commit and PR checklist

- [ ] Tests and typecheck pass; the build is warning-free.
- [ ] No secrets, private paths or generated assets are staged.
- [ ] New behavior has a test or a documented reason it cannot be tested.
- [ ] Documentation is updated, including limitations.
- [ ] The diff is limited to the issue/change scope.
- [ ] Security controls are not weakened.

Security reports do not belong in a public issue; use GitHub's private
security advisory. See `SECURITY.md`.

By contributing, you agree that your contribution is licensed under the
repository's MIT license.
