## MODIFIED Requirements

### Requirement: Full-surface Desk chat drawer
The Desk chat surface SHALL be a full-height right-side drawer opened
through an accessible entry point in the Desk navbar/chrome — not a
floating test webpart, which SHALL NOT remain as a Desk product control —
with a compact header
providing the capability dropdown, history, expand/restore, new chat,
theme toggle and close, a
scrollable conversation area, and a floating rounded composer anchored at the
bottom. The default width SHALL be 440px constrained by the viewport with a
maximum near 80vw, resizable where the platform allows it, and narrow
viewports SHALL use a full-width layout. All NexMate styles SHALL be scoped
under the NexMate root using NexMate-owned CSS variables; NexMate SHALL NOT
redefine global `body`/`html`/`:root` selectors, Frappe component classes, or
the user's Desk theme, and Frappe dialogs and overlays SHALL remain usable
above the drawer per a documented layering scale. The theme toggle SHALL
switch only the NexMate surface between the approved light and dark token
sets, persist the user's explicit choice locally, and SHALL NOT change the
Desk theme. Reduced-motion preferences SHALL be honored, icon-only controls
SHALL have accessible names, and contrast SHALL meet WCAG AA for text and
controls in both themes.

#### Scenario: Drawer replaces the test webpart as the product surface
- **WHEN** the bundle is loaded in Desk
- **THEN** the chat opens through the Desk navbar/chrome entry point as a
  full-height right-side drawer with the header actions present and
  functional, the floating test toggle no longer exists in Desk, and the
  preview fixture retains its own toggle

#### Scenario: Theme scoping
- **WHEN** the user toggles the NexMate theme in either direction
- **THEN** only NexMate surfaces change, the Desk's own theme is untouched,
  and the choice persists across drawer reopens

#### Scenario: Desk overlays stay above the drawer
- **WHEN** a native Frappe dialog or notification opens while the drawer is open
- **THEN** it renders above the drawer and remains fully interactive

### Requirement: Capability indicator is truthful
The capability indicator SHALL live in the drawer **header** as a dropdown
control labeled with the requester's NexMate capability (developer or
employee) as derived server-side from Frappe roles. The initial Desk value
SHALL come from the authenticated user's capability carried in Desk boot
information; the boot payload SHALL carry the derived capability value and
SHALL NOT carry any metadata access policy, configured DocType list or
indication of configuration authority. Every response SHALL reconcile the
indicator from its existing `mode` field, which remains the authoritative
per-request value. Opening the dropdown SHALL reveal an explainer stating
what the current capability may do, what distinguishes the other capability
(Employee: documentation answers and authorized ERPNext record lookups;
Developer: additionally DocType schema inspection, subject to the site's
administrator-controlled metadata access policy), and how assignment works
(an administrator names real Frappe roles in the server-managed developer
role configuration; there is no implicit elevation and capability never
widens ERPNext authorization). The dropdown SHALL NOT offer client-side
capability switching in Desk: Desk sends no browser capability field, and a
browser-supplied mode or capability field remains refused by the gateway.
The standalone preview fixture MAY switch between developer and employee
inside the same dropdown for offline dual-persona testing; preview is
stateless and never gateway-attributed. The indicator SHALL NOT advertise
provider, model or speed tiers that do not exist and SHALL NOT imply that
the capability widens ERPNext authorization. The composer SHALL NOT carry
any capability element.

#### Scenario: Capability reflects server derivation
- **WHEN** a response arrives
- **THEN** the indicator shows the server-derived capability from the
  response, and it cannot be changed from the client

#### Scenario: Initial value comes from boot, not stale client state
- **WHEN** the drawer is built in Desk before any response exists
- **THEN** the indicator shows the capability derived server-side and
  delivered in Desk boot information, never a value remembered from a
  previous session

#### Scenario: Boot carries the capability but no policy configuration
- **WHEN** Desk boot information is produced
- **THEN** it contains the authenticated user's derived capability and no
  metadata access mode, no configured DocType list, and no indication of
  who may change the policy

#### Scenario: The dropdown explains without switching
- **WHEN** the user opens the capability dropdown in Desk
- **THEN** it shows the current capability, the Developer/Employee
  difference, and how assignment works, and it offers no Desk-side
  capability switch

#### Scenario: Preview may switch for offline testing
- **WHEN** the standalone preview fixture uses the same dropdown
- **THEN** it may switch developer/employee locally for dual-persona
  testing without any gateway attribution
