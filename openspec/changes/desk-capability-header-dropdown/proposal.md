## Why

The live Desk verification showed two problems with the capability
indicator. First, it sits in the composer where the user types and reads
as a passive label; the project owner wants the capability surface at the
top of the drawer as a dropdown, with the logic explained. Second — the
real defect — the indicator rendered a **stale client-stored value**
("Developer" from a previous session's `localStorage`) while the server
derived `employee` for the same user: on the test site `NexMate Settings`
has no `NexMate Developer Role Rule` rows, and the capability model grants
no implicit elevation to Administrators, so every user including
Administrator derives `employee`. The indicator lied until the first
response reconciled it.

The capability itself remains exactly what the spec already mandates:
derived server-side per request from real Frappe roles, never
client-selected. The gateway refuses browser-supplied mode/capability
fields, and this change does not touch that boundary — the owner asked for
the logic to "work", and it works by configuring the server-side role
mapping (the owner-facing `NexMate Developer Role Rule`), not by a client
toggle that would recreate the caller-selected-mode vulnerability the
M2 boundary removed.

## What Changes

- **NEW** the capability indicator moves from the composer to the drawer
  **header** as a dropdown control labeled with the current
  server-derived capability.
- **NEW** the initial display value comes from **Desk boot information**:
  `erpnext_ai_copilot.boot` injects the capability derived from the live
  session user's roles into `copilot_settings`. Boot carries the derived
  value only — no policy mode, no configured DocType list, no indication
  of configuration authority (the endpoint-access-control boot constraint
  is preserved). The stale `localStorage` mode is no longer the Desk
  initial value; each response still reconciles from its `mode` field.
- **NEW** opening the dropdown reveals an **explainer**: what the current
  capability may do, what the other capability adds or lacks (built from
  the same facts as the descriptive registry: Employee — documentation
  answers and authorized ERPNext record lookups; Developer — additionally
  DocType schema inspection subject to the site's metadata access policy),
  and how assignment works (an administrator names real Frappe roles in
  `NexMate Developer Role Rule`; there is no implicit elevation, and
  capability never widens ERPNext authorization).
- **UNCHANGED** the control offers **no client-side capability switching
  in Desk**. A browser-selected mode never reaches the gateway; the
  gateway's refusal of browser mode/capability fields is untouched. The
  standalone preview fixture keeps its developer/employee selector so the
  dual-persona behavior stays testable offline (preview is stateless and
  never gateway-attributed).
- **OPS** the composer no longer carries any capability element; the
  composer keeps attachment-free input, send/stop only.

### Rejected direction

A client-side Developer/Employee switch in Desk. It would put capability
selection in the browser, which the capability model forbids
("Browser mode or capability SHALL be refused"; capability derives from
live Frappe roles per request). Capability changes legitimately happen by
server configuration: an administrator names real Frappe roles in
`NexMate Developer Role Rule`; grants, revocations and deletions take
effect on the next request.

## Capabilities

### Modified Capabilities

- `nexmate-chat-ui`: "Full-surface Desk chat drawer" gains the capability
  dropdown in its header actions; "Capability indicator is truthful" is
  rewritten for the header dropdown with boot-derived initial value, the
  explainer panel, and the no-Desk-switching rule.

## Impact

- `frappe_app/erpnext_ai_copilot/boot.py` — inject the derived capability
  into `copilot_settings` (derived value only; policy configuration is
  still never exposed).
- `frappe_app/public/js/copilot.bundle.js` — header dropdown + explainer;
  composer pill removed; Desk initial mode from boot; preview keeps its
  in-dropdown selector.
- `frappe_app/public/css/copilot.css` — header dropdown styles.
- `frappe_app/public/js/copilot.bundle.test.js` — harness cases for the
  header control, boot-derived initial value, explainer content,
  Desk non-switching, preview switching.
- `tests/test_frappe_gateway.py` — boot test updated (capability present,
  still no secret, no policy fields).
- **Archive order:** this change MODIFIES requirements that the unarchived
  `x-style-desk-chat-ui` change ADDED — `x-style-desk-chat-ui` MUST be
  archived before this change, mirroring the merge-order discipline
  already recorded between the pending gateway changes.
- Docs: README/UI_SPEC capability wording; `DECISIONS.md` ADR.
- No DocType change, no migration, no new dependency; `erpnext_read.py`,
  `audit.py`, `doctype_meta.py` untouched.
