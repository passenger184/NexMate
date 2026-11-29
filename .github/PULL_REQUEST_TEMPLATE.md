## Summary

Describe the change and the problem it solves.

## Scope

- [ ] The change is limited to the linked issue/change.
- [ ] No production write, deployment or staging activation is included.
- [ ] No credentials, `.env` contents, private data or personal paths are included.

## Verification

- [ ] `PYTHON_DOTENV_DISABLED=1 python -m unittest discover -s tests`
- [ ] `cd frappe_app && corepack yarn test`
- [ ] `cd frappe_app && corepack yarn typecheck`
- [ ] `cd frappe_app && corepack yarn build`
- [ ] `node frappe_app/erpnext_ai_copilot/public/legacy/copilot.legacy.test.cjs`
- [ ] `openspec validate --changes --strict` (if OpenSpec changed)
- [ ] `openspec validate --specs --strict` (if OpenSpec changed)
- [ ] `git diff --check`

State the exact test results, environment and any checks that could not run.

## Security

- [ ] Authorization, ownership, egress, audit, idempotency, locking and
      approval controls are not weakened.
- [ ] Untrusted content (history, streamed deltas, proposal fields) stays inert.
- [ ] No new secret consumer, direct browser write path or service-key exposure.

## Documentation

- [ ] README/docs/CHANGELOG updated where behavior or limitations changed.
- [ ] Any unverified or deferred behavior is stated explicitly.
