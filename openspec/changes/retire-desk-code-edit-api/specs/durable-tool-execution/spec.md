## MODIFIED Requirements

### Requirement: Separate confined code executor
Code/Git execution SHALL NOT be performed by the Desk/Frappe product surface. The retired M5 Desk executor and its create/approve/execute methods SHALL be absent. A standalone preview tool MAY perform an explicitly confirmed one-file edit/commit with project-root containment, tracked-not-ignored checks, clean-tree gating, and one atomic commit; it SHALL require the service credential and SHALL NOT be reachable from Desk chat. Inference orchestration SHALL NOT gain code-write capability; no code-edit route is part of Desk. The preview proposal SHALL be in-process, expiring, and one-shot.

#### Scenario: Executor enforces edit gates
- **WHEN** a standalone preview code-edit proposal is applied
- **THEN** it verifies project-root containment, that the target is tracked and not ignored, that the working tree is clean, and that the current content still matches the proposed original before writing and committing as one atomic commit

#### Scenario: Inference cannot bypass executor
- **WHEN** a Desk or inference request attempts a code write directly
- **THEN** it is refused; only the standalone preview's service-authenticated, explicitly confirmed `tools/edit.py` flow may write, and Desk has no code-edit method
