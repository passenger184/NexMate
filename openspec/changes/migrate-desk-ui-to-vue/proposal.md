## Why

NexMate's Desk UI is a single 2,226-line Vanilla JS IIFE with one mutable state object, manual DOM/event coordination, and a custom VM/DOM-stub harness. Change A behavior is stable at 138 checks, but Change B and later tool/result surfaces will add route/form/list context, mentions, commands, approval cards, charts, and debugger panels. Continuing to grow the IIFE increases regression, security, performance, and maintenance risk.

The current asset layout also bypasses Frappe's normal packaging path: `frappe_app/public/` sits one level above the package directory, so `bench build --app erpnext_ai_copilot` skips the app and requires manual asset copies.

## What Changes

- Replace the Vanilla IIFE with a Vue 3.5 + TypeScript component application while preserving every Change A and BYOK behavior.
- Move frontend assets to the standard `frappe_app/erpnext_ai_copilot/public/` location and register a single hashed IIFE/CSS pair through Frappe's `assets.json`.
- Use Vite for production compilation and Vitest + Vue Test Utils for behavioral tests; retain a complete 138-check parity map.
- Port the escape-first Markdown renderer without behavioral change and confine HTML insertion to one audited `MarkdownBody.vue` boundary.
- Eliminate the `renderWriteCard()` raw `innerHTML` sink and add a hostile write-preview regression test.
- Introduce typed chat/message state, batched streaming, scoped subscriptions, and clean seams for future Desk context without implementing Change B.
- Keep the existing Midnight Signal visual behavior; defer all visual polish and icon dependencies to a separate change.

## Impact

- Frontend source, styles, tests, package manifests, Vite/Vitest configuration, and preview fixture.
- `hooks.py`, the one-line FastAPI preview mount, packaging assertions, development runbooks, and an owner-approved shared Docker assets volume for backend/frontend/builder.
- No Python service/rag/tools/orchestrator logic, API envelope, DocType, migration, audit, or provider behavior changes.
- No new backend authority, no Change B context fields, no Phase 1B write-approval runtime, no production deployment or release claim.
- The project-local `.opencode` lead/judge/phase workflow, `opencode.json`, `.gitignore`, and the workflow entries in `progress/CURRENT.md`/`progress/JOURNAL.md` are a separate, intentional agent-gate setup; they are declared in `verification-notes.md` and must be committed separately before Phase 1.

## Non-goals

- Desk page context, context pills, route/form/list subscriptions, or envelope changes.
- ERPNext write-approval runtime or backend write-capability work.
- Pinia, Vue Router, Tailwind/preflight, i18n, a replacement Markdown library, or wholesale `frappe-ui`.
- Vue 3.6 RC/Vapor features, visual polish, new icon dependencies, new providers, model calls, Docker image pulls, or container/service changes during Phase 0.
- Commits, pushes, archives, PRs, migrations, or production writes without separate owner instruction.
