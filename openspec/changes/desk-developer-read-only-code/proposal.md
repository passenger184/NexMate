## Why

The Desk path denied the entire code route and suppressed installed-version
lookup, so the primary developer persona could not ask code-location or hook
questions and answers were not version-aware. The owner approved P1-2/P1-3:
allow read-only code search/read/explain only to role-derived developer
capability, keep employees denied and keep all edits/commits/execution off
Desk, and supply installed Frappe/ERPNext versions from the authenticated
Frappe control plane instead of an inference-side shared-credential call.

## What Changes

- The Desk `code` route is allowed only when the Frappe-derived capability is
  `developer`; `employee` remains denied before any tool.
- The route is read-only search/explain. File read, edit, Git, apply,
  approval and reset remain unavailable on the Desk path. No Desk code-write
  surface exists.
- Frappe reads installed Frappe/ERPNext versions locally and adds a bounded
  `version_info` block to the envelope for Desk turns. Inference validates the
  block and injects a version preamble only for `live` versions. The
  unavailable state carries no fabricated versions and no shared-credential
  lookup on Desk.
- Code excerpts used by explain are classified as `company_content`, so a
  cloud BYOK connection needs that class enabled.
- Legacy/direct callers retain the existing read-only shared-credential
  version lookup.

## Impact

`orchestrator.py`, `tools/explain.py`, `frappe_app/erpnext_ai_copilot/api.py`,
`service/auth.py`, `service/main.py`, `ARCHITECTURE.md`, `README.md`, tests
and OpenSpec. No code edit/commit/execution on Desk; no business-read/write
change; no production or cloud-consent grant.
