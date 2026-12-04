# Security Assessment

**Date:** 2026-12-04
**Scope:** Authorization, tool execution, injection, audit and isolation at `a2c7a0e`.
**Status:** V for code facts; P for external standards; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.
**Method:** Read-only source inspection and static reasoning. No live Frappe site, model call or exploit was executed.

## Trust model in one paragraph

The browser is untrusted. It speaks only to authenticated Frappe methods on the Desk path. Frappe derives user, site, capability and retrieval scope, and owns conversations, proposals, decisions and audit. Inference is private, requires a shared service credential, validates a frozen envelope and never authorizes a business read or write. The model is untrusted output: it may request, but not grant, access. This is the right shape (V; `ARCHITECTURE.md:462-494`, `service/auth.py`, `api.py`).

## Findings

### SEC-01 — HIGH (potential): legacy M5 code-edit API is session-reachable without a developer-role gate

**Evidence (V):**
- `create_tool_proposal`, `approve_tool_proposal`, `reject_tool_proposal`, `execute_tool_proposal` are plain `@frappe.whitelist()` methods, not POST-only (`api.py:1240`, `:1280`, `:1295`, `:1380`).
- `create_tool_proposal` refuses `business_write` but accepts `code_edit` (`api.py:1248-1255`); `proposals.create_proposal` accepts only `code_edit` (`proposals.py:561-565`).
- The only identity check is `_gateway_context()`, which requires an authenticated non-Guest session and a configured site `nexmate_service_key` + inference URL — **no role or capability check** (`api.py:678-692`). An unconfigured site throws before any proposal is created, a narrow precondition.
- Approval is owner-only, so the same authenticated user can create and approve their own proposal (`proposals.py:771-818`).
- Execution writes the proposal `payload` to the target file, stages and commits it (`api.py:1430-1439`).
- The default code root is the **installed app root** (`apps/erpnext_ai_copilot`), not a narrow source subtree (`api.py:1325-1347`; `frappe.get_app_path` returns the package path, whose parent is the app root). Whether the executor's `git status`/`commit` can run depends on installation: a development checkout or a configured `nexmate_code_root` Git repo works; the documented manual `cp -R frappe_app` install may not include `.git`, in which case git fails. A relative target can reach tracked files in the app, not other installed apps.
- `execute_proposal` contains a malformed permission recheck: `frappe.has_permission(doc.doctype, doc.name, user=actor)` passes the proposal name as the `ptype` argument (`proposals.py:959-972`). Its behavior is unverified: if it returns `False`, execution is denied and the path is broken; if it raises, the exception is swallowed and execution proceeds. Either way, **the path is not gated by design**.

**Impact (V against Frappe v16.63.1, 2026-12-04):** the authorization gap is real, but the exploit is narrower than "any employee writes code". The malformed recheck passes the proposal name as `ptype`; Frappe's `has_permission` returns `False` for an unknown ptype for every non-Administrator user, and `True` for `Administrator` (Frappe v16.63.1 `frappe/permissions.py`, checked 2026-12-04; see `RESEARCH/SOURCE_REGISTER.md`). The denial is raised, so a normal user's execution is blocked. Execution is also owner-bound: `execute_proposal` requires `actor == proposal.actor`, and only the owner may approve. Therefore a normal user cannot create a proposal owned by an Administrator, and an Administrator cannot execute a proposal owned by someone else. The residual risks are: any user can create and self-approve durable code proposals (spam/DoS, misleading state), all four methods are state-changing GETs (CSRF-exposed), and an Administrator can execute their own code proposal with a tracked-file overwrite under the app root. A full CSRF chain would need the Administrator to own the proposal and the attacker to know its random id, so "one-click normal-user RCE" is **not demonstrated**. Retire or gate the path as defense-in-depth; do not describe it as an active privilege escalation. Re-verify on the target 16.31/16.33 patch level.

