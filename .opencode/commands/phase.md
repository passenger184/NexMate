---
description: Execute the current approved phase and enforce the judge gate before advancing.
agent: lead
---

Read `AGENTS.md`, the active OpenSpec change, `progress/CURRENT.md`, and the phase tasks. Use `$ARGUMENTS` as the phase identifier when supplied; otherwise select the first incomplete phase whose approvals and prerequisites are satisfied.

Implement only that phase. Run its verification commands, update tasks/progress/verification notes with exact evidence, and invoke the `judge` subagent with the base ref, current diff, changed files, commands/results, and limitations.

If the judge returns `FAIL`, fix the findings and resubmit. If it returns `PASS`, record the verdict. Proceed to the next phase only if that phase is already approved and unblocked; otherwise stop and state the exact prerequisite. Never self-approve or advance without a judge PASS.
