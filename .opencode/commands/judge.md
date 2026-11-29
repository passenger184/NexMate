---
description: Run an independent read-only judge review of a completed phase.
agent: judge
subagent: true
---

Review phase `$ARGUMENTS` (or the current completed phase when no argument is supplied). Read the active OpenSpec change, inspect the complete diff from its base, verify every acceptance criterion and test claim, and return the required `VERDICT: PASS|FAIL` report. Do not edit files or delegate.