**Fix (R):** retire the M5 code-edit lifecycle from session-reachable methods, or gate it behind an explicit developer capability **and** bind the root to the NexMate app with a configured allowlist. Make state-changing methods POST-only. Add a test that a non-developer session receives a permission denial for create/approve/execute. This is security hardening, but because it removes an existing API surface it needs an approved OpenSpec change and independent security review.

### SEC-02 — HIGH: configuration is treated as cloud-data consent

**Evidence (V):** `default_generation_grants()` grants `(prompt|history|company_content|live_result, configured_provider, answer|retry|nlu|condense|write_intent)` for whatever `GENERATION_PROVIDER` is set (`rag/egress.py:57-78`). `SECURITY.md` says provider configuration alone is not consent and cloud transmission needs explicit approved policy recorded in `DECISIONS.md` (`SECURITY.md:188-209`). An `.env` edit is not a recorded approval.

**Impact:** a cloud provider can receive private company content with no grant mechanism, no revocation, and no operator confirmation beyond setting an env var. The per-call guard is real but the default table is permissive by configuration.

**Fix (R):** require an explicit grant source (signed config or startup file separate from the provider selection) and fail closed for any non-local provider without it. Record grants with data class, provider, purpose, approver and expiry. Add tests proving that selecting a cloud provider alone does not transmit. This needs an owner decision because it changes deployment behavior and cloud-consent semantics (U6).

### SEC-03 — HIGH (decision needed): per-user BYOK consent bypasses organizational consent

**Evidence (V):** when `allow_user_model_configs` is enabled, any user can create a provider connection with `cloud_consent=1` (`provider_config.py:302-344`). `active_payload` then supplies the key and consent to inference for that user's turn (`provider_config.py:262-299`). `ModelConfig.egress_grant()` grants **all** `CONSENT_DATA_CLASSES` for any purpose once consent is true (`rag/model_config.py:45-53`, `rag/providers.py:18`). The data classes include `company_content` and `live_result`.

**Impact:** a user can send retrieved company documents and live ERP results to a cloud provider they chose, using their own key, without an administrator or owner approving that provider/data-class combination. The checkbox is a user consent, not an organizational data-export approval. This may be an intentional BYOK product decision, but it conflicts with `SECURITY.md`'s "exact data classes, provider and purpose" policy and with `DECISIONS.md`'s no-grant posture.

**Decision needed:** either (a) restrict BYOK cloud connections to administrators or an allowlisted provider set, or (b) record per-user consent as an approved grant class with explicit scope and audit. Do not leave the ambiguity.

### SEC-04 — MEDIUM/HIGH: state-changing legacy and BYOK methods are GET-able

**Evidence (V against Frappe v16.63.1, 2026-12-04):** the M5 methods use `@frappe.whitelist()` without `methods=["POST"]` (`api.py:1240`, `:1280`, `:1295`, `:1380`). With no `methods=`, Frappe allows GET/POST/PUT/DELETE/QUERY; CSRF validation returns early for GET, and the default session cookie is `SameSite=Lax`, so a top-level link GET carries the cookie. The new normalized methods correctly use `methods=["POST"]` (`api.py:1541`, `:1567`, `:1590`).

The same defect affects the BYOK methods: `save_provider_connection`, `delete_provider_connection`, `save_provider_model`, `delete_provider_model`, `set_active_model` are plain `@frappe.whitelist()` (`api.py:783-830`). A CSRF-GET link can create a cloud connection with an attacker's key; changing an existing connection or setting it active requires the random record id, and the response is not readable cross-origin, so a full chain is not demonstrated. The key may also appear in access logs as a query parameter. This is MEDIUM and should be fixed in the same POST-only pass.

**Impact:** a crafted top-level link can create a proposal or a provider connection if the parameters are known and the user is logged in. Approving/executing a proposal or activating a connection requires the random id, so a full chain is not demonstrated. Owner/Administrator checks further limit execution. The state-changing GET surface is still a defect: make every state-changing method POST-only; GET is for reads.

