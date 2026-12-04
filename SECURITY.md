# SECURITY.md — Guardrails (always in effect)

> **Reporting a vulnerability.** Do not open a public issue. Use this
> repository's GitHub private security advisory
> (`Security` → `Advisories` → `Report a vulnerability`). Include the affected
> version/commit, reproduction, impact and any sanitized evidence. Never send
> credentials, `.env` contents, private company data or production URLs.


Standing policy for NexMate, regardless of phase; convenience does not
supersede it. `ARCHITECTURE.md` is the canonical current/target HLD and
`DECISIONS.md` is the sole approval/ADR ledger. Historical Phase 1–8
acceptance is not production readiness. The 2026-09-17 acceptance is of
production direction, not implementation choices, production writes or
private-data cloud consent.

## Policy versus current enforcement

The requirements here do not certify current enforcement. The current
browser-facing FastAPI accepts caller-selected mode/session identifiers
(`service/main.py:198`); employee routing guards are not authenticated
roles and do not cover legacy/direct tools. Shared upstream ERPNext
credentials do not establish the incoming user's permissions. Source-type
tags are not ACLs, and localhost/CORS settings are not authentication.
The inference-side RAM proposal/audit path was deleted by Gate B; the current
write proposals are Frappe-owned records with a fail-closed correlated audit
ledger on the normalized path. Provider calls now enforce a per-connection
consent selection at the single egress boundary; a cloud connection defaults
to every data class off, and the server-default cloud provider has no
implicit grant. These are enforced controls, not policy exceptions; the
remaining limits are recorded below.

The code-edit rules below describe the product tool. Documentation-only
reconciliation does not invoke that tool or authorize repository commits;
follow explicit file ownership, preserve existing changes, and never
commit this documentation work without the user's request. Product
clean-tree, confirmed per-edit atomic-commit safeguards remain unchanged.

## Live code read/edit agent (standalone preview) — non-negotiable guardrails

Since 2026-12-04 the Desk-facing M5 code-edit API is removed: the Frappe app
exposes no create/approve/execute code-edit method and no executor branch.
These rules govern the standalone preview's `tools/edit.py` flow only. Desk
chat retains no code edit, commit or execution path.

This tool operates on the user's actual project source code. These rules
apply from the moment this tool exists, with no exceptions and no "just
this once":

- **Project-root scoping.** Every file operation must resolve to a path
  inside this project's root (the one project this system is currently
  scoped to — see `ARCHITECTURE.md`'s "Scope: single project for now").
  Reject — don't sanitize, don't "helpfully" redirect — any path that
  resolves outside it, including via `..` traversal or symlinks.
- **Read/search/explain tools are always-on, no confirmation needed.**
  Reading a file, searching code, or explaining an error is safe and
  should not require the user to approve every lookup — that would make
  the tool annoying to the point of being unused.
- **Write tools require a clean git tree before they run.** If the
  workspace's git status isn't clean, refuse the edit and tell the user to
  commit or stash first. This is not optional — it's what makes every
  subsequent edit revertible.
- **Every edit is its own confirmed, atomic commit.** Show the user the
  diff before applying it. Get explicit confirmation. Apply it, then commit
  it with a clear message. Never batch multiple file edits into one
  unreviewed commit.
- **No edits to files outside version control**, and no edits to
  git-ignored files (build artifacts, `.env`, credentials, `node_modules`,
  etc.) — if a requested edit targets one, say so and ask how the user
  wants to handle it rather than silently proceeding or silently skipping.
- **This tool never touches live ERPNext data** — no document
  creates/updates/deletes via the ERPNext API. That's a separate,
  Phase 8 capability with its own, stricter guardrails. Code
  editing and data editing are different risk profiles and must stay
  architecturally separate — not the same tool with different arguments.

## Standing operational constraints

- **Separate read and write authority.** The ERPNext read client stays
  read-only. Business writes are **draft-only and Frappe-side**: the site
  policy (`NexMate Settings` plus allowlists) and the site-config staging
  gate decide eligibility, and the session-authenticated normalized proposal
  lifecycle is the only creation/decision/execution path. The legacy
  inference `/tools/erpnext_write/*` routes and the RAM executor — including
  the old `ERPNEXT_WRITE_ENABLED` switch — were removed by Gate B. Delete is
  deliberately unimplemented. Every write requires explicit human approval;
  multi-step work means individually approved actions, never silent chaining.
  Gate B did not enable writes or execute any business transaction.
- **Staging before production.** No production writes without a separate,
  explicit approval recorded in `DECISIONS.md`, including the intended
  environment. Release approval, an environment label, historical staging
  success or the accepted HLD direction grants no such authorization.
- **Local development exposure.** FastAPI must bind to localhost, not
  `0.0.0.0`, unless cross-network access is explicitly required and the
  exposure documented. This is a containment rule, not authentication.
- **Least privilege.** No tool receives broader access for a possible
  future feature. Read/search/explain needs no per-call confirmation, but
  that does not exempt it from authenticated authorization or locality.

