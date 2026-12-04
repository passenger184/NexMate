## Why

The legacy M5 code-edit API let any authenticated session create, self-approve
and attempt to execute a file write/commit through the Frappe app. A malformed
permission check made execution Administrator-only and owner-bound, so no
normal-user RCE was demonstrated, but the methods were state-changing GETs,
had no developer-role gate, and defaulted to the NexMate app repository. Two
write-authority models must not coexist. The standalone preview already has a
root-scoped, clean-tree, confirmed one-file `tools/edit.py` flow.

## What Changes

- Remove the Frappe `create_tool_proposal`, `approve_tool_proposal`,
  `reject_tool_proposal`, `get_tool_proposal` and `execute_tool_proposal`
  methods and their code-root/executor helpers.
- Remove the `force_uncertain` production-reachable test hook with that path.
- Keep `tools/edit.py` as the standalone preview flow: root-scoped,
  clean-tree, tracked-not-ignored, `confirmed=true`, one atomic commit.
- Route `/tools/propose_edit` and `/tools/apply_edit` back to `tools/edit.py`;
  they no longer import the Frappe proposal module.
- Add negative tests for absent Desk methods, GET rejection on the preview
  endpoints, path escape, employee/non-developer access (no method exists),
  and no `force_uncertain` branch.
- Record the retirement in `DECISIONS.md` and update `SECURITY.md`/
  `ARCHITECTURE.md`.

## Impact

`frappe_app/erpnext_ai_copilot/api.py`, `service/main.py`, legacy proposal
tests, `SECURITY.md`, `ARCHITECTURE.md`, `DECISIONS.md`. The normalized
business-write lifecycle and the standalone preview tool are unchanged. No
production write, migration or deployment is authorized.
