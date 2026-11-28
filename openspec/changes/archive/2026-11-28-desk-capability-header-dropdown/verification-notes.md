
# Verification notes — desk-capability-header-dropdown

**Status:** implemented offline + verified live on the test Bench;
uncommitted (commit handling of the shared files is decided by the owner —
the owner's in-flight BYOK work shares the bundle/harness/CSS files).

## Offline (2026-11-28)

| Check | Result |
|---|---|
| Full Python suite | **774 tests OK (1 skipped, 0 failures)** — includes the two new boot-capability tests and the BYOK work's tests already in the tree |
| Boot payload test (gateway suite) | payload exactly `{api_base, capability}`; developer on a configured role match; **the role configuration itself never enters the payload** |
| Policy-exposure source test | updated to the new contract: `capability_for_user` required; `metadata_access_mode`/`metadata_doctype_rules`/`NexMate Settings`/`doctype_meta`/`frappe.get_meta` still banned in boot.py |
| Node harness | exit 0, 114 PASS — new: header control labeled from **boot** (and NOT from the seeded stale `localStorage` mode, which the build overrides), composer free of capability elements, menu explains (DocType schema / Developer Role Rule / never widens) with **no Desk switch**, preview keeps persona switching, mode reconciliation still works |
| Validators | `openspec validate desk-capability-header-dropdown --strict` valid (INFO: archive requires `x-style-desk-chat-ui` first — recorded merge order); specs 14/14; `git diff --check` clean |

## Live (test Bench `frontend`, Frappe 16.31.0 / ERPNext 16.33.0)

1. **Setup (task 8.1):** `NexMate Developer Role Rule` (target_role =
   System Manager) saved on `NexMate Settings` (mode `all`) — via the
   server-side model layer after the Desk grid path proved unreliable for
   injected child rows; audited (doc_events + Version). Live derivation
   for Administrator: `developer` (bench execute, live API call).
2. **Header dropdown live:** boot capability `developer`; the header
   control labeled "Developer"; composer carries no capability element
   (the BYOK model selector is untouched); the menu shows the explainer
   and **no Desk switch**; screenshots captured.
3. Menu alignment fixed live (right-aligned inside the drawer) and
   redeployed.
4. Cache discipline: assets `docker cp`-deployed per the runbook and
   `fetch(url, {cache:"reload"})` + reload to defeat the browser's
   heuristic cache; `bench clear-cache` after the settings change so the
   bootinfo re-derived.

## Limitations

- Boot capability is build-time state; mid-session role changes surface on
  the next ask response (per-request derivation) and on the next page load
  for the indicator.
- The Desk grid editor path for child rows was bypassed for setup (the
  row did not persist through injected-DOM editing); the saved
  configuration is verified server-side.
- No second user/probe was created.
