# NexMate Engineering Knowledge Base — Index

**Date:** 2026-12-04
**Scope:** NexMate repository at `/home/nexmate/NexMate`, baseline `a2c7a0e`.
**Status:** Read-only takeover audit. No product code, runtime configuration, dependency or data was changed.

This knowledge base is the durable engineering record for NexMate. Every note states its sources, date and evidence status. The operating manual is `AGENT_OPERATING_MANUAL.md`; the repository documents (`AGENTS.md`, `ARCHITECTURE.md`, `SECURITY.md`, `EVALUATION.md`, `DECISIONS.md`) remain binding.

## Evidence vocabulary

| Label | Meaning |
|---|---|
| **V — Verified** | Observed in repository source or a command run for this audit, with a file:line or command reference. |
| **P — Established practice** | Supported by an authoritative external source (official documentation, standard, peer-reviewed paper), cited with URL and year. |
| **F — Research finding** | Sourced but not validated in NexMate; a candidate direction. |
| **R — Proposal** | A recommended change. Not implemented and not authorized. |
| **H — Hypothesis** | Explicitly unverified; must not be treated as fact. |

## Required deliverables

- `RESEARCH/TAKEOVER_AUDIT.md` — what was verified, what could not be verified, and the evidence.
- `ARCHITECTURE/ENGINEERING_ROADMAP.md` — prioritized, measurable roadmap with dependencies, risks and non-goals.

## Notes

| Path | Contents |
|---|---|
| `RESEARCH/REPOSITORY_MAP.md` | Components, entry points, request paths, build and CI |
| `RESEARCH/SOURCE_REGISTER.md` | Every external source used, with URL, year and status |
| `ARCHITECTURE/CURRENT_STATE_ASSESSMENT.md` | Strengths, technical debt and architectural weaknesses |
| `ARCHITECTURE/ENGINEERING_ROADMAP.md` | Prioritized engineering roadmap and acceptance criteria |
| `CHATBOT_ENGINEERING/CONVERSATIONAL_ROUTING.md` | Seven routes, NLU, write intent, version behavior |
| `CHATBOT_ENGINEERING/GROUNDING_AND_ABSTENTION.md` | Citation enforcement, confidence, refusal |
| `CHATBOT_ENGINEERING/AGENT_TOOLING_STANDARDS.md` | Tool contracts, structured outputs, human-in-the-loop |
| `RAG_ENGINEERING/RETRIEVAL_ASSESSMENT.md` | Hybrid retrieval, ranking, confidence, ACL |
| `RAG_ENGINEERING/INDEX_LIFECYCLE.md` | Ingestion, generations, rebuild, freshness |
| `FRAPPE_ERPNext/CONTROL_PLANE_AND_PERMISSIONS.md` | Gateway, envelope, reads, metadata, conversations |
| `FRAPPE_ERPNext/WRITE_LIFECYCLE_ASSESSMENT.md` | Proposal policy, executor, idempotency, audit |
| `FRAPPE_ERPNext/PACKAGING_AND_RELEASE.md` | Bench/Docker packaging, CI, versioning |
| `AI_SECURITY/SECURITY_ASSESSMENT.md` | Authorization, tool execution, injection, audit |
| `AI_SECURITY/EGRESS_AND_PRIVACY.md` | Data classes, provider grants, BYOK, telemetry |
| `FRONTEND_UX/FRONTEND_ASSESSMENT.md` | Vue architecture, streaming, security, bugs |
| `FRONTEND_UX/ACCESSIBILITY_AND_SECURITY.md` | WCAG 2.2 AA, XSS, CSP, keyboard and focus |
| `TESTING_EVALUATION/TEST_INVENTORY_AND_GAPS.md` | Test counts, mocks, coverage gaps, CI state |
| `TESTING_EVALUATION/EVALUATION_HARNESS_ASSESSMENT.md` | RAGAS, routing cases, held-out evidence |
| `ENGINEERING_STANDARDS/ENGINEERING_STANDARDS.md` | Evidence discipline, review, definition of done |
| `ENGINEERING_STANDARDS/OBSERVABILITY_AND_RELIABILITY.md` | Telemetry, tracing, limits, cancellation |
| `DECISIONS/OPEN_QUESTIONS.md` | U1–U10 and O2–O4 mapped to roadmap work |
| `DECISIONS/ADR_REVIEW.md` | Review of the decision ledger against code |

## Headline position (2026-12-04)

- The repository is unusually honest about its own evidence: it distinguishes current implementation, approved target direction, unresolved decisions and demonstrations with dates.
- The Frappe control-plane direction is sound and the normalized write lifecycle is the strongest part of the codebase.
- The highest-risk issue is not the new write path. It is the **legacy M5 code-edit proposal API**, which is session-reachable without a developer-role check, is GET-able, and whose default repository root is the NexMate app repository (`apps/erpnext_ai_copilot`). Execution is Administrator-only and owner-bound because of a malformed permission check; no normal-user escalation is demonstrated, but the unguarded API and GET surface should be retired.
- The second is a **policy/enforcement contradiction**: a cloud generation provider configured in `.env` receives automatic egress grants for prompts, history, company content and live results, although `SECURITY.md` says provider configuration is not cloud consent.
- The third is a **retrieval correctness defect**: confidence classification reads the BM25 index of the legacy generation while retrieval uses the active generation.
- Product invariants "version-aware" and the primary developer audience are not served by the supported Desk path: Desk denies the code route and suppresses installed-version lookup.
- The offline Python and frontend suites were run locally on 2026-12-04: 992 Python tests OK with 4 environmental skips, Vitest 178/178, typecheck and build clean, legacy harness 134/0, strict OpenSpec 2/0 + 18/0. No live Frappe, model, Chroma index, Docker build or CI run was available; GitHub Actions is blocked by an account billing lock.
