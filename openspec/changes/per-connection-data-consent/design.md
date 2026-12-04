# Design — per-connection-data-consent

## Baseline and authority

Baseline `19e4f01` (audit/roadmap docs) on `main`; implementation branch
`feat/per-connection-data-consent`. Owner mandate 2026-12-04 approves P0-2 and
P0-3: keep BYOK, make the connection key non-consent, default every class off,
local unaffected, one-click enable, enforce at the single egress choke point,
provider isolation, next-call revocation, secret exclusion, and update policy
documents. Production writes remain **DENIED/PENDING**; organizational cloud
consent remains **NO GRANT**.

## Locked decisions

- `cloud_consent` is the master switch; it is not implied by a saved key.
- Four class switches are independent Check fields on the connection:
  `consent_prompt`, `consent_history`, `consent_company_content`,
  `consent_live_result`. Default 0.
- Master off forces every class off. Saving a cloud key with master off is
  valid; the connection is visible and testable but not usable for chat.
- `active_payload` sends `cloud_consent` plus `data_classes`; it never sends
  more than the selected classes. Local providers send an empty class list and
  `cloud_consent=false`.
- `service/auth.py` accepts only the four known class names, no duplicates,
  empty for local, and rejects unknown keys. This is structure validation, not
  authorization.
- `rag/model_config.egress_grant` carries only the selected classes.
  `rag/egress.check` requires the master, the provider match and the exact
  class; a local grant is accepted only for a local provider. The global table
  grants local generation providers and local embeddings/eval only; no cloud
  provider is granted from configuration.
- The active BYOK key is passed into the egress secret scan, in addition to the
  environment secret names; it is never part of a prompt, log or audit body.
- Revocation is read per turn from Frappe; there is no cached cloud grant.
  An in-flight call is not retroactively blocked.
- A cloud call without the needed class returns a bounded 403
  `cloud_consent_required`/`cloud_data_class_denied`; the gateway pre-checks a
  master-off active connection and throws a clear settings message. No
  per-call approval modal is introduced.
- The server-default cloud provider has no implicit grant. Local generation
  remains the default. A future operator-level grant needs its own change.
- Provider test/model discovery sends no user content and does not require
  consent; it sends only the saved key to the provider's models endpoint.
- Existing connections keep their master value and get all classes off; this
  is the safe migration default. No automatic all-on migration.

## UI

Provider settings adds a **Cloud data consent** section for cloud presets:
master checkbox, four class checkboxes disabled until master on, a warning
naming the provider and stating that selected classes leave the machine, and
the current state. The connection card shows `Local`, `Cloud: off`, or the
selected classes; the composer shows the same compact label for the active
connection. The key remains write-only.

## Failure and rollback

- Missing master/class: no provider call; 403 safe code; UI message.
- Provider mismatch: grant rejected.
- Revocation: next turn reads the new flags; no restart.
- Rollback: disable the master for every connection; local providers continue.
- A field-level migration is additive; existing connections have all classes
  off and cannot send cloud data until re-enabled.

## Evidence plan

Unit tests for default deny, per-class allow, provider isolation, revocation,
secret exclusion, local unaffected, model-config validation and UI state;
full Python/Node suites; strict OpenSpec; independent reviewer and security
review. Live Frappe migration is a separate gated step on a disposable site.