## Target identity, context and knowledge enforcement — not delivered

- Browser requests use authenticated Frappe methods only; inference is
  private and validates caller/site binding. Frappe is the control/state
  authority, not merely a transport proxy. Identity propagation and service
  authentication protocols remain unresolved.
- Frappe derives allowed tools, documents/fields and corpus scope from the
  authenticated user before context retrieval or execution, including
  legacy/direct entry points. Client mode, session ID, page route, DocType,
  document name and LLM classifications never establish authority.
- Validate browser page hints and minimize document data. Bind persistent
  conversations and proposals to owner/site; authorize history, subsequent
  turns and realtime delivery, including after permission changes.
  Inference receives only bounded authorized context, not workflow authority.
- Isolate each site's private knowledge/search and enforce intra-site user
  ACLs independently. Denied content must not enter retrieval candidates
  or model context; filtering an answer afterward is insufficient. Apply
  this to company documents, code and resolved issues as well as ERP data.
  Index lifecycle, lexical caches and rebuilds must preserve those bounds.
- Physical per-site versus shared service/index isolation, public-index
  sharing, ACL representation and site-to-repository binding remain open.
  Site isolation does not approve shared multi-workspace routing.

## Delivered boundary: Frappe-authorized ERPNext business reads (2026-09-27)

Authenticated user ERPNext business-data reads (`document`, `list`) are
authorized inside the Frappe request process against `frappe.session.user`
using native permission-aware ORM. The adapter exposes no identity parameter,
rejects a request that carries one, uses only permission-aware APIs, applies
field-level read permissions before serialization, returns only an explicit
field projection, emits exactly one metadata-only `erpnext_read` audit event
per read, and **denies the read if the audit write fails**. Not-found and
permission-denied produce one caller-indistinguishable outcome. Inference may
request a read but cannot authorize or execute one.

**This is evidence-bounded, not a certification.** It was implemented and
verified, and live verification was performed on 2026-09-27 on test Bench site
`frontend` (Frappe 16.31.0 / ERPNext 16.33.0) under explicit project-owner
approval: the two-user authorization matrix passed for role authorization,
User Permission, `if_owner` and DocShare; the audit DocType migration exited 0
with all four NexMate DocTypes persisting and no orphan deletion; not-found
and permission-denied produced byte-identical caller output; and an authorized
read with the ERPNEXT credential absent still returned correct user-scoped
rows. Evidence remains bounded. **Still not obtained:** adapter-level
field-level `permlevel` enforcement (L-7), and forged-`site` and
oversized-list rejection, which are offline-verified only. Non-strict User
Permission on the test site also means NexMate can narrow but does not always
strictly narrow, so the guarantee is "cannot widen". It did not cover
DocType metadata (later served in-process under capability and policy on
2026-09-29), knowledge-corpus retrieval ACL, multi-site routing (U1) or the
write path. At the time the shared credential was retained for the version
lookup, the schema read, the write path and the deprecated legacy
`/tools/erpnext/*` routes; the schema read and write path subsequently moved
to Frappe, leaving the read-only version lookup for preview/direct calls. Mode is
not ERPNext authorization. Nothing here grants production-write approval or
cloud consent, and M7's release **NOT READY**, production-write
**DENIED/PENDING** and cloud/private-data consent **NO GRANT** decisions are
unchanged.

## Delivered change: configurable Developer metadata policy (2026-09-29)

Developer DocType metadata is served in-process by Frappe (`frappe.get_meta()`)
under the live session user's capability first, then DocType existence, then the
immutable `istable`/`issingle` exclusions, then the site's
administrator-controlled metadata access policy (`NexMate Settings`,
`all | allowlist`). Only System Manager may change the policy; Developer
capability confers no configuration authority. An absent, unset, invalid,
unreadable, or empty-allowlist policy **denies** rather than permits — it never
defaults to the permissive mode. The projection is exactly `fieldname`,
`fieldtype`, `label`, `reqd`, `read_only`, bounded and refused rather than
truncated, with one metadata-only `doctype_schema` audit event per resolution
that fails closed when the audit write is not confirmed durable.

The three legacy `/tools/erpnext/*` routes are removed, and a request without a
complete valid gateway envelope is refused if it carries an authorized-context
field, an authorization scope, or a conversation block. The shared credential is
now retained only for the read-only version lookup on preview/direct calls; no shared ERPNext
credential is used on the Frappe-attributed business-read, metadata or write
path (writes use the Frappe session and native ORM).

**Limits stated plainly.** `all` policy mode exposes structural information from
every eligible DocType, including custom applications installed on the site; it
is a development/testing posture and is not automatically appropriate for
production. The metadata field bound is administrator-configurable and is
bounded by a **default of 300 fields**, an **immutable service ceiling of
500 fields** and an **immutable byte ceiling of 131072**; the effective
bound is `min(administrator value, immutable ceiling)`, so an
administrator can narrow operational volume but never raise it past the
ceiling. At the default every DocType observed live on the test site is
served, the widest being Sales Invoice at 233 fields, and the ceiling
admits a larger custom schema with no code change. The pre-existing business-read
audit path does not inspect a returned pending audit result; only the new
metadata path fails closed on it. None of this grants production-write approval
or cloud consent.

