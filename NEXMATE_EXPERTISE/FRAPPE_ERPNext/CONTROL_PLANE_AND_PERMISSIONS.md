# Frappe Control Plane and Permissions

**Date:** 2026-12-04
**Scope:** `frappe_app/erpnext_ai_copilot/api.py`, `service/auth.py`, `erpnext_read.py`, `doctype_meta.py`, `conversations.py`.
**Status:** V for code; P for Frappe documentation; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## Entry points

| Method | Verb | Identity | Purpose |
|---|---|---|---|
| `ask` | POST (`methods=["POST"]`) | Session + CSRF | Desk chat turn; forwards to inference |
| `start_conversation`, `get_conversation`, `list_conversations`, `reset_conversation` | whitelisted (GET/POST) | Session | Owned history |
| `get/save/delete` provider config | whitelisted | Session + owner | BYOK |
| `get_write_proposal` | whitelisted | Session + owner | Bounded proposal projection |
| `decide_write_proposal`, `execute_write_proposal`, `repair_audit_pending` | POST | Session + owner (+ System Manager for repair) | Normalized write lifecycle |
| `create/approve/reject/execute_tool_proposal` | whitelisted (GET/POST) | Session + owner | Legacy M5 code-edit lifecycle (**risk**, see SEC-01) |
| `query_audit`, `get_debug_view` | whitelisted | Session + actor/site | Audit/Debug read |

Sources: `api.py:715-750`, `:769-863`, `:1240-1452`, `:1520-1643` (V).

## Envelope and inference boundary

`api.ask()` builds a server-derived envelope: question, user, site, mode (capability), `execution_scope="frappe-attributed"`, retrieval scope, optional write-scope presence signal, optional BYOK config, optional conversation block, optional authorized context (`api.py:865-910`). It forwards with the service key to `/orchestrate` (`api.py:265-283`, `:505-553`).

`service/auth.py` requires:

- exact `X-NexMate-Key` (64 hex, not a repeated pattern), compared with `hmac.compare_digest` (`service/auth.py:16-21`, `:382-390`);
- if any envelope field is present, service authentication and a complete envelope (`user`, `site`, `execution_scope`, `mode`) (`:405-424`);
- non-Guest, valid identities, site equal to `NEXMATE_FRAPPE_SITE`, 403 on mismatch (`:420-428`);
- frozen shapes and bounds for conversation, scope, authorized context, metadata context, model config and write scope (`:162-480`).

This is a solid boundary. The main residual risk is that a single shared key impersonates any user if leaked (SEC-08), and no request signing/replay protection exists.

## Retrieval scope

`_authz_scope()` derives tiers from the live capability: employee → `["public"]`; developer → `["public","site","restricted"]` with all actual roles (`api.py:193-210`; V). This is Frappe-derived, not caller-selected. It is coarse: any developer sees the whole site corpus; restricted docs match any role. It is explicitly not permission parity (U5).

## ERPNext business reads

`erpnext_read.py` is the authorization enforcement point:

- subject is `frappe.session.user`; no identity parameter; subject keys rejected (`:178-231`, `:344-373`);
- strict operation (`document`/`list`), DocType allowlist, name regex, explicit non-wildcard field projection, bounded flat filters, limit 1–100 (`:234-341`);
- `document`: `frappe.get_doc`, `check_permission("read")`, `apply_fieldlevel_read_permissions`, project only requested fields (`:413-433`);
- `list`: `frappe.get_list` with fields/filters/limit, no ignore_permissions (`:394-410`);
- one metadata-only audit event per read; audit failure denies the read (`:444-469`, `:489-550`);
- not-found and permission-denied collapse to one caller-visible denial (`:635-641`).

One code-level question remains: the document path explicitly calls `apply_fieldlevel_read_permissions`, while the list path relies on `frappe.get_list` to do so; that behavior is not visible in this adapter and must be verified live. This matches the target read boundary. Limitations recorded by the project: adapter-level `permlevel` enforcement is not live-proven, forged-site/oversized-list are offline-only, and non-strict User Permission means "cannot widen" rather than "always narrows" (`ARCHITECTURE.md:719`). Those are honest and bounded.

## DocType metadata

`doctype_meta.py` enforces, in order: capability (`developer`), existence, `istable`/`issingle` exclusion, administrator policy (`all`/`allowlist`, fail-closed), and a five-field projection (`fieldname`, `fieldtype`, `label`, `reqd`, `read_only`) within bounds (`doctype_meta.py:1-40`, `:430-520`; V). It audits one event per resolution and fails closed on audit failure. `all` mode exposes structural information from every eligible DocType; the code and docs say it is a development posture (`SECURITY.md:173-186`).

## Conversations

`conversations.py` owns `NexMate Conversation` records bound to user + site, with bounded turns, a lock for append and owner-checked read/reset (`conversations.py:33-200`). `api.ask()` reads the owned transcript, pre-appends the user turn, commits immediately, and forwards a bounded tail (`api.py:897-910`). The assistant turn is appended only after a validated final response (`api.py:986-992`). This is the right ownership model; the remaining gaps are permission-change reauthorization, real-browser restore/streaming parity, and retention semantics (documented).

## Audit and Debug

`audit.py` appends `NexMate Audit Entry` records with correlation, request id, action, actor, site, target, outcome, redacted details, approval snapshot and result fields (`audit.py:230-330`). The normalized path fails closed; the legacy path marks `audit_pending` in explicit dev fallback (`proposals.py:335-385`). `query_audit` filters by actor/site (`audit.query_by_correlation`), and `get_debug_view` is policy-filtered (`debug.py`). Retention, access and redaction guarantees remain U7.

## Findings

| ID | Finding | Evidence | Severity |
|---|---|---|---|
| CP-01 | Legacy M5 code methods lack a developer-role gate and are GET-able | `api.py:1240-1452` | Critical (SEC-01) |
| CP-02 | Conversation reads require inference config (`_gateway_context`) even when only history is needed | `api.py:715-750` | Low (availability coupling) |
| CP-03 | `execute_proposal` permission recheck passes `doc.name` as `ptype` | `proposals.py:959-972` | Critical/unknown (SEC-01) |
| CP-04 | Shared service key permits impersonation if leaked | `service/auth.py:405-439` | Medium (SEC-08) |
| CP-05 | No rate limiting or per-user budget | `service/main.py` | Medium (SEC-09) |
| CP-06 | Page/DocType context is not implemented | `ARCHITECTURE.md` R11 | Deferred |
| CP-07 | Permission-change reauthorization of history is not proven | `ARCHITECTURE.md` R12/G3 | Open |
| CP-08 | Audit retention/access/redaction policy unresolved | U7 | Open |

## Recommendations

1. Retire or gate the legacy code methods (SEC-01); fix the malformed permission call as part of that work.
2. Decouple conversation history reads from inference configuration; history should work when inference is down.
3. Add request signing/rotation and per-user rate limits.
4. Keep the read/metadata boundaries as-is; do not widen the DocType allowlist without a reviewed change.
5. Add a permission-change reauthorization test to the live suite before claiming R12.

## Evidence limits

- No Frappe Bench, MariaDB or live session was available; all claims are source inspection.
- The 2026-09-27 and 2026-11-29 live results are reported evidence, not reruns.
- Frappe version behavior (e.g., `has_permission` signature, `get_doc(check_permission=...)`) is taken from source/docs and must be revalidated on the target v16 patch level.
