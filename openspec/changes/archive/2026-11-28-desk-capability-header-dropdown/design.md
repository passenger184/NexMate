# Design — desk-capability-header-dropdown

## Decision record

### D1 — The dropdown is a truthful status + explainer, not a client switch
The owner asked for the Developer/Employee option "at the top with drop
down" and working logic. The capability model (retire-chat-only delta,
`nexmate-capability-model`) already answers why the option cannot be a
client-side switch in Desk: capability derives from the session user's
**live Frappe roles** per request; a browser-supplied mode/capability field
is refused as an unsupported gateway field; there is no implicit elevation
for Administrators. Recreating a caller-side selector would reinstate the
exact vulnerability the M2 boundary removed. What was actually broken is
fixed instead:

1. **The indicator lied.** It initialized from `localStorage`
   (`copilot.mode`) and showed "Developer" on a site where the server
   derives `employee`. Boot now carries the server-derived capability, and
   Desk initializes from it — the stale client value is gone.
2. **The logic "did nothing" because nothing was configured.** The test
   site has no `NexMate Developer Role Rule` rows, so everyone — including
   Administrator — is `employee` (no implicit elevation, by design). The
   owner-facing fix is server configuration: add a role rule naming
   `System Manager` (done as part of this change's setup on the test site,
   under the owner's "properly set it up" instruction), after which
   Administrator derives `developer` and the indicator shows it.
3. **The dropdown explains.** Opening it shows what the current capability
   may do and what the other one adds, grounded in the descriptive
   registry (`capabilities.py`): both capabilities get documentation
   answers and authorized ERPNext record lookups (authorized by the user's
   own Frappe permissions, never by the capability); Developer adds
   DocType schema inspection subject to the site's metadata access policy.
   It states how assignment works (administrator names real roles in
   `NexMate Developer Role Rule`) and that capability never widens
   ERPNext authorization.

### D2 — Boot carries the derived capability, nothing else
`boot.boot_session` injects `copilot_settings.capability =
capability_for_user(frappe.session.user)` using the same single
authoritative derivation the gateway uses per request (no second role
store, no cache). The endpoint-access-control boot constraint is preserved:
no metadata access mode, no configured DocType list, no configuration
authority indicator. The per-request `mode` in every ask response remains
authoritative and reconciles the display; boot only fixes the pre-response
initial value.

### D3 — Header placement; composer loses the pill
The control joins the drawer header (after the title, before history) as
`[icon + label + chevron]` opening a small region downward. The composer
keeps input + send/stop only. Label shows the capability word
("Developer"/"Employee"); the menu shows the current value, the
difference, and the assignment note.

### D4 — Preview keeps a real selector
The standalone preview is the stateless, dual-opt-in offline fixture; its
dropdown includes developer/employee options that switch `S.mode` locally
(poster to `/orchestrate` as before, never gateway-attributed). This keeps
both personas testable offline, which the old composer select provided.

### D5 — Archive order
This change MODIFIES two requirements that the unarchived
`x-style-desk-chat-ui` change ADDED; `x-style-desk-chat-ui` MUST archive
before this change, and this change's deltas are written against exactly
those ADDED requirement texts. No requirement owned by the other pending
change (retire-chat-only, fix-metadata) is touched.

## Alternatives rejected

- **Client-side capability switch in Desk.** Forbidden by the capability
  model; would put authority selection in the browser and force relaxing
  the gateway's browser-field refusal.
- **Separate "role request" UI.** Capability is not a requestable flag; it
  is an administrator's role assignment. A request UI would imply
  self-service elevation.
- **Hiding the indicator for employees.** Both capabilities benefit from
  seeing what they have and what the other adds; hiding would recreate the
  "what can this do?" ambiguity the registry solves.

## Risks

- **Boot-order staleness:** roles changed mid-session are picked up on the
  next request (per-request derivation); boot reflects build-time state —
  the response reconciliation covers drift within a session.
- The explainer text must stay in sync with the registry; it is static
  prose mirroring `capabilities.py`'s facts, and the harness pins its key
  claims.
