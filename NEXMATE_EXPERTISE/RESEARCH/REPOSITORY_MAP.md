# Repository Map

**Date:** 2026-12-04
**Scope:** `/home/nexmate/NexMate` at baseline `a2c7a0e`.
**Status:** V (source inspection plus local Python/frontend/OpenSpec runs on 2026-12-04). No live Frappe, model, Chroma or Docker run.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Shape

NexMate is two cooperating halves plus a shared browser client.

| Layer | Location | Responsibility |
|---|---|---|
| Frappe control plane | `frappe_app/erpnext_ai_copilot/` | Authenticated entry, identity/site, policy, conversations, proposals, execution, audit, metadata |
| Desk UI | `frappe_app/frontend/` | Vue 3.5 drawer, streaming display, history, provider settings, read-only proposal card |
| Inference service | `service/`, `orchestrator.py`, `rag/`, `tools/`, `ingestion/`, `config.py` | NLU/routing, retrieval, generation, code tools, preview |
| Requirements/specs | `openspec/` | Maintained capabilities, active changes, archive |
| Evidence | `progress/`, `evaluation/`, `tests/` | Dated results, harnesses, offline suites |
| Packaging | `frappe_app/pyproject.toml`, `apps.json`, `frappe_app/vite.config.ts`, `.github/workflows/ci.yml` | App metadata, asset build, CI |

Line-count anchors (V, `wc -l` on 2026-12-02): `frappe_app/erpnext_ai_copilot/proposals.py` 2,436; `frappe_app/frontend/src/services/chatStore.ts` 1,389; `frappe_app/erpnext_ai_copilot/api.py` 1,643; `orchestrator.py` 1,558; `tests` + `frappe_app` tests approximately 40k lines; total repository approximately 82k lines excluding `.git`.

## Supported Desk path (A)

1. `hooks.py` injects the built bundle and `extend_bootinfo` supplies capability/configuration (`frappe_app/erpnext_ai_copilot/hooks.py:6`, `boot.py:10`).
2. The Vue client calls only same-origin `/api/method/erpnext_ai_copilot.api.ask` with Frappe session + CSRF (`frappe_app/frontend/src/services/gateway.ts:115-176`).
3. `api.ask()` derives user, site, capability and retrieval scope from the live session, appends the user turn to an owned conversation, and forwards a server-signed envelope to inference (`api.py:865-992`).
4. `service/auth.py` requires the `X-NexMate-Key` service credential, validates the envelope, site binding and every server-derived block before routing (`service/auth.py:360-480`).
5. `orchestrator.handle_question()` classifies, routes and answers; it persists nothing (`orchestrator.py:1529-1558`).
6. A read request returns `{read_request: ...}`; Frappe authorizes and executes it, then sends `authorized_context` back for the answer leg (`api.py:956-978`, `frappe_app/erpnext_ai_copilot/erpnext_read.py:489-550`).
7. The final payload is validated against a closed response contract and the assistant turn is persisted (`api.py:213-240`, `api.py:983-992`).
8. Streaming uses NDJSON upstream and Frappe realtime events downstream; the buffered final remains authoritative (`service/main.py:653-791`, `api.py:367-553`).

## Preview/legacy path (B)

- `/ui` serves the built bundle from the filesystem (`service/main.py:286-292`). It still requires the service credential unless `NEXMATE_ENV=development` and `NEXMATE_DEV_UNAUTHENTICATED=1` (`service/auth.py:382-396`).
- Direct inference endpoints `/ask`, `/tools/read_file`, `/tools/search`, `/tools/explain`, `/tools/propose_edit`, `/tools/apply_edit` remain reachable to a service-key holder (`service/main.py:333-571`).
- The legacy inference ERPNext read and write routes are retired by name; requests are refused (`service/main.py:574-593`).
- The vanilla IIFE remains only at `public/legacy/` and is reachable from `preview.html?legacy=1`; it is not in the assets manifest (`frappe_app/frontend/tests/assets-plugin.spec.ts:73-77`).

## Inference internals

