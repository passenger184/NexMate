# Design — desk-developer-read-only-code

## Baseline

Branch `fix/active-bm25-generation`, based on `dcfb345` (P0-1 merged) plus the
P1 commits. Owner-approved P1-2/P1-3 on 2026-12-04.

## Locked decisions

- Capability is Frappe-role-derived (`developer` vs `employee`), never a
  browser mode field.
- Developer Desk chat may use the code branch for read-only search/explain.
  Employees are denied before any tool. File read, edit, Git, apply, approval,
  reset and business writes remain denied on Desk.
- `tools/explain` sends code excerpts with `data_classes=("prompt",
  "company_content")`; a cloud BYOK connection therefore needs company-content
  consent for explanations.
- Frappe's `_site_versions()` reads installed versions locally and adds
  `version_info` only when both Frappe and ERPNext versions are known. The
  service validates the exact shape and control characters; an invalid block
  is refused. Inference injects the preamble only for `live`; `unavailable`
  yields no version claim and no shared lookup.
- Direct/legacy calls keep `get_instance_versions()`/`version_preamble()`.

## Failure and rollback

- Employee code route: deterministic denial, no tool call.
- Unknown/unavailable versions: no preamble, response `unavailable`.
- Invalid version block: 422 `invalid_version_info`; no turn runs.
- Rollback: disable the code route or stop sending `version_info`; no data
  migration.
