# Design — retire-desk-code-edit-api

## Baseline

Branch `feat/retire-legacy-code-edit-api`, parent `d463de1` (per-class consent follow-up).
Owner-approved roadmap P0-1, 2026-12-04.

## Locked decisions

- The Frappe app has no code-edit HTTP method. There is no role-gated Desk
  variant in this change; a future Workbench needs its own approved scope.
- The standalone preview uses `tools/edit.py` in-process proposals with TTL,
  root scoping, clean-tree, tracked-not-ignored, unique match, explicit
  `confirmed=true`, one-file commit. A service restart discards proposals.
- The preview endpoints are service-authenticated by the existing middleware
  and POST-only by FastAPI route declaration; GET returns 405.
- No `force_uncertain` branch remains in the Frappe API.
- Legacy `proposals.py` internal functions are retained for offline tests only
  and are documented as non-surface; they are not imported by inference.
- No change to the normalized business-write proposal path, audit ledger,
  conversations or Desk read-only proposal card.

## Failure and rollback

- A request to a removed method is unknown/404 at Frappe.
- Preview path escape or dirty tree is refused before any write.
- Rollback is a code revert; no data migration is required. Historical M5
  rows are not executable through the removed API.

## Evidence plan

- Python tests for absent methods, GET rejection, path escape, no
  `force_uncertain`, and preview confirmation.
- Full Python/Node suites and strict OpenSpec; independent review/security.
- No live Frappe migration is needed for this removal.