| Concern | Source | Notes |
|---|---|---|
| Configuration | `config.py` | Single project root, one Chroma path, provider/model from env |
| Auth/envelope | `service/auth.py` | HMAC-like exact key compare, frozen envelope shapes, site binding, authorized-context bounds |
| Routing | `orchestrator.py:1063-1301` | Seven response routes; NLU layer; degraded path |
| Write intent | `orchestrator.py:1303-1558` | Bounded non-executing intent, structural validation |
| Retrieval | `rag/retriever.py:192-393` | Two vector pools + global BM25, weighted RRF, document dedupe, confidence |
| Lexical index | `rag/keyword_index.py` | In-process Okapi BM25 snapshot per generation |
| Generation | `rag/generator.py` | LiteLLM single call site through `rag/providers.py`; citation and identifier retries |
| ACL | `rag/acl.py` | Coarse public/site/restricted tiers; pre-retrieval scoping |
| Egress | `rag/egress.py` | Deny-by-default table; request-scoped BYOK grants |
| Index generations | `rag/generations.py` | Manifest, staged publication, rollback, revocation |
| Ingestion | `ingestion/` | Public crawl, project AST/markdown, staged collection option |
| Code tools | `tools/` | Root-scoped read/search/explain; confirmed one-file Git edit |

## Frappe internals

| Concern | Source | Notes |
|---|---|---|
| Entry/API | `api.py` | Whitelisted methods, envelope construction, streaming relay, proposal bridge |
| Conversations | `conversations.py` | Owned `NexMate Conversation` records, bounded turns, locking |
| Normalized writes | `write_policy.py`, `erpnext_write.py`, `proposals.py` | Staging gate, allowlists, precheck, proposal, decision, execution |
| Reads | `erpnext_read.py` | Session-user authorization, field projection, anti-oracle denial, audit |
| Metadata | `doctype_meta.py`, `policy_limits.py` | Capability first, administrator policy, bounded five-field projection |
| Audit | `audit.py` | Append-only ledger, redaction, fail-closed on normalized path |
| Provider config | `provider_config.py` | BYOK connections, Password fields, owner/site checks |
| DocTypes | `erpnext_ai_copilot/doctype/` | Settings, Conversation, Tool Proposal, Audit Entry, Provider Connection, Write Target Lock, child rules |

## Frontend

- Entry: `src/main.ts` single mount; `App.vue` shell; `services/chatStore.ts` reactive store and all request orchestration; `services/gateway.ts` same-origin Desk calls and preview calls; `services/realtime.ts` delta subscription.
- Rendering: `components/MarkdownBody.vue` is the only `v-html` sink; `lib/markdown.ts` is an escape-first renderer; citations are structured pills.
- Proposal card: `components/WriteProposalCard.vue` is display-only; `lib/writeProposal.ts` is a fail-closed validator.
- Tests: 16 Vitest specs, jsdom harness.

## Packaging, build and CI

- App metadata: `frappe_app/pyproject.toml` (Flit, dynamic `0.1.0`), `frappe_app/erpnext_ai_copilot/__init__.py`.
- Asset build: Vite 8.4.0, a custom plugin writes `assets.json` and copies preview assets; `bench build --app erpnext_ai_copilot --hard-link` is the preferred in-Bench path.
- Monorepo install: `apps.json` declares `directory: frappe_app`; the verified path is a manual copy into a Bench (README).
- CI: three jobs — Python 3.13 unit tests, Node 22 frontend test/typecheck/build/legacy harness, OpenSpec 1.13.0 strict validation (`.github/workflows/ci.yml`).
- Docker: no Compose or Dockerfile is present in the repository; the Docker custom-image path is declared but never built.

## Active OpenSpec state

- `desk-business-write-proposals` — Phase 1B implemented; tasks 9.4 (live migrate) and 10.4–10.5 (future `cur_frm` and decision UI) remain open. The live 2026-11-29 run claims migration and lifecycle evidence while task 9.4 remains unchecked; this inconsistency should be reconciled.
- `migrate-desk-ui-to-vue` — Vue migration delivered; legacy-IIFE removal intentionally deferred (task 0.13 annotated superseded).
- Everything else is archived. No implementation milestone is active; M7 remains closed with release NOT READY, production writes DENIED/PENDING, cloud consent NO GRANT.
