# Tasks — per-connection-data-consent

## 1. Contracts and policy

- [x] 1.1 Add the master/per-class consent fields and DocType migration shape.
- [x] 1.2 Update the provider connection save/list/active payload contracts.
- [x] 1.3 Validate the closed `data_classes` set in the service envelope.
- [x] 1.4 Enforce the grant at the single egress boundary; provider isolation,
      local exception, next-call revocation and secret exclusion.
- [x] 1.5 Record the owner decision and policy in `SECURITY.md`,
      `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `DEVELOPMENT.md`.

## 2. UI

- [x] 2.1 Add the Cloud data consent master and four class switches, default
      off, with the provider-naming warning.
- [x] 2.2 Show the current state on the connection card and composer.
- [x] 2.3 Keep the key write-only; no key in a summary, label, log or chat.
- [x] 2.4 Preserve existing connections with every class off after migration.

## 3. Tests

- [x] 3.1 Python: default deny, per-class allow, provider isolation, revocation,
      secret exclusion, local unaffected.
- [x] 3.2 Python: model-config validation (closed set, duplicates, local empty).
- [x] 3.3 Python: API save path accepts per-class flags and returns no key.
- [x] 3.4 Frontend: default-off controls, per-class save payload, connection
      badge and chat label.
- [x] 3.5 Run the full Python and Node suites, strict OpenSpec, and record
      limitations.

## 4. Review and integration

- [ ] 4.1 Independent reviewer PASS.
- [ ] 4.2 Independent security review PASS.
- [ ] 4.3 Commit, push, open and verify the pull request; merge only after
      checks and review.
- [ ] 4.4 Live migration on a disposable Frappe site (separate gated step).
