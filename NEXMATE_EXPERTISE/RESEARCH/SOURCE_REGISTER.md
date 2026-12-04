# Source Register

**Date:** 2026-12-04
**Scope:** External and repository sources used in the takeover audit.
**Status:** V for repository sources inspected; P/F for external sources as labelled.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

External pages were retrieved or verified by the research pass on 2026-12-02 unless noted. Where a source could not be fetched directly, that is stated rather than hidden.

## Repository sources (V)

| Source | Use |
|---|---|
| `PROJECT.md`, `AGENTS.md` | Product scope, authority, scope rule, model-download rule |
| `ARCHITECTURE.md` (816 lines) | Canonical HLD, current/target status, U1–U10, G1–G7 |
| `ROADMAP.md` | Historical acceptance and future gates |
| `SECURITY.md` | Standing policy and policy-vs-enforcement limits |
| `EVALUATION.md` | Acceptance methods, RAGAS baseline, gates |
| `DEVELOPMENT.md`, `README.md` | Setup, deployment, limitations |
| `DECISIONS.md` (1,023 lines) | ADR ledger and approval provenance |
| `openspec/specs/` and `openspec/changes/` | Maintained requirements and active changes |
| `progress/CURRENT.md`, `progress/BLOCKERS.md`, `progress/JOURNAL.md` | Dated historical evidence; not design authority |
| Source files cited inline in each note | Verified implementation anchors |

Repository commands used: `git status`, `git log`, `git ls-remote`, `git show`, `gh run list`, `gh run view`, `gh pr list`, Python static inspection. No product tests could run (see `RESEARCH/TAKEOVER_AUDIT.md`).

## Standards and security sources (P)

| Source | URL | Year | Use |
|---|---|---|---|
| OWASP Top 10 for LLM Applications 2025 | https://genai.owasp.org/llm-top-10/ | 2024/2025 | LLM01, LLM05, LLM06, LLM07, LLM08, LLM10 |
| OWASP 2026 Top 10 release note | https://genai.owasp.org/2026/09/01/owasp-genai-security-project-unveils-2026-top-10-for-llm-applications-new-agent-control-standard-and-sponsors-as-community-tops-30000-members/ | 2026 | Re-check before launch |
| OWASP Prompt Injection Prevention Cheat Sheet | https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html | current | Indirect injection, privilege separation |
| OWASP RAG Security Cheat Sheet | https://cheatsheetseries.owasp.org/cheatsheets/RAG_Security_Cheat_Sheet.html | current | Retrieval poisoning, tenant isolation |
| OWASP XSS Prevention Cheat Sheet | https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html | current | Sanitization, safe sinks, CSP |
| OWASP Transaction Authorization Cheat Sheet | https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html | current | Out-of-band authorization, dual control |
| DOMPurify | https://github.com/cure53/DOMPurify | 2026 (v3.5.0) | Sanitize as last step |
| NIST AI RMF 1.0 (AI 100-1) | https://www.nist.gov/itl/ai-risk-management-framework | 2023 | Govern/Map/Measure/Manage |
| NIST Generative AI Profile (AI 600-1) | https://doi.org/10.6028/NIST.AI.600-1 | 2024 | GAI risk actions |
| ISO/IEC 42001:2023 | https://www.iso.org/standard/42001 | 2023 | AI management system |
| EU AI Act (Reg. 2024/1689) | https://eur-lex.europa.eu/eli/reg/2024/1689/oj | 2024 | Transparency and high-risk timeline |
| CWE-367 TOCTOU | https://cwe.mitre.org/data/definitions/367.html | current | Stale-state approval risk |
| Google AIP-155 | https://google.aip.dev/155 | current | Idempotency via request IDs |
| WCAG 2.2 | https://www.w3.org/TR/WCAG22/ | W3C Recommendation 2024-12-12 | Accessibility AA criteria |

## Retrieval and evaluation sources (P/F)

| Source | URL | Year | Use |
|---|---|---|---|
| BEIR | https://arxiv.org/abs/2104.08663 | 2021 | Hybrid/zero-shot retrieval evidence |
| RRF (Cormack et al.) | https://dl.acm.org/doi/10.1145/1571941.1572114 | 2009 | Rank fusion |
| HyDE | https://arxiv.org/abs/2212.10496 | 2022/2023 | Query rewriting trade-offs |
| Anthropic Contextual Retrieval | https://www.anthropic.com/research/contextual-retrieval | 2024 | Contextual chunks, reranking (vendor experiment) |
| LlamaIndex Auto Merging Retriever | https://developers.llamaindex.ai/python/framework/integrations/retrievers/auto_merging_retriever/ | current | Parent-document retrieval |
| Chroma collections configuration | https://docs.trychroma.com/docs/collections/configure | current | Model/dimension immutability, rebuild |
| RAGAS | https://arxiv.org/abs/2309.15217 | 2023 | Faithfulness metric design |
| MT-Bench judge biases | https://arxiv.org/abs/2306.05685 | 2023 | Position/verbosity bias |
| Self-preference bias | https://arxiv.org/abs/2410.21819 | 2024 | Same-model judging risk |
| τ-bench | https://arxiv.org/abs/2406.12045 | 2024/2025 | Agent reliability, pass^k |
| MCP specification | https://modelcontextprotocol.io/specification/2026-07-28 | 2026 | Tool contracts, human approval |
| OpenTelemetry GenAI conventions | https://github.com/open-telemetry/semantic-conventions-genai | 2025–2026 (Development) | Telemetry attributes |

## Frappe / ERPNext sources (P)

| Source | URL | Year | Use |
|---|---|---|---|
| Frappe REST API | https://docs.frappe.io/framework/user/en/guides/integration/rest_api | current | Whitelisted methods, verbs |
| Users and Permissions | https://docs.frappe.io/framework/user/en/basics/users-and-permissions | current | Roles, permlevel, User Permissions, if_owner |
| Background jobs | https://docs.frappe.io/framework/user/en/api/background_jobs | current | Queue semantics |
| Realtime basics | https://docs.frappe.io/framework/user/en/basics | current | socket.io, room scoping |
| Frappe auth source (v16) | https://github.com/frappe/frappe/blob/version-16/frappe/auth.py | v16 | CSRF, unsafe methods |
| Frappe permissions source (v16.63.1) | https://github.com/frappe/frappe/blob/v16.63.1/frappe/permissions.py | v16.63.1, 2026-12-04 | `has_permission` unknown-ptype behavior |
| Frappe whitelist defaults (v16.63.1) | https://github.com/frappe/frappe/blob/v16.63.1/frappe/__init__.py | v16.63.1, 2026-12-04 | Default allowed HTTP methods |
| Frappe security best practices | https://docs.frappe.io/framework-git/security/security-best-practices | current | Direct fetch returned 404; content seen via search index — **partially verified** |

## Sources not fully verified

- EU Digital Omnibus Regulation (EU) 2026/1744: cited by multiple legal analyses; EUR-Lex text was not retrieved in this pass. Treat the deadline change as **F**, not V.
- Frappe multitenancy: no single canonical official page was verified. Site isolation is treated as deployment configuration to test, not as a cited guarantee.
- Google SRE automation chapter URL was not fetched; not used as a load-bearing claim.
