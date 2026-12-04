# Egress and Privacy Assessment

**Date:** 2026-12-04
**Scope:** Provider calls, data classes, grants, BYOK and logging.
**Status:** V for code facts; P for policy standards; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Policy as written

`SECURITY.md` and `ARCHITECTURE.md` define local-default data classes: company documents/code, resolved issues, live ERPNext results, page context, prompts and conversation history, NLU/classification/condensation input/output, embeddings, telemetry and Debug data. Cloud transmission requires explicit approved policy for the exact data classes, provider and purpose; revocation must apply to subsequent calls; secrets are excluded regardless (`SECURITY.md:188-209`, `ARCHITECTURE.md:572-582`). Provider configuration alone is not consent.

## Enforcement as implemented

### Global provider path

`rag/egress.check(data_class, provider, purpose, payload_text, grant)` is the single choke point. It validates the data class and purpose, calls `assert_no_secrets`, and then:

- If a request-scoped `grant` is present: provider must match; `local=True` permits; otherwise `cloud_consent=True` and the data class must be in the grant's `data_classes` (`rag/egress.py:104-135`).
- Otherwise the global table is authoritative. `default_generation_grants()` grants the configured `GENERATION_PROVIDER` **every** data class for **every** purpose (`rag/egress.py:57-78`).

**Finding:** the global default is not deny-by-default in the sense the policy claims. It is "deny-by-default except the provider named in `.env`, which is granted everything". Setting `GENERATION_PROVIDER=openai` is sufficient to send prompts, history, company content and live results. No `DECISIONS.md` entry, no data-class approval and no revocation mechanism is involved. This is the single largest policy/enforcement gap.

**Status:** V (code), conflict with `SECURITY.md:188-209` (V). Severity HIGH.

### Request-scoped BYOK path

`ModelConfig.egress_grant()` returns `local=True` for Ollama/LM Studio, and for cloud providers returns `cloud_consent` plus all four `CONSENT_DATA_CLASSES` (`rag/model_config.py:45-53`). The provider registry fixes `CONSENT_DATA_CLASSES = ("prompt", "history", "company_content", "live_result")` (`rag/providers.py:18`). The grant does not constrain purpose; `check()` with a grant returns before the purpose table is consulted.

**Finding:** a user who enables a cloud BYOK connection can send company documents and live results for any purpose (answer, retry, NLU, condensation, write intent) without an administrator approving that provider/data-class combination. Whether this is acceptable is a product decision, not a code accident. It conflicts with the written policy's "exact data classes, provider and purpose" requirement.

**Status:** V (code), decision needed (SEC-03). Severity HIGH.

### Secret handling

`assert_no_secrets` rejects the literal values of `NEXMATE_SERVICE_KEY`, `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`, the string `x-nexmate-key`, and any 64-hex token (`rag/egress.py:81-101`). Audit redaction checks the same three env values plus `secret`/`password` key names and 64-hex (`audit.py:125-153`).

Gaps:
- BYOK keys for Gemini/OpenRouter/DeepSeek/Groq/custom endpoints are not checked by value.
- A 64-hex hash (e.g., a SHA-256 in a document) is treated as a credential and blocks the call; this may be a false positive in technical content.
- The service key is checked, but not bearer tokens, cookies or other credential shapes.

**Status:** V. Severity MEDIUM.

### What leaves the box

| Path | Data | Destination | Control |
|---|---|---|---|
| RAG answer | prompt, history, retrieved company content | configured provider | global grant or BYOK grant |
| NLU / condensation | prompt + history | same | same |
| Write intent | prompt, history, company content, live result | same | same |
| Embeddings | chunk text / query | local HuggingFace only | local grant |
| Evaluation judge | eval rows | local Ollama | `("eval","ollama","evaluate")` |
| Provider probe | key + endpoint, **no content** | provider models endpoint | service-authenticated, owner-checked (`provider_config.py:424-447`) |
| Telemetry | route/confidence/latency/IDs + `refined_question`/`intent_topic` | application log | none beyond stdlib logging |
| Audit | metadata, hashes, reasons, no raw field values | Frappe DocType | append-only, redacted |

## Privacy risks

1. **Configuration is consent (HIGH).** See above.
2. **Per-user cloud consent (HIGH, decision).** See above.
3. **Telemetry content (MEDIUM).** `refined_question` is derived from the user's message and prior turns; it can contain customer names or account identifiers. Logs may be shipped to a central system with broader access than the ERP. Fix: omit by default, hash if correlation is needed, gate verbose logging behind a debug flag.
4. **Audit content (LOW/MEDIUM).** The normalized write audit stores target, reason, action, decision reason, hashes and result identifiers. Reasons are operator-entered text and may contain business context. Redaction is name/shape-based, not semantic. Retention and access are unresolved (U7).
5. **Embeddings (LOW).** Local only; no remote embedding path is enabled. Vector inversion is a theoretical risk, but the corpus is already accessible to the same trust domain. Do not enable remote embeddings without a grant.
6. **Backups and logs (UNVERIFIED).** No repository evidence of log rotation, retention or backup encryption. This is deployment work, not code.

## What would make the policy true

1. Replace `default_generation_grants()` with an explicit grant file/config that is separate from provider selection and requires a recorded approval (data class, provider, purpose, approver, expiry). Fail closed for any non-local provider without it.
2. Constrain BYOK grants to the connection's declared provider and data classes; require an administrator to enable cloud providers, or record each user consent as an auditable grant with scope and expiry.
3. Expand secret detection to the active BYOK key and all provider env names; carry the request's secret set into egress and audit.
4. Remove content fields from default telemetry; add a redacted debug mode with retention.
5. Add tests that assert: (a) selecting a cloud provider without a grant does not call it; (b) a grant for `prompt` does not permit `company_content`; (c) revocation takes effect on the next call; (d) a BYOK key never appears in a prompt, log or audit entry.

## Evidence status and limits

- Code facts are V.
- No live provider call was made; no actual `.env` was read. The current deployment's provider is unknown.
- The 2026-11-29 live verification used a deterministic stub, not a real model, so it does not test egress behavior.
- `SECURITY.md`'s "NO GRANT" decision is a governance statement; the code's default grant table is not consistent with it. This is the key contradiction to resolve before any cloud provider is used.