### SEC-05 — MEDIUM: telemetry can contain user content

**Evidence (V):** the orchestrate log line includes `intent_topic` and `refined_question` (`service/main.py:914-933`; streamed variant `:741-760`), although the comment says "decision metadata only". The refined question is derived from the user's message and history.

**Impact:** company identifiers or sensitive wording can enter application logs with weaker retention/access controls than the audit ledger. `SECURITY.md` says secrets are excluded; content is not necessarily a secret, but privacy policy should be explicit.

**Fix (R):** hash or omit `refined_question`/`intent_topic` by default; log only route/confidence/latency/IDs. If content logging is required for debugging, put it behind an explicit, time-bounded debug flag with redaction and access control.

### SEC-06 — MEDIUM: audit and egress secret detection covers only three env names

**Evidence (V):** `egress._secret_values()` checks `NEXMATE_SERVICE_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` (`rag/egress.py:24-25`, `:81-101`); `audit._redact_details` checks the same three (`audit.py:144-148`). BYOK keys for Gemini, OpenRouter, DeepSeek, Groq and custom endpoints are not env vars and are not scanned by value. Only a 64-hex pattern is caught generically.

**Impact:** a user-pasted provider key or a secret with a different shape can reach a prompt, log or audit detail. The 64-hex rule also creates false positives for 64-character hex hashes.

**Fix (R):** carry a per-request secret set (including the active BYOK key) into egress/audit redaction, expand provider env names, and add tests for each provider key shape. Prefer not to put keys in prompts at all; validate that the key substring is absent.

### SEC-07 — MEDIUM: prompt injection is mitigated by architecture, not by content handling

**Evidence (V):** retrieved chunks and authorized ERP data are inserted into prompts with source labels (`rag/generator.py:303-318`, `orchestrator.py:977-1004`). There is no instruction/data separation beyond prose rules, no content provenance signature, and no output policy check before display. The model can request an ERPNext read, but Frappe authorizes it; it can propose a write, but a human must approve it. So the blast radius is bounded, not zero.

**Impact:** indirect injection can steer answers, induce a permitted read and then summarize it, or craft a misleading proposal. It cannot directly execute a write or bypass Frappe permission. This matches OWASP LLM01's guidance that prompt injection has no complete technical fix and must be contained by privilege separation and human approval (P: OWASP LLM01:2025).

**Fix (R):** mark retrieved content as untrusted data with explicit delimiters and an instruction hierarchy; never let retrieved text alter tool scope; validate output against a policy (no secret exfiltration, no instruction-following artifacts); add injection regression cases to the evaluation set. Keep the current human approval for writes.

### SEC-08 — MEDIUM: shared service credential permits caller impersonation if leaked

**Evidence (V):** a single `NEXMATE_SERVICE_KEY` authenticates every request; a holder can set `user` and `site` in the envelope (site must match the configured site) and invoke any endpoint (`service/auth.py:382-397`, `:405-439`). There is no per-caller identity, mTLS, signed body or replay protection.

**Impact:** key compromise equals full user impersonation on the inference boundary, including code tools and provider keys. The key is server-side only, which is good, but it is a single long-lived secret with no rotation record in code.

**Fix (R):** per-deployment rotation runbook with overlap, request signing/timestamps, and eventually workload identity/mTLS. This is U4; do not claim it is solved by the current HMAC compare.

### SEC-09 — MEDIUM: no rate limiting or resource budget

**Evidence (V):** no rate-limit middleware, per-user quota, request queue or token budget in `service/main.py`; each turn can fan out to multiple model calls (NLU, condensation, generation, retries, write intent). Streaming has a 512-delta/1MB cap (`service/main.py:606-628`), not a cost cap.

**Impact:** OWASP LLM10 unbounded consumption; a single user or loop can consume provider quota and latency. The model timeout (120s) bounds one call, not a session.

**Fix (R):** per-user/site token and request budgets, concurrency limits, cancellation propagation and provider circuit breakers.

