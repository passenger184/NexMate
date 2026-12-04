# Conversational Routing and Task Dispatch

**Date:** 2026-12-04
**Scope:** `orchestrator.py`, `service/main.py`, `capabilities.py`, `evaluation/routing_cases.json`.
**Status:** V for code; P for external practice; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## What exists

Exactly seven response routes: `erpnext`, `code`, `rag`, `smalltalk`, `capability`, `clarify`, `out_of_scope` (`service/main.py:224`, `orchestrator.py:259-264`; V). `troubleshoot` is one of six NLU kinds, not an eighth route.

Routing layers:

1. **Layer 1 exact match** normalizes case/trailing punctuation for a small canonical set (`hi`, `hello`, `bye`, `thanks`, `ok`, `help`, etc.) and calls no model (`orchestrator.py:160-238`).
2. **Layer 2 NLU** asks the configured model for a bounded JSON verdict: kind (`conversational`, `capability`, `clarify`, `out_of_scope`, `troubleshoot`, `task`), subtype, topic, confidence, context dependency (`orchestrator.py:242-308`).
3. **Task router** for `task`: heuristics, then a classifier with one corrective retry; defaults to RAG if the classifier fails (`orchestrator.py:468-748`).
4. **Degraded path:** if NLU itself fails, only a strong heuristic may proceed; otherwise clarify. RAG is excluded from the degraded heuristic path to avoid a provider-dependent answer after a provider failure (`orchestrator.py:1096-1111`).

This is a sensible cost/latency design for a single-product assistant. It avoids a full agent loop and keeps the route surface observable.

## What is good

- Exact fast paths are deterministic and free.
- NLU timeout is short (20s default) and failure is honest (clarify, not blind RAG).
- The clarification path avoids executing a tool on an ambiguous message.
- Employee mode restricts code and schema and limits retrieval to public docs (`orchestrator.py:1196-1205`, `:1266-1289`; V), though mode is derived from roles at the gateway, which is the right place.
- The write intent is bounded, structurally validated and never executed in inference (`orchestrator.py:1402-1558`; V).
- Routing has a 29-case dataset and a unit-level harness (`tests/routing_cases.json`, `tests/test_routing_eval.py`) — the right shape, even though it mocks the model.

## Findings

### RT-01 — Desk denies the entire code route (V, HIGH product gap)

`gateway_attributed` + `route == "code"` returns a fixed "not available in Desk" message before any tool runs (`orchestrator.py:1187-1194`). The primary persona is a developer asking hook/controller/code-location questions (`PROJECT.md:42-54`). RAG over `our_code` only runs when the question contains a project-scope hint (`config.py:174-180`), and code-location questions often route to `code`. The supported Desk path therefore does not serve the primary audience's core questions.

This may be a deliberate security decision (no code execution from Desk), but it conflates **read/search/explain** with **edit/execute**. A safe read-only code route under Frappe authorization would not require the Git executor.

**Decision needed:** either authorize a read-only code route on Desk under a developer capability, or state explicitly that Desk is employee-only and developers use the standalone service. The current documents claim both audiences.

### RT-02 — Installed-version lookup is suppressed on Desk (V, HIGH product gap)

Desk-attributed requests return `unavailable_versions()` (`service/main.py:941-942`) and generation adds no version preamble (`orchestrator.py:1287-1289`). `PROJECT.md` makes version-aware answers non-negotiable. The target design should pass the installed Frappe/ERPNext version from the control plane in the envelope (it already knows it) and inject it into the prompt; the current suppression is a workaround, not a design.

### RT-03 — Write-intent detection is a regex gate (V, MEDIUM)

`_is_write_request` uses imperative/modal/frame/indefinite regexes (`orchestrator.py:1320-1379`). It is deliberately small and excludes information questions. Risks:

- False negatives: "Could you set the customer's credit limit to 5000?" may match; "The invoice should be updated to…" may not.
- False positives: "Create a custom DocType" is a how-to but matches the imperative; it will only produce an intent if the answer explicitly instructs a specific document with field values (`_INTENT_PROMPT`), so the second gate limits damage.
- Localization: only English patterns.

**Fix (R):** keep the deterministic gate but add an explicit "propose a draft" user action in the UI as the reliable path. Do not rely on regex coverage for a write capability claim.

### RT-04 — NLU output is parsed JSON, not a schema-constrained call (V, MEDIUM)

`_understand_with_llm` parses text and retries once on malformed output (`orchestrator.py:242-308`). This is provider-portable but brittle with small models; the historical `bye` failure was repeated unparseable output, not a routing regression (`ARCHITECTURE.md:723`). Structured outputs/constrained decoding would remove the parse-retry class, where the provider supports it (P: OpenAI Structured Outputs, 2024; LiteLLM passthrough). Keep a deterministic fallback.

### RT-05 — Routing evaluation is mostly mocked (V, MEDIUM)

`tests/test_routing_eval.py` scripts the NLU verdict per case and asserts wiring, not model behavior. The full live NLU matrix is incomplete; the best historical live result is 28/29 with one `bye` variance (`ARCHITECTURE.md:722-723`). Mocked routing is useful but cannot support a quality claim.

**Fix (R):** add a live-model, repeatable routing run (same 29 cases + held-out cases, multiple seeds/temperatures where supported) and record pass^k, not a single pass. τ-bench's pass^k is the relevant reliability metric for tool-using agents (P: arXiv 2406.12045).

### RT-06 — No cancellation propagation (V, MEDIUM)

The streaming worker runs in a daemon thread; a client disconnect does not stop generation or the provider call (`service/main.py:669-706`). Frappe's request timeout bounds the caller, not the worker. This is a cost and resource risk (OWASP LLM10). Add cooperative cancellation or a bounded queue with timeouts.

## Comparison with agent-tooling practice

NexMate is a **router with fixed tools**, not a model-driven tool-calling agent. That is a legitimate design: it is cheaper, more predictable and easier to authorize. The trade-off is extensibility; adding a tool requires a new route/intent and code, not a schema registration. MCP is explicitly deferred (R15) and should remain so until there is a measured need.

If the tool surface grows, the next step is a typed contract registry with JSON Schema inputs/outputs, explicit side-effect class and approval requirement (P: MCP tools, 2026 spec; OpenAI structured outputs). Do not introduce an autonomous plan/execute loop for ERPNext writes; the current human-approved proposal path is safer and simpler.

## Recommendations (R)

1. Decide the Desk developer-capability question before adding more routes.
2. Pass the installed version from Frappe and inject it into generation; remove the suppression.
3. Replace NLU text parsing with structured output where supported; keep the heuristic fallback.
4. Add a live routing matrix with pass^k and a held-out set.
5. Add cancellation/timeout budgets for streaming.
6. Do not build an agent loop; keep the router and typed tools.

## Evidence limits

- No live model call or routing run was executed for this audit.
- Historical 29-case and 28/29 results are reported evidence, not reruns.
- The routing code is V; its model-dependent behavior is not.
