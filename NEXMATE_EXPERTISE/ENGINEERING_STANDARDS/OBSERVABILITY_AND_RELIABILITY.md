# Observability and Reliability

**Date:** 2026-12-04
**Scope:** Telemetry, tracing, limits, cancellation, error handling and SLOs.
**Status:** V for code; P for OTel/SRE practice; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Current state

- One JSON log line per successful orchestrated turn: request id, conversation id, route, route_how, NLU kind/confidence, confidence, mode, context/retrieval flags, tools, fallback, provider/model, latency, error_type. `refined_question`/`intent_topic` were removed on 2026-12-04 (`service/main.py`).
- HTTP error paths may emit no telemetry line; uvicorn access logs cover them.
- No trace id propagation from Frappe to inference beyond a per-turn `request_id` generated in inference; Frappe has its own correlation for reads/writes.
- No metrics endpoint, no histograms, no dashboards, no alerting.
- No rate limit, quota, queue or circuit breaker.
- Streaming has a delta/char cap, not a cost cap (`service/main.py:606-628`).
- Cancellation: the stream worker is a daemon thread; client disconnect does not stop generation (`service/main.py:669-706`).
- Error handling is sanitized: provider errors map to a code; unexpected errors become a generic control event. This is good for leakage, but it hides root causes from operators.

## Standards

OpenTelemetry GenAI semantic conventions define spans and attributes for chat, tool calls (`gen_ai.tool.*`), retrieval (`gen_ai.retrieval.*`), usage and evaluation; the conventions are explicitly "Development" stability and should be pinned at adoption (P: OTel GenAI, 2025–2026). Google SRE practice: define SLIs/SLOs, instrument the critical path, and use error budgets; do not claim reliability without measurement (P, established practice).

## Gaps and risks

| ID | Gap | Impact |
|---|---|---|
| OB-01 | No distributed trace | Cannot correlate Frappe request → inference → provider → retrieval |
| OB-02 | No metrics/SLOs | No latency, error-rate or cost visibility |
| OB-03 | Content in logs | Privacy risk (refined question/topic) |
| OB-04 | No rate/cost budget | OWASP LLM10; provider quota exhaustion |
| OB-05 | No cancellation | Wasted tokens/latency after user stops |
| OB-06 | No provider circuit breaker | A failing provider can stall every turn |
| OB-07 | Error paths may be unlogged | Incident analysis blind |
| OB-08 | No queue/backpressure | Concurrent users can saturate CPU (embeddings, BM25) |

## Recommended instrumentation (R)

### Trace

- Frappe generates a trace/request id and forwards it in the envelope; inference uses it for all logs and provider calls; Frappe persists it with the turn and audit entries.
- Spans: gateway, conversation load, NLU, condensation, retrieval (vector/BM25/fusion), generation (attempt/retry), write-intent, ERPNext read round trip, Frappe proposal lifecycle.
- Attributes follow OTel GenAI where stable: model/provider, operation, token counts, tool name, retrieval top-k, document ids (hashed or internal ids, not content).

### Metrics

- `nexmate_turn_latency_ms` (p50/p95) by route and mode.
- `nexmate_route_total` by route/confidence/fallback.
- `nexmate_provider_errors_total` by provider/code.
- `nexmate_retrieval_candidates` and `nexmate_confidence` distribution.
- `nexmate_tokens_total` and estimated cost per turn/user/site.
- `nexmate_write_proposals_total` by state/decision/outcome.
- `nexmate_read_denials_total` by internal code (not exposed to users).

### Logs

- Default: IDs, route, confidence, latency, token counts, error code. Omit raw question/refined question.
- Debug mode: explicit, time-bounded, redacted, access-controlled; never log secrets or full provider responses.

### Limits

- Per-user/site request and token budgets; per-provider concurrency limits; timeout and cancellation propagation; a circuit breaker with a half-open probe.
- Bound retrieval passengers by tokens, not only count.

### SLOs (proposed, not agreed)

- p95 answer latency under a chosen budget (U9).
- Error rate < 1% excluding provider outages.
- Zero unauthorized reads/writes in the live negative suite.
- Zero secrets in logs/audit (tested).
These are placeholders; O2–O4 thresholds require owner agreement.

## Reliability review of current failure paths

- **Provider down:** NLU failure → clarify (safe); generation failure → provider error/buffered retry. Good degradation, but no circuit breaker.
- **Index missing:** startup fails loud (`service/main.py:270-274`). Good.
- **Audit failure:** normalized writes roll back. Good.
- **Frappe read failure:** collapsed denial, no data. Good.
- **Stream failure:** buffered final retry; partial view retained with an interrupted marker. Good UX, but no cancellation.
- **Process restart:** proposals/conversations persist in Frappe; inference is stateless. Good design; retrieval caches rebuild.

## Recommendations (R, ordered)

1. Add a trace id across Frappe → inference → provider; persist it with the turn and audit.
2. Add the metrics above and a minimal dashboard; define SLOs with the owner.
3. Remove content from default logs.
4. Add per-user/site token and request budgets.
5. Propagate cancellation and add provider circuit breakers.
6. Add a load test for concurrent embeddings/BM25 and a cost test for a 20-turn conversation.

## Evidence limits

- No runtime, metrics backend or load test was available; this is a design assessment.
- OTel GenAI conventions are not stable; pin a version when adopted.
- The latency/cost budgets are unknown (U9/O2); do not invent passing thresholds.