### SEC-10 — LOW/MEDIUM: CORS default and stale comment

**Evidence (V):** CORS defaults to `*` with a comment that the service "holds no secrets" (`service/main.py:294-304`), which is stale: the service now handles BYOK provider keys and the ERPNext version credential. The service still requires the `X-NexMate-Key` header except in explicit dev-unauth mode.

**Impact:** in dev-unauth mode, a malicious website in the user's browser could call localhost and read responses. In normal mode, CORS alone is not authentication; the key still protects. Remove the false comment and default to an allowlist.

### SEC-11 — DESIGN GAP: self-approval, no dual control

**Evidence (V):** `_require_execution_approval` requires `approver == actor` (`proposals.py:2185-2193`); the lifecycle explicitly says owner-only.

**Impact:** "human-approved" is satisfied, but a single compromised account can approve and execute its own draft. For high-value DocTypes (payments, GL, payroll), dual control is established practice (P: OWASP Transaction Authorization; NIST AC-5). This is a product/security decision, not a bug in the current scope.

**Fix (R):** add an optional second-approver requirement for configured high-risk DocTypes, with separation-of-duties checks; keep single-owner approval for low-risk drafts.

### SEC-12 — LOW: test hook reachable in production

**Evidence (V):** `execute_tool_proposal` honors `preconditions.force_uncertain` to simulate a timeout (`api.py:1395-1397`). It is a test hook on a session-reachable path (which should be retired under SEC-01).

**Impact:** a user can force an `uncertain` state and block a target lock until reconciliation; low, but it is production code pretending to be a test fixture.

## Controls that are real (do not regress)

- Desk browser never holds the service key or calls inference directly (`frappe_app/frontend/src/services/gateway.ts:117-176`; V).
- Frozen gateway envelopes; forged user/site/persona refused; site mismatch 403 (`service/auth.py:405-439`; V).
- Business reads run as `frappe.session.user` with native permissions, field-level enforcement, explicit projection and anti-oracle collapse (`erpnext_read.py:344-550`; V).
- Metadata is capability-gated before existence/policy; `istable`/`issingle` excluded; five-field projection (`doctype_meta.py`; V).
- Normalized writes are staging-only, allowlisted, protected-field-first, permlevel-checked, version-checked, idempotent and audited fail-closed (`write_policy.py`, `erpnext_write.py`, `proposals.py`; V).
- The read-only proposal card has no execution controls; the browser receives a bounded projection (`WriteProposalCard.vue`, `write_proposal_projection`; V).
- Frontend has one `v-html` sink and an escape-first renderer; hostile markdown tests exist (V; see `FRONTEND_UX/ACCESSIBILITY_AND_SECURITY.md`).

## OWASP mapping

| OWASP 2025 entry | NexMate position |
|---|---|
| LLM01 Prompt Injection | Partially contained by architecture; no content-level defense (SEC-07) |
| LLM02 Sensitive Information Disclosure | Read boundary strong; telemetry/BYOK gaps (SEC-03/05/06) |
| LLM05 Improper Output Handling | Frontend renderer strong; no server-side output policy |
| LLM06 Excessive Agency | Writes are human-approved; legacy code executor violates least privilege (SEC-01) |
| LLM07 System Prompt Leakage | No secrets in prompts; prompt rules are not confidential |
| LLM08 Vector/Embedding Weaknesses | Coarse ACL, no poisoning defenses; corpus ingestion is trusted-operator only |
| LLM10 Unbounded Consumption | No quotas/rate limits (SEC-09) |

## Priority

1. SEC-01/SEC-04 (retire or gate the legacy code executor; POST-only).
2. SEC-02 (egress default must match `SECURITY.md`).
3. SEC-03 (owner decision on BYOK cloud consent).
4. SEC-05/06/09 (telemetry, redaction, budgets).
5. SEC-07/11 (injection evaluation, dual control for high-risk writes).
