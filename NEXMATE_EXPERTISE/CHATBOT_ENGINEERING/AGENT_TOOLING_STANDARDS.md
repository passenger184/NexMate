# Agent and Tooling Standards

**Date:** 2026-12-04
**Scope:** How NexMate's fixed-tool router compares with modern tool-calling and agent engineering.
**Status:** P for external standards; V for NexMate code; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## NexMate's model

NexMate is not an autonomous agent. It is a **router plus fixed server-side tools**:

- The model classifies intent and writes prose; it does not choose arbitrary tools from a schema.
- The orchestrator dispatches to a fixed set: RAG retrieval, code read/search/explain, ERPNext read request, or a bounded write intent (`orchestrator.py:1063-1301`, `:1402-1558`; V).
- Tool inputs are validated by server code, not by a model-visible JSON Schema.
- Tool outputs are returned to the orchestrator, not fed back into a model loop (except the ERPNext authorized-context answer leg).
- Writes never execute in inference; Frappe owns the proposal, decision and execution lifecycle (`proposals.py`; V).

This is a deliberate and defensible design for an ERP assistant: lower cost, predictable latency, a small authorization surface and no unbounded loop. It is not "agentic" in the 2025–2026 tool-calling sense, and that is not a defect by itself.

## Relevant standards

### Tool contracts

MCP standardizes tools over JSON-RPC with JSON-Schema inputs/outputs and recommends human approval for invocations; tool execution errors should be returned in-band so the model can correct (P: MCP Specification 2026-07-28). NexMate's `tools/contracts.py` has a frozen contract table for M5 operations, but it is not a general registry and is not model-visible (`tools/contracts.py:194-226`; V).

### Structured outputs

Constrained decoding to a JSON Schema removes parse/retry failures (P: OpenAI Structured Outputs, 2024). NexMate's NLU and write-intent parsing use text JSON with a corrective retry (`orchestrator.py:242-308`, `:1483-1495`; V). This is provider-portable but brittle. Use structured outputs where the provider supports them; keep the deterministic parser as a fallback.

### Human-in-the-loop

The strongest pattern is an explicit interrupt: the agent proposes, a human approves/edits/rejects, then execution rechecks state and policy (P: LangGraph human-in-the-loop docs; OWASP LLM06; NIST AI RMF). NexMate's normalized write path implements the substance of this: immutable payload, owner approval, expiry, version recheck, target lock, idempotency and audit (`proposals.py`; V). Its gap is self-approval (no dual control) and no decision UI yet.

### Idempotency and stale state

A retried write must not double-apply; a TOCTOU gap between approval and execution must be closed by a version/precondition check. NexMate does both for normalized writes: `expected_modified`/`expected_docstatus`, unique idempotency scope, target lock, read-back reconciliation (`erpnext_write.py:497-610`, `proposals.py:1962-2356`; V). This matches established practice (P: Google AIP-155; CWE-367).

### Evaluation

Agent reliability is not a single success rate. pass^k (all k trials succeed) captures consistency; final-state assertions are stronger than prose grading (P: τ-bench, arXiv 2406.12045, 2024/2025). NexMate has no pass^k harness and no end-state write evaluation beyond the live 11-test suite. The live suite is a good start; repeat it and assert database state, not just HTTP status.

### Observability

OpenTelemetry GenAI semantic conventions define spans/attributes for chat, tool calls, retrieval and evaluation (P: OTel GenAI conventions, Development status, 2025–2026). NexMate logs one JSON line per turn and has no tracing (`service/main.py:914-933`; V). Adoption is a roadmap item, with the caveat that the conventions are not yet stable.

## Comparison

| Dimension | NexMate | Standard | Gap |
|---|---|---|---|
| Tool selection | Fixed router/NLU | Schema-driven tool calls | Predictable but inflexible |
| Tool input validation | Server-side strict | JSON Schema + server validation | Good, not model-visible |
| Tool result provenance | Source metadata | Structured result + provenance | Partial |
| Human approval | Owner approval, no dual control | Interrupt + approve/edit/reject | Strong, missing second approver |
| Idempotency | Yes for writes | Request IDs | Good |
| Stale-state check | Yes | Version precondition | Good |
| Observability | JSON logs | OTel spans | Gap |
| Agent evaluation | Routing cases + live suite | pass^k + end-state | Gap |
| Autonomy | None | Optional | Appropriate for ERP writes |

## Recommendations (R)

1. **Do not add an autonomous plan/execute loop for ERPNext writes.** The current proposal-first model is safer and easier to audit. Keep it.
2. **If the tool surface grows beyond a handful**, introduce a typed tool registry with JSON Schema inputs/outputs, side-effect class, approval requirement, timeout, typed errors and audit event. Reuse `tools/contracts.py` rather than creating a second contract system.
3. **Use structured outputs for NLU and intent extraction** where supported; retain the deterministic fallback.
4. **Add pass^k and end-state assertions** for the live write suite; a single green run is not reliability evidence.
5. **Add OTel-style tracing** (or at least a request-scoped trace id) across Frappe → inference → provider → retrieval; do not log raw content by default.
6. **Keep MCP deferred** until a concrete consumer and trust model exist; it is not a goal by itself (R15).

## Evidence limits

- No tool-calling agent was run; this is a design comparison.
- MCP and OTel references are standards-in-progress; pin versions at adoption.
- NexMate's fixed-tool model may be the right long-term choice; the recommendation is to make the contract explicit, not to chase agent fashion.
