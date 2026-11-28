# Tasks — desk-capability-header-dropdown

**Hard prohibitions.** The gateway continues to refuse browser-supplied
mode/capability fields: the Desk dropdown sends no capability field and
offers no Desk-side switch. Boot carries the derived capability only — no
metadata policy, no DocType list, no configuration-authority indicator.
No DocType change, no migration, no new dependency; `erpnext_read.py`,
`audit.py`, `doctype_meta.py` unmodified. `AGENTS.md`, `.agents/`,
`skills-lock.json` and the owner's `byok-model-configuration` change are
not touched. Archive order: `x-style-desk-chat-ui` MUST archive before
this change.

## 1. Boot capability

- [x] 1.1 `boot.boot_session` injects `copilot_settings.capability` via the
      single authoritative derivation (`api.capability_for_user` on the
      session user), import-local to avoid import weight at boot
- [x] 1.2 Verify with tests: a user holding a configured developer role
      boots as `developer`; an unconfigured Administrator boots as
      `employee` (no implicit elevation); the payload still contains no
      service key and no policy/mode/DocType-list fields
- [x] 1.3 Update the existing boot assertion (it currently pins the exact
      two-field payload) to the new field set without weakening the
      no-secret/no-policy guarantees

## 2. Bundle — header dropdown

- [x] 2.1 Remove the composer pill; add the header capability control
      (`#cp-cap`): labeled button (icon + capability word + chevron,
      `aria-haspopup`, `aria-expanded`) opening a `#cp-cap-menu` region
      downward, inserted after the title and before history in the header
- [x] 2.2 Desk initial value from boot: `frappe.boot.copilot_settings
      .capability` when present; localStorage mode is no longer the Desk
      initial value; responses reconcile via the existing mode sync
- [x] 2.3 Explainer menu (Desk): current capability line, the
      Employee/Developer difference (documentation + authorized ERPNext
      record lookups for both; Developer additionally DocType schema
      inspection subject to the site's metadata access policy; code/file
      tools and business writes unavailable in Desk for both), and the
      assignment note (administrator names real Frappe roles in
      `NexMate Developer Role Rule`; no implicit elevation; capability
      never widens ERPNext authorization)
- [x] 2.4 No Desk switching: the Desk menu contains no mode options and
      the bundle sends no capability field anywhere
- [x] 2.5 Preview keeps switching inside the same dropdown (developer/
      employee options updating `S.mode` locally) and keeps the composer
      free of capability elements
- [x] 2.6 Keyboard/ARIA: button toggles the menu with Enter/Space,
      `aria-expanded` tracks state, Escape closes the menu first (before
      the drawer), focus returns to the button

## 3. Styles

- [x] 3.1 Header control + menu styles on the Midnight Signal tokens,
      scoped under the NexMate root; menu above drawer content, below
      Frappe dialogs per the documented scale; reduced-motion honored

## 4. Tests — Node harness

- [x] 4.1 Desk: the header control shows the boot-derived capability
      (frappe.boot.copilot_settings.capability) and never the stale
      localStorage value; response mode still reconciles it
- [x] 4.2 Desk: the menu opens, contains the current capability, the
      Employee/Developer difference text and the assignment note, and
      contains NO switching options; no capability field is sent on chat
- [x] 4.3 The composer carries no capability element
- [x] 4.4 Preview: the same dropdown offers developer/employee switching
      and updates outgoing preview requests
- [x] 4.5 Keep every still-valid assertion; update only the ones this
      change intentionally retires (composer pill reads), listing them
      explicitly

## 5. Backend tests

- [x] 5.1 Boot tests per 1.2/1.3 (developer on configured role match;
      employee default for Administrator; payload shape)

## 6. Docs

- [x] 6.1 README + UI_SPEC: capability dropdown in the header replaces the
      composer pill; preview selector wording updated
- [x] 6.2 `DECISIONS.md` ADR: header dropdown as truthful status +
      explainer; the rejected client-side switch with the capability-model
      rationale; boot-derived initial value; archive-order note
- [x] 6.3 Update `progress/CURRENT.md` / `JOURNAL.md`

## 7. Validation

- [x] 7.1 `openspec validate desk-capability-header-dropdown --strict`,
      `--changes` (per-change: the owner's untracked `byok-*` change is
      excluded from claims), `--specs`
- [x] 7.2 Full Python suite, Node harness, `node --check`,
      `git diff --check`, secret scan

## 8. Setup and live verification on the test Bench

- [x] 8.1 Configure the test site so the logic works: add a
      `NexMate Developer Role Rule` row (target_role = System Manager) to
      `NexMate Settings` (metadata_access_mode stays `all`) — owner
      directed ("properly set it up")
- [x] 8.2 Live in the browser: boot-derived capability shown in the header
      dropdown (Administrator → Developer after 8.1); composer has no
      capability element; the explainer content matches this design; Desk
      offers no switch; screenshots captured
- [x] 8.3 Record dated evidence in this change's verification notes and
      update `progress/` files; commit (no push)
