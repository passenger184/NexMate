# Engineering Standards

**Date:** 2026-12-04
**Scope:** How NexMate engineering work is selected, implemented, reviewed and evidenced.
**Status:** V for repository rules; R for additions this audit recommends.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Authority and scope

- `AGENTS.md` and the operating manual define the read order and scope rule: build only the user-approved OpenSpec change or explicitly assigned scope. Historical phases do not authorize new work.
- `ARCHITECTURE.md` is the sole HLD; `SECURITY.md` is standing policy; `EVALUATION.md` owns acceptance methods; `DECISIONS.md` is the ADR ledger. `progress/` is dated evidence, not design authority.
- Routine engineering (investigation, design, implementation, tests, review, docs, branches, commits, PRs, verified merges, private Docker) does not need approval. Architecture, cost, security, scope, production-write, cloud-consent and external-account decisions do.

## Evidence discipline

Every claim must be one of:

- **Verified fact** — observed in source or a live test, with an anchor.
- **Established practice** — supported by an authoritative source, cited.
- **Research finding** — sourced but not validated here.
- **Proposal** — recommended, not implemented.
- **Hypothesis** — explicitly unverified.

Do not present a proposal as a fact. Do not claim a test, migration, deployment, push or merge succeeded without checking the actual result. Record the environment, artifact, date and limitation.

## Work lifecycle

1. Inspect status: `git status`, branch, `progress/CURRENT.md`, open OpenSpec changes.
2. Select the highest-priority approved task; do not invent scope.
3. State the requirement and measurable acceptance criteria.
4. Research from authoritative sources and the actual code.
5. Update OpenSpec when behavior changes.
6. Work on an isolated branch/worktree.
7. Implement the smallest complete change; reuse existing code.
8. Add tests that fail without the change.
9. Run the full affected suite; reproduce failures.
10. Independent review by a different agent (and the other allowed model where possible). Never self-approve.
11. Fix blocking findings; rerun.
12. Update docs, `progress/CURRENT.md`, `progress/JOURNAL.md`, `DECISIONS.md` for consequential decisions.
13. Commit one logical change; push; verify the remote result; open a PR; merge only after checks and review pass.

## Review separation

- The implementer must not approve its own work. Use `nexmate-reviewer` and, for security-sensitive changes, `nexmate-security`.
- Review must state the reviewer agent and model, the diff scope, the tests inspected (not just "tests pass"), and a PASS/FAIL with file:line findings.
- For security changes, require a threat-model note and an exploit-path analysis, not only a style review.

## Definition of done

A change is done when:

- the approved requirements and scenarios are met;
- tests exist for the new behavior and the failure paths;
- the affected suites pass in a named environment;
- independent review passes;
- documentation and progress evidence are updated;
- no security invariant is weakened to make a test pass;
- the PR is merged with verified checks.

A docs-only change passes consistency, provenance, scope and OpenSpec validity; it does not run or pass runtime gates.

## Model policy

Only `opencode-go/deepseek-v4.1-flash` (max) and `opencode-go/glm-5.3-flash` (high) may be used. If a model is unavailable, stop and report; do not substitute. The launch guard is authoritative.

## Dependency and data policy

- Pin versions in `requirements.txt`; do not add a package without justification and review.
- Do not download a generation model without explicit confirmation of name and size. The embedding model exemption is narrow.
- No secrets, `.env`, auth stores or private company data in prompts, logs, docs, tests or commits.
- Local-default data; cloud transmission needs an explicit grant, not a configuration change.

## Additions recommended by this audit (R)

1. **Security review trigger list:** authorization, egress, tool execution, proposal lifecycle, audit, frontend HTML sink changes.
2. **Evidence template:** a short block in every completion report: requirement, files, tests (name + result + environment), review (agent/model), limitations, next gate.
3. **No "test suite passed" without a count and environment.** The 883 static vs 992 runtime counts show why: 992 is the dynamic total; the static regex counts definitions, not per-class/inherited cases.
4. **One source of truth for test counts.** Print the count in CI and quote that number.
5. **Lint/typecheck gate for Python**, matching the frontend's `vue-tsc`.
6. **A held-out evaluation gate** before any quality claim (see roadmap).
7. **A "policy vs enforcement" check** in security-sensitive reviews: if a document says deny-by-default, prove the code denies.

## Anti-patterns to avoid

- Adding an agent loop or MCP because it is fashionable; NexMate's fixed router is a feature.
- Widening an allowlist or bypassing a permission to make a demo work.
- Treating a prompt instruction as a security control.
- Treating citation presence as proof of grounding.
- Treating a self-judged RAGAS mean as acceptance evidence.
- Claiming production readiness from phase completion or a disposable-site run.
- Leaving a legacy privileged path alive beside a hardened new one.