## Local-default data and all-call egress policy

Company documents, source code, configuration, resolved issues and live ERP
results remain embedded and served locally unless specific cloud disclosure
is explicitly approved and recorded in `DECISIONS.md`. Public-provider
configuration alone is not consent once any private content enters a call.

The enforced policy is deny-by-default across **all** provider calls, not
only final RAG answers. Classify and minimize user prompts, conversation
history, NLU/classification and condensation inputs, retrieved documents,
code/diffs/resolutions, tool results, embeddings, telemetry and Debug data.
Derived summaries and vectors do not automatically become public. Policy
must identify permitted data classes, recipients/providers and purpose,
check locality and revocation before sending, and refuse rather than
silently switch providers. No remote embeddings are enabled by this policy.

**Per-connection cloud data consent (owner-approved 2026-12-04).** A cloud
provider connection has a master switch and four independent class switches:
prompt text, conversation history, company documents/code, and live ERP
results. Every switch defaults off. The provider credential is not consent;
saving a connection with the master switch off is allowed, but inference
refuses a cloud call until the master and the needed class are enabled. Local
providers (Ollama, LM Studio) require no cloud consent. A grant applies only
to its own provider, only to the selected classes and only to the current
request; revocation applies to the next call, while an in-flight call is not
retroactively blocked. Provider A's grant never authorizes provider B. The
server-default cloud provider has no implicit grant; local remains the
default. Secrets, credentials and transport headers are excluded regardless
of any content switch.

Secrets, credentials and API keys are excluded from prompts, retrieval,
telemetry and Debug regardless of normal content consent; credentials used
for transport authentication are not model context. Retention, redaction,
cloud-policy representation and enforcement contracts require separate
review. Existing local/cloud configuration and corpus history are not proof
of consent or enforcement.

## Target durable proposals, execution and audit — not delivered

- Frappe owns durable, actor/site-bound proposal and approval state. Present
  the exact immutable payload/diff and intended target before approval;
  changed payloads require new confirmation. Enforce ownership, expiry,
  rejection and permission recheck at execution, not just at proposal time.
- Define restart recovery, concurrent approval/execution, idempotency,
  retries and uncertain-outcome reconciliation before production use. Do
  not blindly repeat a write whose outcome is unknown. Select the state
  machine and persistence guarantees through a future reviewed change.
- Keep privileged code/Git execution separate from business writes and
  inference. Executor placement and repository credentials/binding remain
  unresolved; existing root-scoping, tracked-file, clean-tree and confirmed
  atomic-commit requirements remain mandatory for that tool.
- Correlate AI requests, tool calls, permitted retrieval provenance,
  proposals, approvals/rejections/expiry, executions, failures and security
  events with authenticated actor/site and request/action identifiers.
  Evidence must account for failed and denied actions and audit-persistence
  failures, not only successful post-write appends.
- Minimize/redact audit content and enforce access and retention policy.
  Complete lifecycle audit does not mean retaining every prompt or raw
  result. Debug is separately role/policy-filtered: documents/fields used,
  permitted retrieval/raw results and generated queries only where they
  actually exist and disclosure is authorized. This adds no SQL tool.

`EVALUATION.md` defines future negative and failure-path proof obligations.
No target requirement here certifies current enforcement or authorizes a
runtime/security migration in this documentation-only change. The
per-connection consent selection is a user authorization for that connection,
not an organizational approval to use a provider, and it does not authorize
production writes, a shared multi-tenant topology, remote embeddings or a
server-default cloud grant.

## Live write-lifecycle evidence (2026-11-29, disposable site)

The durable proposal path was exercised on a dedicated disposable Frappe
16.31.0 / ERPNext 16.33.0 site: 11/11 live lifecycle tests (owner/site and
wrong-site binding, role and read-denied/write-allowed and permlevel denial,
audit-failure rollback, post-write rollback, idempotent replay, two-thread
one-winner, target-lock serialization, uncertain reconciliation, audit
append-only) and 22/22 HTTP boundary checks (CSRF, GET refusal, cross-user
denial, approve/replay/reject). The read-only proposal card rendered in real
Desk. This is **disposable-site evidence**, not production approval: no
production/staging site was migrated, production writes remain
**DENIED/PENDING**, and realtime delivery, NLU quality and multi-process
concurrency remain unverified. See the archived change's verification notes
and `progress/CURRENT.md`.

## Dependency hygiene

- Pin versions in `requirements.txt`.
- Don't install packages outside what `ARCHITECTURE.md`'s locked stack (and
  its per-phase additions) specifies without flagging the addition.
- Never trigger an `ollama pull` (generation model download) without
  confirming the model name and size with the user first — this is now
  hard-enforced by `opencode.json`'s permission settings, not just an
  instruction. The embedding model is exempt from this — it's small and
  safe to auto-download. See `AGENTS.md`'s "Model downloads" section.
