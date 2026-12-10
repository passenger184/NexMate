# DECISIONS.md — Architecture Decision Log

Append new decisions here using the format below. Never rewrite history —
if a decision changes, add a new entry that supersedes the old one and note
that. This is the single canonical decision ledger; `ARCHITECTURE.md`
owns the HLD, `SECURITY.md` owns standing policy, and `progress/` records
dated evidence rather than approval.

Historical bodies retain their original wording and phase numbering. The
accepted sequence is 1 public RAG, 2 code tools, 3 company knowledge,
4 memory, 5 ERPNext reads, 6 orchestration, 7 employee mode, 8 ERPNext
writes (`ROADMAP.md`). Earlier references to Phase 7 writes are historical.
The 2026-09-17 direction entry below qualifies older single-store,
provider-switching and deployment assumptions for the production target;
it does not retroactively rewrite their decisions.

## Format

```
## [YYYY-MM-DD] Short decision title
**Decision:** what was decided
**Context:** why this came up
**Alternatives considered:** what else was on the table
**Consequences:** what this locks in or rules out
```

## Existing decisions (established before build start)

## Chroma as the vector store
**Decision:** Use Chroma (local, persistent client) for vector storage.
**Context:** Needed a free, local, zero-hosting-cost vector DB for solo
development.
**Alternatives considered:** FAISS (lighter but less LlamaIndex ergonomics),
hosted options (Pinecone/Weaviate/Qdrant — introduces cost and an account).
**Consequences:** Migration to a hosted DB later is a re-index, not a
rewrite, if this is outgrown.

## Local embeddings via sentence-transformers
**Decision:** Use `BAAI/bge-small-en-v1.5` (fallback `all-MiniLM-L6-v2`) run
locally, not a paid embeddings API.
**Context:** Anthropic has no embeddings API; wanted zero cost and no extra
vendor account during validation.
**Alternatives considered:** OpenAI `text-embedding-3-small` (cheap, higher
quality, but a paid dependency).
**Consequences:** Slightly lower embedding quality than a hosted model;
acceptable for docs retrieval, revisit if quality proves insufficient.

## [SUPERSEDED] Ollama-only for local LLM generation (Phase 1)
**Decision:** Use Ollama running `llama3.1:8b` for answer generation during
Phase 1, not the Claude API.
**Status:** Superseded by the entry below — user wants provider choice, not
a fixed default.

## Provider-agnostic generation via litellm
**Decision:** Generation calls go through `litellm`, configured by
`GENERATION_PROVIDER`/`GENERATION_MODEL` env vars. Default is local Ollama
(`ollama/llama3.1:8b`, already installed on the user's Windows host), but
switching to Anthropic, OpenAI, or a different local model is a `.env` edit,
never a code change.
**Context:** User wants to choose cloud vs. local generation and switch
models freely without redoing the integration each time. User already has
Ollama running on Windows, not WSL — WSL reaches it over the network rather
than running a second local instance.
**Alternatives considered:** Hardcoding one provider (simpler, but exactly
what the user asked to avoid); writing a custom provider-abstraction layer
instead of using `litellm` (more control, but reinventing a well-maintained
open-source library for no real benefit here).
**Consequences:** One extra dependency (`litellm`); `rag/generator.py`
should have exactly one call site that reads the provider config — no
provider-specific logic anywhere else in the codebase.

## Embedded-in-ERPNext UI, not standalone
**Decision:** Build the assistant as a Frappe app with a sidebar/desk panel
inside ERPNext, not a separate standalone application.
**Context:** The assistant should feel present in the tool the user already
works in daily.
**Alternatives considered:** Standalone app queried alongside ERPNext.
**Consequences:** UI work depends on Frappe's own frontend framework and
app conventions rather than a general web stack.

## [SUPERSEDED] One shared, workspace-aware service instead of one service per project
**Status:** Superseded by the entry below — user chose to defer
multi-workspace support entirely until the single-project system is mature.
Original reasoning kept in `docs/FUTURE_MULTI_WORKSPACE.md` for when this
is revisited.

## Single-project scope, multi-workspace support deferred
**Decision:** Build and operate this as a single-project system — one
project root, one Chroma store, one service instance, no workspace
registry or `workspace_id` concept anywhere in the current codebase.
**Context:** User runs multiple local projects and eventually wants
multi-project support, but chose to defer it until the single-project
system (RAG, live code editing, company knowledge) is mature and proven,
rather than adding workspace-routing complexity now.
**Alternatives considered:** Building workspace-awareness now (see the
superseded decision above) so it wouldn't need retrofitting later.
**Consequences:** Simpler current codebase. When multi-workspace support
is eventually built, `docs/FUTURE_MULTI_WORKSPACE.md` has the design
already worked out — this is a deferred addition, not an unconsidered one.

## Live code read/edit agent brought forward to Phase 2, gated by git
**Decision:** Build a live code read/search/explain/edit tool earlier than
originally planned (was bundled into the last, most-guarded phase), scoped
to this project's root, with edits gated behind a clean git tree and
per-edit confirmation.
**Context:** User wants full read+edit capability now, not deferred behind
company-knowledge and orchestrator phases.
**Alternatives considered:** Keep it as the last phase per the original
plan (safer sequencing, but doesn't meet what the user actually wants);
build it with no git/confirmation gating (faster, but no undo path if the
agent makes a bad edit).
**Consequences:** This tool is explicitly scoped to source code only — it
never writes to live ERPNext data. That capability (Phase 7) stays later
and separately guarded, since a bad code edit is a `git revert` and a bad
live data write generally is not.

## Single vector store with metadata tags, not parallel knowledge bases
**Decision:** Public docs, company docs, and code all live in one Chroma
store, distinguished by a `source_type` metadata field, filtered at query
time.
**Context:** The original design sketch showed separate "public" and
"company" knowledge systems.
**Alternatives considered:** Two fully separate vector stores/pipelines.
**Consequences:** Simpler to build and keep in sync; mode-based filtering
(developer vs. employee, later) becomes a metadata filter, not a system
swap.

## Restored historical ADRs — provenance recorded 2026-09-17

The following four entries are restored verbatim from
`c2e500443ccc89823894fa015895092c7db4d64a:DECISIONS.md` (lines 81–164).
The removal was verified in
`a576c7b25684b478dec5cd46f9dd1cdf7bd9868a`'s `DECISIONS.md` diff.
Original dates and bodies below are historical records, not fresh approval,
current measurements or cloud-data consent. Later entries remain intact.

Restoration annotations (not part of the original bodies):
- Crawl source: historical discovery and page counts, not a new network or
  licensing verification. The original Phase 1 repo-source preference was
  superseded by this crawl decision; no new crawl is authorized here.
- Hybrid chunking: preserves the within-section overlap trade-off, not an
  assertion of overlap across every heading boundary.
- Ollama URL mapping: still explicit at `rag/generator.py:218`; the current
  Ollama model prefix is `ollama_chat` (`rag/generator.py:199`). Restoring
  provider configuration history grants no permission to export private data.
- Hybrid retrieval: the original “can never drift” consequence is not a
  current guarantee. `rag/keyword_index.py:209` caches a lazy process-local
  snapshot without automatic collection-change invalidation. The Phase 3
  ADR below subsequently extends corpus mixing and rare-term confidence
  rules; it supersedes the earlier gate description where they differ.
  Historical counts are dated, and identifier repair is not semantic proof.

## [2026-08-23] Doc corpus sourced by crawling docs.frappe.io
**Decision:** Ingest public docs by crawling `https://docs.frappe.io/erpnext`
and `https://docs.frappe.io/framework` (sitemap.xml-driven), storing raw
markdown locally before chunking.
**Context:** The spec's preferred git-repo doc source no longer exists —
Frappe moved both doc sites into its wiki platform around 2021 (verified:
no docs dirs on `frappe/erpnext@version-15`, `frappe/frappe` branches;
`github.com/frappe/docs` 404s). The wiki serves each page as clean markdown
with YAML front-matter (`title`, `space`, `url`, `updated`) under
CC-BY-SA 3.0. Sitemap lists ~6.7k URLs total; current-version ERPNext manual
is ~2.7k pages, Framework ~650.
**Alternatives considered:** Legacy `frappe/erpnext_documentation` repo
(archived 2021, stale snapshot — rejected as outdated); scraping rendered
HTML from docs.erpnext.com (messier than the wiki's native markdown).
**Consequences:** Ingestion depends on the live site being reachable;
a polite rate-limited crawler with local caching of fetched pages is part
of the pipeline. Versioned subtrees (`/erpnext/v13|v14|v15/...`) exist and
can be added later for version-awareness.

## [2026-08-23] Hybrid chunking: MarkdownNodeParser + SentenceSplitter
**Decision:** Chunk in two stages — split markdown by heading structure
with LlamaIndex `MarkdownNodeParser`, then re-split any oversized section
with `SentenceSplitter(chunk_size≈400 tokens, chunk_overlap=50)` — and tag
every node with document title, section header-path, source URL, and
`source_type: public_doc`.
**Context:** Spec requires heading-based sections AND ~300–500 token chunks
with ~50-token overlap. `MarkdownNodeParser` alone enforces no size cap and
zero overlap (long Frappe tutorial pages would become single unusable
chunks); `SentenceSplitter` alone would ignore headings. Neither tool does
both. Also: parser splits correctly around code fences, which Frappe docs
are full of.
**Alternatives considered:** Pure `MarkdownNodeParser` (violates size
target); pure fixed-window splitting (violates heading requirement);
hand-rolled regex parser (reinvents tested library behavior).
**Consequences:** Overlap occurs within oversized sections rather than
across heading boundaries — accepted trade-off. Chroma metadata must stay
scalar (str/int/float/bool) or ingestion will raise.

## [2026-08-23] OLLAMA_BASE_URL mapped explicitly to litellm api_base
**Decision:** `.env` keeps `OLLAMA_BASE_URL` (as documented throughout this
repo); `rag/generator.py` reads it itself and passes it as litellm's explicit
`api_base=` argument at the single completion call site.
**Context:** litellm natively auto-reads an env var named
`OLLAMA_API_BASE`, not `OLLAMA_BASE_URL` — silently assuming our variable
name would make provider config appear broken when Ollama is remote
(the normal case here: Windows-hosted, reached over network).
**Alternatives considered:** Renaming the repo-wide variable to
`OLLAMA_API_BASE` for native pickup (would contradict DEVELOPMENT.md /
ARCHITECTURE.md / .env.example documentation).
**Consequences:** One explicit mapping line in `generator.py`; if that file
is ever refactored, the mapping must survive or remote Ollama breaks.

## [2026-08-24] Hybrid BM25+vector retrieval, recalibrated confidence gates
**Decision:** Fuse an in-house Okapi BM25 index (`rag/keyword_index.py`, built
lazily from the same Chroma collection) with cosine retrieval via Reciprocal
Rank Fusion (keyword weight 1.5 vs vector 1.0). A document may take a second
top-k slot only when another of its chunks has near-equal lexical evidence
(>=0.9 of the page's best BM25). Confidence gates now combine signals:
"high" = strong cosine OR solid cosine rescued by IDF-weighted query-term
coverage; "no_match" = coverage veto OR a query token absent from the whole
corpus (unless cosine clears the high bar). The generator gained a
deterministic check that every backticked identifier exists in the retrieved
context, with one corrective escalation.
**Context:** The 2026-08-24 verification run showed pure-vector retrieval (a)
burying exact-term pages (bench commands for Q12 sat outside top-8), (b) the
max-cosine gate refusing questions whose correct page was already in the
candidate pool (Q5/Q6/Q15 at 0.788-0.797 vs the 0.80 bar), and (c) the
0.72-0.80 cosine band unable to separate keyword-overlap negatives
(`frappe.auto_sync_with_jupiter` at 0.764) from hard positives (Q3 at 0.766).
**Alternatives considered:** `rank-bm25` package (rejected: adds a dependency
outside the locked stack for ~80 lines of fully specified math);
title/section-heading score boost (tried and REVERTED same day: pages titled
with generic query words swept the rankings and the target section sank
further); raising k (does nothing for intra-document section selection or
gating); purely prompt-side anti-fabrication rules (insufficient alone - a
7B model leaks identifiers without a deterministic net).
**Consequences:** Tokenizer suffix-folding (-s/-ing/-ed/final-e) applies
identically to queries and corpus, trading stemming precision for recall;
the BM25 index can never drift from the vector store since Chroma is its
source of truth; corpus is now 7,410 chunks (one stale /erpnext/v13/ page
purged, five collateral chunks repaired); `config.is_excluded_doc_path()`
replaces naive substring matching in BOTH crawler and loader (the old
substring also excluded legitimate /erpnext/v...aluation-style slugs).

## [2026-08-24] Phase 3: project corpus mixing + code chunking
**Decision:** Ingest this repo's own source (.py via stdlib-ast
function/class-boundary splitting) and markdown (heading-split) into the ONE
existing Chroma collection tagged `our_code`/`company_doc`; at query time,
vector retrieval runs as TWO pools (public vs project) fused with RRF under
a modest company boost (`FUSION_COMPANY_BOOST=1.25`); generator passages
carry explicit labels ("project code"/"project docs"/"framework docs").
**Context:** PHASE_3_SPEC requires company answers to win when both corpora
cover a question, without letting 325 project chunks get swamped by (or
swamp) 7,410 public chunks. Spec explicitly prefers simple boundary
chunking before any tree-sitter adoption.
**Alternatives considered:** single undifferentiated pool (scoring would be
dominated by whichever corpus is larger); separate collections (violates
the one-store ADR); tree-sitter (deferred until simple chunking proves
inadequate per spec).
**Consequences:** idempotent re-ingest deletes+reinserts only project
chunks (public index untouched); module preambles merge into the first
symbol chunk after standalone-docstring chunks lost per-document dedupe to
real code (found live, P1); indexing our own journals means past negative
probes exist in-corpus, so an ultra-rare-term guard
(`CONFIDENCE_RARE_TERM_DF_MAX=4`) now blocks the coverage RESCUE — such
questions decline honestly instead of answering high.

## [2026-08-24] Phase 8: writes enabled for the staging instance only
**Decision:** ERPNEXT_WRITE_ENABLED=true with ERPNEXT_ENV_LABEL=staging,
scoped to http://localhost:8081 — a development instance with no real
company data. Production writes remain OFF; pointing ERPNEXT_BASE_URL at
a production system requires an explicit approval decision recorded here
before that configuration stays on.
**Context:** Phase 8 needs live verification of guarded writes
(create/update) per ROADMAP; SECURITY.md forbids production writes until
explicitly approved.
**Consequences:** every applied write is audit-logged to
data/erpnext_writes.jsonl with env label + reason; delete is not
implemented anywhere in the toolchain; two clearly-labeled test Customers
exist on the staging instance as a result (deletable via its UI).

## [2026-09-17] Accepted production direction: authenticated Frappe control plane with private inference

**Status:** Accepted architectural DIRECTION only; implementation decisions
remain unresolved, runtime migration is pending, production readiness is
not established.

**Provenance:** The user's 2026-09-17 request to reconcile architecture and
production HLD, captured in the archived change's `proposal.md` and
`design.md` under
`openspec/changes/archive/2026-09-17-reconcile-architecture-and-production-hld/`,
and the explicit docs-only apply instruction to record
that direction without accepting unresolved implementation, production
writes or cloud consent. Earlier architect consultation endorsed direction,
not a particular deployment or protocol. No journal observation substitutes
for an approval decision.

**Decision:** Browser requests go through authenticated Frappe only. Frappe
owns identity, permission checks before retrieval/execution, persistent
conversations, proposals, approvals and the audit lifecycle. Heavy AI work
stays in separate private inference, without authoritative user/workflow
state; bounded model/index caches are compatible with that direction.
ERPNext/Frappe remains business-record authority. Private knowledge/search
is site-isolated and additionally constrained by intra-site user permissions.
Company/live data stays local by default; every provider call is subject
to explicit data-egress policy. Production writes are proposal/draft-first,
human-approved and reauthorized at execution. Code/Git execution remains a
separate privileged boundary. One application source serves ordinary Bench
and Docker; deployment packaging is not a second application.

**Context:** The current single-project implementation has browser-facing
FastAPI, caller-supplied mode/session identifiers, service-owned history,
process-local proposals and partial local audit evidence. Those mechanisms
are not an authenticated production control plane. The canonical HLD keeps
current implementation, approved target direction, unresolved decisions and
deferred capabilities separate from test and deployment evidence.

**Alternatives considered:** Treating a transparent proxy as authorization
(rejected: forwarding does not establish identity, permissions or state
ownership); treating historical phase acceptance as production readiness
(rejected); selecting shared tenancy or physical per-site deployments now
(not decided); forbidding all inference caches (unnecessary for removing
authoritative workflow state).

**Unresolved:** Physical per-site versus shared inference/index topology,
site-to-repository binding, public-index sharing, ingestion/index ownership,
privileged executor placement, service authentication and identity
propagation, tool/result and provider adapter contracts, ACL representation,
streaming/realtime transport and version negotiation, cloud-policy grants
and revocation, proposal state machine/concurrency/idempotency and uncertain
outcomes, audit durability/redaction/retention, app versioning and exact
Frappe compatibility matrix, monorepo-to-Bench packaging, operational
budgets, quality thresholds and permitted Debug disclosures. These require
separately reviewed decisions before their future acceptance gates pass.

**Consequences and supersession:** This direction supersedes any reading
of the early single-project/single-store or provider-config ADRs as the
production authorization/locality design. Their current implementation and
historical rationale remain recorded; source-type tags are not ACLs, and
provider configuration is not cloud-data consent. Today's direct Chroma and
local embedding code is not certified portable: adapter and compatible
index migration contracts are future work. Qdrant, pgvector, alternate
search/reranking, MCP and the separate Developer Workbench remain deferred
options, not selected dependencies. Site isolation does not approve a shared
multi-workspace registry. R01–R20 remain in the canonical HLD, with ordered
future gates in `ROADMAP.md` and proof methods in `EVALUATION.md`.

No runtime, provider configuration, deployment, model download, release or
production-write authorization follows from this ADR. The 2026-08-24
staging-only write decision and all `SECURITY.md` code-edit, confirmation,
root-scoping, least-privilege and local-default safeguards remain in force.
Any production-write approval and any specific private-data cloud consent
must be separately explicit and recorded here; this entry grants neither.

## [2026-09-17] U4 (partial): shared-secret service authentication for the Frappe-to-inference boundary

**Status:** Accepted for the service-to-service authentication mechanism
only. This resolves the authentication-transport subset of U4 (service
authentication and identity propagation). The remaining U4 scope —
tool/result contracts, provider conformance, streaming/realtime transport,
version negotiation — stays unresolved. This decision does NOT by itself
satisfy migration gate G2/M2: user authorization, permission enforcement
before retrieval/execution, and owned state remain future work.

**Provenance:** User decision of 2026-09-17 while planning the
`authenticated-frappe-control-plane` OpenSpec change (planning artifacts in
`openspec/changes/authenticated-frappe-control-plane/`). Planning
authorization only; no implementation, deployment or test execution is
approved by this entry.

**Decision:**
- Shared secret service credential, transmitted as the `X-NexMate-Key`
  HTTP header on requests from the Frappe control plane to the private
  FastAPI inference service.
- Secret configured through environment configuration on the inference
  side (`.env`) and site configuration on the Frappe side
  (`site_config.json`); never hardcoded, never sent to the browser, never
  present in boot data or client storage.
- Production configuration fails closed: requests with a missing or
  invalid credential are rejected, and an unconfigured secret rejects all
  requests rather than permitting unauthenticated access.
- The existing standalone `/ui` local development workflow is preserved
  only through an explicit development-only configuration flag, default
  off; there is no implicit authentication bypass in production.
- No mTLS and no signed-request infrastructure in this change; the
  mechanism is the shared-secret header alone.

**Alternatives considered:** mTLS (rejected for this change: certificate
infrastructure disproportionate to the first boundary increment);
per-request cryptographic signatures (rejected: added complexity without
a current threat need); forwarding Frappe session cookies to inference
(rejected: couples the private service to Frappe session semantics and
does not establish a service identity).

**Consequences:** Constant-time credential comparison; rotation is a
documented configuration change. The secret authenticates the control
plane, not the end user: user identity and site travel with the request
and are recorded by inference, but authorization decisions remain Frappe
responsibilities delivered by later approved work. The related unresolved
choices — developer-mode privilege mapping, session/state behavior in the
authenticated increment, and which direct tool operations remain available
— are pending user decisions recorded in the change's design.md, not
silently defaulted here.

## [2026-09-17] Authenticated boundary: resolved planning choices and conditional implementation approval

**Status:** Accepted bounded decisions; subsequent implementation approved
once planning is internally consistent and strictly validated. This entry
records planning, not implementation, test completion or deployment.

**Provenance:** The user's explicit 2026-09-17 instruction to update planning
only for `authenticated-frappe-control-plane`, restricted to existing change
files, this ledger and ROADMAP.md. The user resolved the four pending points,
required backend natural-language tool denial and identity/site validation,
and approved implementation after plan consistency and strict validation.
The present pass does not execute that implementation authorization.

**Decision:**
- Use server-managed `nexmate_developer_roles`, default `[]`; no broad
  System Manager default or implicit Administrator elevation. The actual
  authenticated Frappe user's roles determine persona; browser mode does
  not. Persona grants neither tool permissions nor corpus/session ownership.
- Preserve optional legacy `session_id` forwarding strictly as temporary
  continuity, not authentication, authorization, ownership or site isolation.
  Leave JSON storage unchanged here. Immediately after this bounded boundary
  is verified, require separately approved `frappe-owned-conversation-state`
  covering Frappe records, user ownership, site association, persistence,
  removal of caller-controlled ownership, JSON replacement and a migration/
  compatibility strategy. Its implementation is not included or approved here.
- Keep the gateway chat-only. No read/search/explain/file/code/Git/business
  tools, proposals, approvals or reset through it. Enforce an immutable
  empty tool allowance in backend code before execution, including natural
  language routing, troubleshooting, follow-ups, fallbacks and incidental
  ERPNext version reads. Disabling slash commands or relying on the model
  does not satisfy this decision. Existing cited RAG is not live file search
  and does not become ACL retrieval; no new private-corpus grants are made.
- Desk makes no direct inference calls, including reset, stale approval/
  rejection handlers and failures. Start-fresh is local transcript clearing
  plus a fresh local identifier, not server deletion or ownership. Preserve
  legacy endpoints only behind credentials or explicit development access,
  with existing confirmation/write/locality safeguards unchanged.
- Exact `/health` is unauthenticated minimal liveness, even with key unset
  or invalid. It exposes no sensitive diagnostics, configuration, user/site
  or business data and does not establish protected-service readiness.
- Retain server-only `X-NexMate-Key`, inference environment
  `NEXMATE_SERVICE_KEY` and Frappe site `nexmate_service_key`. Require a
  strong random credential and constant-time comparison. Exclude keys and
  transport headers from logs, telemetry, prompts, boot/client storage,
  bundles and error responses; do not relay browser headers or follow
  credential-bearing redirects. Frappe missing-key errors never use bypass.
- Protected production requests fail closed on missing/invalid credentials
  or unset/invalid configuration. Development exemption is explicit,
  default off and configuration-only, never request/origin/Host/forwarded/
  localhost heuristics. Invalid supplied credentials remain rejected in dev.
- Validate complete gateway user/site/mode/scope before history, retrieval,
  routing or execution. Require valid service authentication even when dev
  exemption is enabled; partial envelopes cannot downgrade to legacy calls.
  Bind site to one trusted server-configured expected site. Only validated
  metadata receives attributed telemetry; recording is not validation or
  per-user authorization. This remains single-project with no tenant/root
  registry, site-isolated index or selected physical tenancy topology.

**Implementation-level planning choices:** `NEXMATE_ENV` defaults to
`production`; only exact `development` together with
`NEXMATE_DEV_UNAUTHENTICATED=1` permits missing-header development requests.
A valid or unset configured key is allowed in that explicit development
case; a malformed configured key or supplied invalid credential is not.
Unknown environments or invalid flag values never enable exemption. The
planned strong-key representation is 64 hexadecimal characters generated
from at least 32 random bytes. Proposed `NEXMATE_FRAPPE_SITE` is the fixed
expected site, not a routing key. Bounded nonempty user/site strings reject
Guest, control characters and edge whitespace; design.md defines the full
truth table and envelope. These configuration/validation choices implement
the approved constraints, not a new topology or broad U4 selection.

**Context and alternatives:** Earlier drafts simultaneously recorded the
four decisions and left contradictory pending questions, universal health
denial and UI-only tool restrictions. Stateless gateway/session stripping,
broad administrator role defaults, authenticated health and tool proxying
are not selected. A single dev flag or traffic-derived exception would not
satisfy the production-default constraint. Telemetry-only identity and
model-only tool denial do not establish the requested boundary.

**Consequences and supersession:** This entry supersedes only the preceding
U4 entry's planning-only approval status, pending four choices, and literal
"all requests" denial insofar as it contradicts minimal public health and
the explicit dual-opt-in development exception. Historical ADR text remains
unchanged. No mTLS or signing is introduced. Remaining U4 tool/result and
provider contracts, version negotiation and streaming/realtime remain
unresolved, as do other affected HLD gates. Legacy JSON and non-ACL retrieval
remain explicit limitations; this increment does not complete G2/M2 or
establish safe multi-user deployment. No release, production-write approval,
private-data cloud consent, live test/model call or successor implementation
is authorized by this planning entry. Stop and ask if an additional
substantive user choice is discovered before dependent implementation.

## [2026-09-18] frappe-owned-conversation-state: implementation findings
**Decision:** Frappe-owned `NexMate Conversation` records (owner+site, child turns) replace the deleted JSON session store; gateway `ask()` pre-appends the user turn with an explicit commit before the upstream call; inference validates envelope consistency only and persists nothing; legacy session paths fail explicitly.
**Context:** Live Bench verification exposed two facts the plan did not foresee: (1) Frappe rolls back errored requests, so the designed orphan-turn discipline required an explicit pre-append commit; (2) stock Frappe only syncs DocType JSONs from inside module directories and requires controller stubs plus an `app_description` hook, so the app carries a real Desk-module subpackage (container-only shims documented separately for the pre-existing layout gaps).
**Alternatives considered:** Accepting rollback (loses the documented orphan-turn guarantee); soft-close instead of delete-by-owner (deferred — no retention policy gives "closed" meaning); bulk-importing JSON sessions (rejected — fabricates ownership).
**Consequences:** Trust boundary from the review stands (Frappe authoritative; inference never authorizes ownership; privileged roles cannot bypass API owner checks; concurrent appends serialize under row locks with loud conflicts). `ARCHITECTURE.md` still describes the JSON store — left for a separate HLD reconciliation. No production readiness, ACL retrieval, streaming, or successor work is authorized by this entry.

## [2026-09-27] U5 frappe-native-authorized-erpnext-reads: architecture decision

**Decision:** All user-facing ERPNext business-data reads execute inside the
authenticated Frappe request process using Frappe's native permission-aware
ORM. The sole authorization subject is `frappe.session.user`. The separate
FastAPI inference service no longer queries ERPNext for those reads and no
longer holds the shared ERPNext credential for that purpose. Inference may
*request* a read but cannot authorize or execute one. Effective access is
`Frappe authorized ∩ NexMate allowed`; NexMate may narrow, never widen. Mode
(`developer`/`employee`) is unchanged and is explicitly **not** ERPNext
authorization — both modes read through the same boundary as the same user.
Schema/metadata access is outside this decision and stays on the retained
legacy client under its existing per-mode policy. Multi-site routing is
explicitly deferred to U1.

**Why this shape, given the ContextVar boundary:** `frappe.session.user` is
held in a `ContextVar` and is genuinely unbound outside a Frappe request.
Neither per-user credentials nor an externally recreated capability envelope
can carry or verify that identity across a process boundary, so both leave the
authorization subject asserted rather than derived.

**Alternatives rejected:**
- *Model B — per-user ERPNext API credentials.* Expands secret distribution
  from one integration account to one per human user, still executes reads
  outside the Frappe request process, and still requires inference to trust an
  asserted subject. It also has no available credential store in the target
  environment (no readable API-key DocType in Frappe 16.31.0).
- *Model C — externally recreated capability/permission envelopes.* Requires
  re-implementing Frappe's permission semantics outside Frappe, where six
  concrete footguns were identified (`Query` defaults `ignore_permissions=True`;
  `get_all` sets it; `flags.ignore_permissions` voids document checks; the owner
  constraint and User Permissions are `if/elif` so they do not compose; shared
  documents are OR-ed on top of all restrictions; and field-level `permlevel`
  enforcement is a separate explicit step absent from `get_doc`). Field-level
  `permlevel` behaviour was not resolvable without live evidence. Recreating
  that engine is a larger and more dangerous surface than invoking it in place.

**Measured motivating evidence (read-only, test site):** the shared credential
authenticates as a single non-Administrator account with 14 broad roles,
permitted to read 35 DocTypes including `Bank Account`, `GL Entry`,
`Journal Entry`, `Payment Entry`, `Employee`, `Timesheet`, `User`, `File` and
`Communication`, and denied `DocType`, `Role`, `Salary Slip` and the
access/audit logs. A NexMate user with no ERPNext read right received that
account's data.

**Consequences and limits.** This substantially reduces inference-side ERPNext
authority and blast radius for business reads. It does **not** reduce
inference-side ERPNext risk to zero: the shared credential is deliberately
retained for the enumerated version-lookup and legacy-write consumers, so it is
not removed from the inference environment. No production readiness, release,
production-write or cloud/provider consent is granted or implied, and the M7
`production-readiness-decision` remains authoritative and closed. Full
intra-site ACL parity is still not delivered: this change governs ERPNext
**business-record** reads, not knowledge-corpus retrieval ACL.

**Provenance:** approved by the project owner as a recorded architectural
decision, implemented under the OpenSpec change
`frappe-native-authorized-erpnext-reads`. This entry authorized
implementation and offline verification only. The live two-user authorization
evidence and the audit DocType migration were **not authorized by this
entry**; they were separately approved by the project owner, performed on
2026-09-27 on test Bench site `frontend`, and are recorded in that change's
archived `verification-notes.md`. No production-readiness, release,
production-write or cloud/provider consent was granted or implied by this
entry.

## [2026-09-29] Retire `chat-only`, Developer capability, Frappe-native configurable metadata policy

**Decision:** Replace the fixed `chat-only` execution scope with a single generic
authenticated scope (`frappe-attributed`) that grants nothing by itself. Derive
an Employee/Developer capability live from the session user's Frappe roles
against `nexmate_developer_roles`, carried in the existing `mode` envelope
field; no second capability field. Serve DocType metadata in-process via
`frappe.get_meta()` under capability first, then DocType existence, then the
immutable `istable`/`issingle` exclusions, then the site's
administrator-controlled metadata access policy (`NexMate Settings`,
`all | allowlist`, read uncached, fail-closed on every ambiguous state).
Capability is distinct from configuration authority: only System Manager may
write the policy. Remove the three legacy `/tools/erpnext/*` routes, refuse
`authorized_context`/`scope`/`conversation` without a complete valid envelope,
remove the inference-side employee schema short-circuit, and split the
descriptive capability registry. Metadata uses a dedicated `doctype_schema`
audit action with fail-closed audit-result handling; `erpnext_read.py` and
`audit.py` are unchanged. This supersedes the `:422` chat-only decision above:
the gateway is no longer chat-only, but every operation keeps its own explicit
backend enforcement point.

**Why this shape:** the U5 business-record boundary is correct and evidenced, so
the remaining work is unblocking it and replacing a blanket deny with a model
enforced in Frappe. A hard-coded DocType list would make every site identical
and require a deployment to change; an administrator-controlled per-site policy
matches Frappe's own settings-Single convention. `frappe.has_permission()` is
deliberately not the metadata gate, because the permission engine allows
`Administrator` unconditionally as its first check, which would short-circuit
any gate placed after it — hence capability is evaluated first.

**Alternatives rejected:** a second `capability` wire field (two fields asserting
one fact, plus a second DocType migration for `Conversation.persona`);
`site_config.json` for the policy (not Desk-editable, unaudited, 60-second
per-process cache with no automatic invalidation); extending core
`System Settings` (couples an ERPNext app to a 120-field core form); keeping an
inference-side schema check as defense-in-depth (a second trust boundary that
also blocks the control plane from auditing the decision).

**Consequences and limits.** `all` policy mode exposes structural information
from every eligible DocType including custom applications; it is a
development/testing posture and is not automatically appropriate for production.
The declared projection bound (100 fields) refuses real transaction DocTypes
with larger field counts (observed live: Item 132, Sales Order 170, Sales
Invoice 233) — a product decision is still required on whether to raise it.
The shared credential is retained for the write path and version lookup only.
Three additive DocType synchronizations were required (`doctype_schema` action,
`NexMate Settings`, `NexMate Metadata DocType Rule`); no data migration. The
migration ran 2026-09-29 on test Bench site `frontend` after the recorded
`installed_apps` inconsistency was resolved; evidence is in the change's
`verification-notes.md`. Nothing here grants production-write approval or cloud
consent; M7 remains authoritative.

**Provenance:** OpenSpec change `retire-chat-only-developer-capability-model`,
reviewed through three read-only passes (consistency review, D-1..D-8
architectural review, implementation-readiness review) with all contradictions
resolved in the package before implementation. Implementation approved by the
project owner; migration approved subject to the backup gate, executed
2026-09-29 after a verified backup with checksums. No production-readiness,
release, production-write or cloud/provider consent granted or implied.

## [2026-11-28] X-style Desk chat drawer, Frappe-realtime streaming, new-chat-preserves-history

**Decision:** The Desk chat surface is rebuilt as the full-height right-side
drawer (x-style-desk-chat-ui), opened from an accessible Desk navbar/chrome
entry; the floating test toggle remains only in the preview fixture. The
drawer adds an owner-bounded conversation history surface
(`api.list_conversations`, bounded to the most recent 50, snippet from the
first user turn, no new DocType field), conversation switching, and an
explicit confirmed per-conversation delete. Answers stream incrementally:
inference streams the answer leg through a single `completion(stream=...)`
call site, `/orchestrate` emits newline-delimited JSON events when the
request carries the server-constructed `Accept: application/x-ndjson`
header, and the Frappe gateway relays deltas over Frappe realtime
(`nexmate_chat_delta`) to the session user's private room. The final
validated response stays the source of truth, is persisted as before, and
reconciles the rendered stream; transport/protocol/bound failures re-request
the turn buffered (that response is authoritative; a reconcile event
supersedes already-rendered deltas). New chat starts a new owned
conversation and never deletes the previous thread — superseding the
start-fresh-resets wording in the gateway spec — with deletion moving to
the explicit owner-checked reset behind UI confirmation. Visual identity is
the Midnight Signal direction with its canonical token tables tracked in
`docs/UI_VISUAL_SPEC_updated.md` (superseding the blue direction recorded
there), scoped under the NexMate root so nothing leaks into Desk.

**Why this shape:** the owner asked for the X/Grok interaction model and the
HLD target already names "persistent history restoration, streaming and
Frappe realtime delivery scoped to the authorized user/conversation" (R10).
A dedicated `/orchestrate/stream` route was rejected: it would require a
second MODIFIED requirement on "Authenticated constructed chat request",
which the unarchived `retire-chat-only-developer-capability-model` delta
already owns — a merge-order hazard. A server-set Accept header provides
the same negotiation with no envelope change, no new endpoint and no spec
collision. Simulated (pacing) streaming was rejected as dishonest; the
corrective-retry gates stay buffered and surface as one `replace` event
because small models skip citations and silently rewriting a live stream
twice would be incoherent.

**Consequences and limits.** Deliberately deferred, not mocked: voice,
attachments, public share links, like/dislike voting, model/mode switching
(the composer shows the real server-derived capability), editing past user
messages, full-transcript pagination (restore stays at the gateway's
bounded window), reconnect/duplicate-event robustness beyond the minimal
display-only rules, server-side cancellation (stop is client-side; the
turn may still complete and persist), and post-permission-change revocation
of delivered events — R10's remaining open items plus R11 page context.
Deliberately absent controls: share, attachment, voice and voting buttons
are not rendered at all (no fake controls). Streaming covers the RAG answer
leg; ERPNext-payload and conversational turns arrive as complete responses
within the same NDJSON protocol (zero deltas, then final). Real-browser
Desk verification (drawer behavior, themes, stacking, second-user realtime
negatives) is the change's gated task 9 section — offline suites and the
Node harness passed (761 Python tests OK / 1 skipped; harness exit 0);
no Bench was running and no browser exists in this environment. Nothing
here grants production-readiness, release, production-write or
cloud/provider consent; M7 remains closed and authoritative.

**Provenance:** OpenSpec change `x-style-desk-chat-ui` (proposal, design
D1–D12, spec deltas `nexmate-chat-ui` ADDED + `frappe-api-gateway`
MODIFIED, tasks), reviewed through two owner-directed artifact correction
rounds; implementation approved by the project owner ("Apply the change").
No DocType schema change, no migration, no new dependency; `erpnext_read.py`,
`audit.py` and `doctype_meta.py` unmodified; the pre-existing uncommitted
`AGENTS.md`/`.agents/`/`skills-lock.json` worktree edits were excluded from
this change.

## [2026-11-28] BYOK provider connections, discovery and per-request cloud consent

**Decision:** Desk users may save owner/site-bound
`NexMate Provider Connection` records with child `NexMate Provider Model`
rows and select one active model. One encrypted credential serves many
models. The supported matrix is Ollama, LM Studio, LiteLLM Proxy, OpenAI,
Anthropic, Google Gemini, OpenRouter, DeepSeek, Groq and Custom
OpenAI-compatible. Hosted presets use fixed endpoints; local/custom
destinations remain administrator settings in `NexMate Settings`, never
per-user fields. Groq uses LiteLLM's native `groq/<model>` route; Custom
OpenAI-compatible uses `openai/<model>` with the administrator base URL.
Keys live only in a Frappe Password field, are write-only to the browser, are
decrypted only in the gateway request process, and are sent only in the
service-authenticated gateway→inference envelope for that turn; they are
never logged, echoed in a response or placed in prompts/telemetry. The
gateway loads the active connection/model itself and adds a bounded
`model_config` to the envelope; the browser still sends only `question` +
`conversation_id`, and switches the active model only by an owner-checked
Frappe method. LiteLLM Proxy, Custom OpenAI-compatible and every hosted
preset require an explicit per-connection cloud-consent flag; inference
checks a per-request egress grant for prompt, history, company content and
live results before every provider call. Ollama and LM Studio need no cloud
grant. The global deny-by-default egress table and the system default
provider are unchanged. `NexMate Settings.allow_user_model_configs` defaults
false and is System Manager only.

**Why this shape:** the standard open-source chat pattern is one provider
connection → many models → a check/sync step → a grouped selector. The
previous uncommitted flat record duplicated a key per model and covered only
three providers. Research on Open WebUI, LobeChat, LibreChat and Zola
(2026-11-28) showed Zola already uses server-side encrypted per-user keys,
while LobeChat/LibreChat favour client-side keys; NexMate keeps the
server-side model and borrows the UX. A single `rag/providers.py` registry
owns the LiteLLM routes, URL normalization, `/models` parsing, sanitized
error codes and the one `completion()` transmission site. Provider test and
model discovery are service-authenticated `/provider/test` and
`/provider/models`; they send no question, history or company content. A
manual model ID is the fallback when discovery is unsupported.

**Consequences and limits.** Two new DocTypes, two new Settings endpoint
fields and an idempotent patch removing the superseded empty flat table
require a normal `bench --site frontend migrate` (test site only). Existing
users continue on the server default until they activate a model. Clearing a
key, deleting a connection, clearing the active model or disabling the admin
gate revokes later use. The drawer gets provider cards, connection status,
Test & Sync, a searchable model list, a grouped composer selector and
partial+Retry for mid-stream provider/drop failures. The test Bench was
migrated on 2026-11-28 after a DB+files backup; `allow_user_model_configs=1`
and `litellm_proxy_base_url=http://localhost:4000` were set for the owner's
test; no key was entered by the agent. Real provider answers remain the
owner's key test. No production migration, production write, system
cloud-provider consent or release approval is granted; M7 remains CLOSED and
authoritative, U1–U10 unchanged. The OpenSpec change is
`byok-model-configuration`; its `nexmate-chat-ui` MODIFIED delta requires
`x-style-desk-chat-ui` to be archived first.

**Provenance:** project owner instruction of 2026-11-28 to add model
settings, let users bring local/hosted provider keys, and test with their own
keys; followed by the approved upgrade instruction to adopt the
connection/model, discovery, grouped-selector and partial+Retry design.
Implemented in the `feat/nexmate-chat-ui` worktree, not
committed/pushed/archived by the agent.

## [2026-11-28] Capability indicator moves to the drawer header as a truthful dropdown

**Decision:** The Desk capability indicator leaves the composer and becomes
a header dropdown labeled with the server-derived capability. The initial
value comes from Desk boot information (`boot.boot_session` injects
`copilot_settings.capability` via the same authoritative
`capability_for_user` derivation the gateway uses per request); responses
reconcile from the existing `mode` field. Opening the dropdown shows an
explainer grounded in the descriptive registry: Employee — documentation
answers with citations plus authorized ERPNext record lookups; Developer —
additionally DocType schema inspection subject to the site's metadata
access policy; code/file tools and business writes stay unavailable in Desk
chat for both. The explainer states how assignment works and that
capability never widens ERPNext authorization. The composer carries no
capability element.

**Why not a client switch:** the capability model forbids it — capability
derives from the session user's live Frappe roles per request, a
browser-supplied mode/capability field is refused by the gateway, and there
is no implicit elevation for Administrators. The live defect this change
fixes was the indicator showing a stale client-stored "Developer" while the
server derived `employee` (the test site had no Developer Role Rule rows).
The boot-derived value removes the lie; the explainer replaces the false
affordance; assignment is and stays an administrator's role configuration
(`NexMate Developer Role Rule`), effective on the next request. The
standalone preview keeps a real developer/employee switch inside the same
dropdown (stateless fixture, never gateway-attributed).

**Provenance:** OpenSpec change `desk-capability-header-dropdown`
(proposal/design/spec deltas on `nexmate-chat-ui`, tasks); implemented,
offline-verified (774 Python tests OK / 1 skipped incl. new boot tests and
an updated policy-exposure source test; Node harness 114 checks green) and
live-verified on the test Bench (boot derives developer for Administrator
after the role rule was configured; header dropdown, explainer, composer
cleanliness verified; screenshots). **Archive order: after
`x-style-desk-chat-ui`** (this change MODIFIES two requirements that change
ADDED). No production-readiness, write or cloud-consent implication; M7
remains closed and authoritative.

## [2026-11-28] Floating drawer, pin/unpin, Alt+/ and bounded-window polish (drawer-ui-upgrade)

**Decision:** The Desk drawer floats (12px insets, 14px radius, elevation,
z-index 1040 — below Frappe's modal layer 1050), resizes within 360–560px
(persisted), and starts **unpinned**: clicking the Desk workspace outside
it minimizes it immediately without destroying state; **Pin** in the header
locks it open and the choice persists in client storage once toggled.
**Alt+/** toggles the drawer from anywhere in Desk (yielding to native
dialogs, matching frappe_ai's convention). Reopening restores the exact
conversation and the persisted per-conversation scroll position (LRU 20)
within the gateway's bounded restore window. The escape-first renderer
gains bounded Markdown **pipe tables** (50 rows / 12 columns; malformed or
overbound tables fall back to inert text) — the owner ruled against adding
DOMPurify, so the existing escape-first guarantee remains the only
sanitization boundary. Message action rows become ghost buttons and the
header gains flex discipline (`min-width: 0`, truncation) fixing the live
"Develope" clipping defect and the last-line-behind-composer clipping.
NexMate's neutral tokens seed (read-only) from the Desk theme's own
variables when the Desk and NexMate theme modes match, so ERPNext Light and
Dark map cleanly without abandoning Midnight Signal.

**Why:** the owner approved the interaction upgrade modeled on
assistant-ui (streaming/actions polish), CopilotKit/AG-UI (context +
human-in-the-loop patterns), vyogotech/frappe_ai (Alt+/, floating sidebar,
Allow/Deny cards) and LobeChat (floating drawer + semantic tokens), with
five rulings recorded in the change design. A client-side capability
switch was again rejected (capability model); DOMPurify and the LobeChat
token system were rejected as dependency churn.

**Provenance:** OpenSpec change `drawer-ui-upgrade` (proposal, design
D1–D10, spec deltas MODIFYING two `nexmate-chat-ui` requirements and ADDING
the persistence/toggle requirement, tasks). Implemented, offline-verified
(789 Python tests OK / 1 skipped — BYOK regression suite unchanged; Node
harness exit 0 with 135 checks incl. floating/pin/Alt+//tables/scroll
cases) and deployed to the test Bench via the product build path
(`bench build --app erpnext_ai_copilot` with node installed in the
container; assets.json updated; site cache + Redis assets_json cleared).
No Python/backend/API changes; no DocType change or migration; no new
dependency. No production-readiness, write or cloud-consent implication;
M7 remains closed and authoritative.

## [2026-11-29] Vue migration packaging uses a shared Docker assets volume and `--hard-link`

**Decision:** For the approved `migrate-desk-ui-to-vue` Docker build topology,
add a shared assets volume at `/home/frappe/frappe-bench/assets` for the
backend, frontend, and one-off version-matched builder. Populate it only from
the running ERPNext 16.33.0 asset tree or a matching Frappe 16.31.0 /
ERPNext 16.33.0 builder, never the older `frappe_docker-assets-init` image.
Build the Vue app with `bench build --app erpnext_ai_copilot --hard-link` so
the shared assets directory contains real copied files and the frontend can
serve them without an app-source mount or per-build `docker cp`.

**Why:** The running stack has separate container-local assets trees despite a
shared sites volume. A builder with only the sites volume therefore cannot
update the frontend's served assets, and a symlinked app-assets directory
would be broken in the frontend. This topology preserves the existing Frappe
asset-manifest behavior while making backend/frontend visibility identical.

**Consequences and limits:** This is a Docker/Compose topology decision only.
Phase 0 made no volume or container change. Phase 1 backed up the prior
backend/frontend assets trees, mounted/initialized the shared volume,
preserved Frappe/ERPNext keys, confirmed the same `assets.json` inode/content,
ran the approved build, and verified Desk and preview HTTP 200. Any failure
requires rollback to the backed-up asset trees. Standard Bench remains valid.

**Provenance:** Owner approval for the shared assets volume/`--hard-link`
topology on 2026-11-29, followed by an independent Phase 0 judge PASS and the
owner instruction to proceed to Phase 1. Recorded in
`openspec/changes/migrate-desk-ui-to-vue/`. Phase 1 implementation evidence is
recorded in that change's `verification-notes.md`; the accepted build is not a
production-readiness claim.

## [2026-11-29] Desk business-write proposals: draft-only, session-authenticated, explicit approval

**Status:** Accepted — owner-approved 2026-11-29; appended to the canonical
`DECISIONS.md` ledger. Phase 1A implementation is authorized; production writes
remain denied and Phase 1B-UI remains deferred.

**Decision:** NexMate Phase 1 enables ERPNext business writes only as
**draft create/update proposals** executed by the authenticated Frappe session
user through native ORM permissions. The site kill switch is disabled by
default; the DocType allowlist is empty by default; each allowed DocType has an
empty-by-default **field allowlist**, so an ordinary business field is writable
only when an administrator lists it deliberately. A separate unconditional
protected-field policy hard-denies `status`, `workflow_state`, `naming_series`,
system/audit/parent fields and DocType-specific computed totals, tax, stock, GL
and accounting fields **even if an administrator enables a matching field
rule**. Phase 1 modes are `read_only` and `ask` only; every allowed draft
proposal requires explicit, owner-bound Allow/Deny. Phase 1 **permits** the
proposal owner to decide its own proposal **only on a staging site**; production
requires an independent approver in a future change, so Phase 1 denies
production execution. There is no submit, cancel, workflow transition, delete,
child-table write, automatic approval, guest approval, Administrator bypass,
shared HTTP credential, raw business SQL or arbitrary Python.

A hard production gate exists outside `NexMate Settings`: the effective
environment and a production-approval flag are site configuration, an absent or
unrecognised environment is treated as production, and Phase 1 remains
staging-only. The flag is reserved for a future change that adds an independent
production approver; setting it does not enable Phase 1 production execution.
An administrator cannot enable production writes from the Desk form. State-changing
methods (`ask`, `decide_write_proposal`, `execute_write_proposal`) are POST-only,
because Frappe's CSRF check does not cover GET.

Frappe owns a normalized, immutable proposal and a server-owned approval
snapshot: exact target DocType/docname/action, canonical full field payload,
payload hash, policy/schema versions, policy snapshot hash, expected
`modified`/`docstatus`, permission/`permlevel` precheck summary, conversation
ID and expiry. The browser receives only a bounded display projection and may
submit only `{proposal_id, decision, reason}` to session-authenticated methods.
The three-way decision is `approve`, `edit`, `reject`; `edit` supersedes the
proposal and requires a new proposal/hash/approval, and `reject` returns a
bounded reason to chat.

Policy is evaluated at proposal creation and again immediately before
execution with deterministic `deny > ask > allow` precedence; first match wins
and specificity never overrides deny. Unknown policy, timeout or error denies.
Execution rechecks the live session user, target permission, field-level
`permlevel`, field allowlist, policy, `modified`, `docstatus` and target lock.
Execution uses a unique `(site, actor, idempotency_key)` scope, a single active
target lock, atomic status transitions, stale-target refusal and idempotent
retry. Updates with a known docname reconcile an uncertain outcome by read-back;
**creates whose result name is unknown remain `uncertain` for manual
reconciliation**, because Phase 1 adds no correlation marker to business
DocTypes. No blind replay in either case. Audit is conversation-linked,
append-only, fail-closed, archive-only for retention in Phase 1, and records the
approval snapshot hash and result document/version; an `audit_pending` repair
may change only status and repair metadata.

The session-reachable Frappe M5 business-write path is retired, not merely
deprecated: `create_tool_proposal` accepts code edits only,
`approve_tool_proposal`/`reject_tool_proposal` refuse business-write proposals,
`execute_tool_proposal` refuses them before executor selection, and
`create_proposal` refuses a raw `business_write` call from any legacy method.
The direct inference `/tools/erpnext_write/propose|apply` execution path and the
RAM `apply_write` path are retired too, and the old preview write cards are
disabled in the same phase so no dead control remains. Inference may return a
bounded, non-executing `_write_intent`; Frappe validates it, persists a
proposal and returns `write_proposal`. Inference never executes or holds a
credential that can execute a business write. A server-derived `write_scope`
carries only `schema_version` and `policy_version` — no DocType or field list,
mode, limit or enable flag — and its presence grants nothing.

Client-side form proposals (`form-update-proposals` / `cur_frm.set_value`) are
a separate, non-persisting lifecycle: no `NexMate Tool Proposal`, no server
write, no audit mutation. They must not be used as a hidden write path.

**Context:** The M5 durable proposal/audit shell exists, but its business-write
path is neither approved nor safe. `create_tool_proposal`,
`approve_tool_proposal`, `reject_tool_proposal` and `execute_tool_proposal` are
plain session-whitelisted methods that call `_gateway_context()`, which checks
only that the *site* has `nexmate_service_key` and `copilot_api_base` configured
— the caller never presents the key. So any authenticated user with a CSRF
token can create a `business_write` proposal with an arbitrary payload,
self-approve it, and execute it through `frappe.new_doc`/`doc.save()` with a
single `has_permission` check. There is no policy, field allowlist, approval
snapshot, target lock or expected `modified`/`docstatus`. Desk also has no
approved proposal method, the preview approval cards never call approval, the
business-write contract declares `System Manager`, the execution recheck checks
the proposal DocType rather than the target, idempotency and target locking are
fallback-only, audit failures can be swallowed, and the retired-scope gateway
still says writes and proposals are denied. Five open-source references
(vyogotech/frappe_ai, OpenAI Agents SDK HITL, LangGraph interrupts, Vercel AI
SDK approvals and Claude Code `PreToolUse`/ERPNext ORM patterns) converge on a
server-owned pending call, exact binding, explicit decision, one-time atomic
consumption, revalidation, idempotent execution and correlated audit.

**Alternatives considered:**

- **Keep the M5 service-key proposal path and add a browser card.** Rejected:
  the browser has no service key, and the existing methods do not actually
  require one — they are session-reachable today and bypass policy entirely.
- **Restrict the legacy M5 methods instead of retiring their write branch.**
  Rejected as insufficient: a guarded branch still leaves the pre-normalized
  payload path reachable. The business-write branch is deleted and only code
  edits keep the M5 methods.
- **Use the direct inference write routes with the shared ERPNext API account.**
  Rejected: it cannot identify the browser user, ignores session permissions
  and field-level `permlevel`, and is a service-credential bypass.
- **Auto-approve draft creates/updates by default.** Rejected for Phase 1; the
  reference products offer it, but owner approval must be explicit first. A
  future admin-controlled, per-message-capped mode may be considered.
- **Allow submit/cancel/delete in the same phase.** Rejected: posting,
  workflow and destructive actions require a separate action tier, permissions
  and evidence.
- **Use client-side `cur_frm.set_value` as the write path.** Rejected: it
  changes only unsaved browser state; persistence via Frappe Save remains the
  user's action. It is a complementary preview, not a server proposal.
- **Use LangGraph/agent resumable state as the source of truth.** Rejected:
  Frappe must own the durable proposal; no client-held approval snapshot or
  graph checkpoint.
- **Use sticky “always approve” decisions.** Rejected in Phase 1; per-call
  explicit approval only.

**Consequences:**

- A site administrator must explicitly enable `enable_business_writes`, set
  `business_write_mode=ask`, add at least one `NexMate Write DocType Rule`, and
  add at least one `NexMate Write Field Rule` before any field can be written.
  Default behavior remains read-only. A production site is denied in Phase 1
  even with the site-config environment and approval flag; the flag is reserved
  for a future change that adds an independent production approver. `NexMate
  Settings` alone can never enable production writes.
- Any integration that relied on `create_tool_proposal`/`execute_tool_proposal`
  for business writes stops working and must use the new proposal flow; code
  edits are unaffected. The old preview `/newdoc`/`/editdoc` cards are disabled
  with the route retirement.
- Existing M5 `pending`/`approved` proposals are retired as expired and must be
  re-proposed; they are not silently upgraded into executable proposals.
- `NexMate Settings`, `NexMate Tool Proposal`, `NexMate Audit Entry`, new
  children `NexMate Write DocType Rule` and `NexMate Write Field Rule`, and a
  new `NexMate Write Target Lock` require a normal `bench migrate`; live
  migration remains separately gated on a backup and maintenance window.
- Proposal and audit DocType controllers enforce immutability for ORM paths.
  Audit retention is archive-only in Phase 1; in-place pruning needs a
  separately approved privileged path. Direct database writes remain a
  residual risk until a DB-level constraint/trigger is separately approved.
- Same-owner self-approval is an explicit **staging-only** Phase 1 allowance;
  production remains denied in Phase 1, and separation of duties plus an
  independent production approver need a later approved change.
- A create whose outcome is unknown cannot be reconciled automatically without
  a correlation marker; it stays `uncertain` for manual review.
- Child-table writes are deferred; Phase 1 accepts flat fields only.
- The Phase 1B Vue/Desk UI is deferred until `feat/nexmate-frontend-vue` merges;
  this ADR approves no frontend implementation.
- Release remains **NOT READY**, production writes remain **DENIED/PENDING**,
  and private-data cloud/provider consent remains **NO GRANT**. This decision
  authorizes neither production use nor a live migration on its own.

**Provenance:** Phase 1 scope proposed by the owner's task and the five-reference
research baseline, recorded in this OpenSpec change. Owner-approved 2026-11-29
after the independent Phase 0 judge PASS; appended to `DECISIONS.md`. Phase 0
made no runtime code, DocType, test, migration, commit or push; Phase 1A
implementation is authorized, production writes remain denied, and Phase 1B-UI
remains deferred.

## [2026-12-04] Per-connection per-class cloud data consent

**Status:** Accepted and implemented — owner-approved 2026-12-04. Supersedes
the single `cloud_consent` authorization meaning; the field remains as the
master switch for compatibility.

**Provenance:** Owner mandate of 2026-12-04 to implement roadmap P0-2/P0-3:
"Keep BYOK. The provider connection and key are not consent." The owner
specified a master switch plus four per-class switches, all default off, local
providers unaffected, one-click enable without per-call prompts, enforcement
at the single egress choke point, provider isolation, next-call revocation,
secret exclusion, and updated policy documents.

**Decision:** A cloud provider connection SHALL carry a master "Allow this
connection to process data in the cloud" switch and four independent class
switches: prompt text, conversation history, company documents/code, and live
ERP results. Every switch SHALL default off. Saving a cloud key with the master
off SHALL be allowed; using it SHALL be refused until the master and the
specific data class are enabled. The provider credential SHALL NOT itself
authorize transmission. Local providers (Ollama, LM Studio) SHALL remain local
and require no cloud consent. The gateway SHALL send only the selected classes
in the server-derived `model_config`; inference SHALL enforce them at the single
egress boundary for generation, corrective retries, NLU, condensation,
embeddings and judges. A grant SHALL apply only to its provider, class and
current request; revocation SHALL affect the next call, not retroactively an
in-flight call. Provider A's grant SHALL NOT authorize provider B. Secrets SHALL
be excluded regardless of any switch. The server-default cloud provider SHALL
have no implicit grant; local generation remains the default. The global
configuration SHALL NOT create a cloud grant.

**Why this shape:** A single boolean conflated "I saved a key" with "I consent
to send every private data class to this provider." Per-class switches make the
scope visible and revocable without a per-call modal, which the owner rejected.
Keeping the master switch allows a saved-but-inactive connection and a clear
"Cloud: off" state. The credential is a transport secret, not a data-export
approval; separating them matches `SECURITY.md`'s requirement that provider
configuration alone is not consent.

**Alternatives considered:** (a) keep one boolean and document it as broad
consent — rejected: it cannot express "prompts yes, live ERP no" and conflicts
with the policy's exact-scope requirement; (b) per-call approval prompts —
rejected by the owner: too much friction; (c) forbid cloud BYOK entirely —
rejected: the owner wants BYOK with easy controls; (d) treat a server-default
`.env` cloud provider as implicitly consented — rejected: configuration is not
consent and would bypass the UI.

**Consequences:**
- New fields on `NexMate Provider Connection`: `consent_prompt`,
  `consent_history`, `consent_company_content`, `consent_live_result` (Check,
  default 0). `cloud_consent` is the master switch; `consent_at` records the
  last master-on time.
- `save_provider_connection` accepts the four class flags; saving a cloud key
  no longer requires the master switch. Turning the master off forces every
  class off.
- `active_payload` sends `cloud_consent` and the selected `data_classes`;
  `service/auth.py` validates the closed class set; `rag/model_config.py` and
  `rag/egress.py` enforce it. A cloud call without a selected class is refused
  with a bounded `cloud_consent_required`/`cloud_data_class_denied` code.
- Existing connections migrate with the master value they had and every class
  off; no existing connection sends private data until the user explicitly
  enables it. No automatic all-on migration.
- Provider connection tests and model discovery send no user content and do
  not require consent; they only use the saved key against the provider's
  models endpoint.
- The UI shows the master and class switches, names the provider and warns
  that selected classes leave the machine; the composer shows a compact
  `Local`, `Cloud: off` or `Cloud: prompts + company docs/code` label.
- The server-default cloud provider is not usable until a separate explicit
  operator-grant mechanism is approved; this change does not create one.
- Production writes remain **DENIED/PENDING**; cloud/provider consent remains
  **NO GRANT** at the organizational level. These switches are per-user
  authorizations for one connection, not a system-wide grant.

## [2026-12-04] Retire the Desk-facing legacy M5 code-edit API

**Status:** Accepted and implemented — owner-approved 2026-12-04 (roadmap
P0-1).

**Decision:** The Frappe app SHALL NOT expose `create_tool_proposal`,
`approve_tool_proposal`, `reject_tool_proposal`, `get_tool_proposal` or
`execute_tool_proposal`, and SHALL NOT contain the `_get_code_root`,
`_resolve_in_root`, `_git_in` or executor branch that wrote and committed a
file from a session proposal. The standalone preview's `tools/edit.py` flow is
retained: project-root scoped, clean-tree, tracked-not-ignored, explicit
`confirmed=true`, one-file atomic commit. The Desk chat code route remains
denied. The legacy internal `proposals.py` create/approve/execute functions are
retained only for offline regression tests and are not an HTTP or inference
surface; they must not be re-exposed without a new approved change.

**Why:** The M5 methods were reachable by any authenticated session without a
developer-role check, were state-changing GETs, and their default executor root
was the NexMate app repository. Execution was Administrator-only and
owner-bound because of a malformed permission call, so no normal-user RCE was
demonstrated, but the unguarded API and GET surface were unacceptable. Two
write authority models must not coexist.

**Consequences:** The preview `/tools/propose_edit` and `/tools/apply_edit`
use `tools/edit.py` directly; no Frappe proposal store or audit is involved.
The Desk `api` module has no code-edit method. Existing M5 code-edit rows, if
any, are historical and not executable through the removed API. The normalized
business-write lifecycle is unchanged. Production writes remain
**DENIED/PENDING**.

**Provenance:** Owner mandate 2026-12-04, roadmap P0-1; implementation and
negative tests in the same change.

## [2026-12-08] P3-3 owner decisions — U1, U2, U4, U7, U8

**Approver:** Product owner (passenger184).
**Date:** 2026-12-08.
**Status:** Accepted as owner decisions. Implementation and test evidence are pending; this record does not verify them, and it does not authorize production writes, cloud data consent, a release, or any topology beyond the decisions below.

### U1 — Physical tenancy and repository binding

**Decision:** v1 is **one Frappe site per NexMate deployment**. Future multi-site support uses a **shared inference service with strict site isolation**. The public documentation index is shared read-only and version-filtered to v16; company documents, code and indexes are private per site by default. Repositories are explicitly registered in the Knowledge Sources registry and mapped to the sites authorized to use them. Two Frappe sites belonging to the same company remain separate private knowledge spaces by default; a source is shared only by explicit administrator authorization. Every private knowledge record carries tenant/site identity, and retrieval, caches, background jobs and source management enforce that boundary; isolation is never left to a prompt.

**Context:** v1 is single-site; immediate multi-tenancy increases complexity and security risk. The HLD required a decision on tenancy, public-index sharing and site-to-repository mapping.

**Alternatives considered:** immediate shared multi-site v1; one inference/index instance per site.

**Consequences:** simpler v1; tenant/site identity must be designed in from day one; public docs shared; private sources isolated; future shared inference needs enforced filters, not prompt instructions.

**Code/test anchors:** single-site config and site identity (`config.py`, `rag/acl.py`, `frappe_app/erpnext_ai_copilot/api.py`), Knowledge Sources registry (RAG branch); `tests/test_acl_retrieval.py`; new cross-site, public-sharing and repository-mapping tests. Evidence pending.

### U2 — Index/ingestion ownership

**Decision:** **Option A: the AI service owns the index; Frappe owns authorization and business control.** Responsibilities: **Frappe** — user permissions, source registration, approve ingestion, start ingestion job, authorize publication, audit history. **AI service** — extract/chunk, generate embeddings, write LanceDB, delete indexed chunks, publish a validated generation, execute rollback with Frappe authorization, retrieval. LanceDB is a **rebuildable cache**, not the authoritative source; Frappe keeps the source registry and permissions; original documents/repositories remain the source of content. Never modify the active index during ingestion: build a new generation, validate chunk counts, fingerprints and permissions, publish, and keep the previous generation for rollback. Deletion is complete and immediate: remove chunks from active and retired generations, BM25 indexes and relevant caches; track and retry failed deletion.

**Context:** M4 exercised a generation/publication/rollback mechanism, but ownership and deletion guarantees were undecided.

**Alternatives considered:** Frappe-mediated ingestion/writes; inference direct access without Frappe authorization.

**Consequences:** clean separation; Frappe does not manage RAG internals; the AI service must validate/publish; deletion and rollback must be audited and retried.

**Code/test anchors:** `rag/generations.py`, `rag/retriever.py`, `ingestion/`; new RAG-branch `rag/lancedb_store.py`, `ingestion/build_generation.py`; `tests/test_acl_retrieval.py`, new generation/publish/rollback/deletion tests. Evidence pending.

### U4 — Service/tool/provider contracts

**Decision:** **HTTPS REST + JSON** between Frappe, inference, tools and providers; keep **M2 shared-secret service authentication**. Use a versioned **`/api/v1/`** contract with `contract_version`; backwards-compatible additions within v1, breaking changes require v2, and provide a capabilities endpoint. Frappe issues a **signed, short-lived user-context token/context** containing site, authenticated user, conversation ID, request ID, expiry and relevant authorization context. Frappe remains authoritative for permissions; inference must not trust browser-supplied user/site and must not grant ERPNext permissions independently. **Tool calls go through Frappe**, which validates user, site, tool allowlist and DocType permissions and returns a normalized result/error; tool calls retain the original site/user context. Standardize error codes, overall/tool/provider deadlines, cancellation, and safe retries; never automatically repeat non-idempotent writes. Browser streaming uses **Frappe realtime** with a consistent event format and user/conversation-scoped subscriptions; no direct inference-to-browser traffic. Providers use a common NexMate adapter interface normalizing model identity, input/output, streaming, tool/structured output, token usage, timeouts/rate limits/errors, cancellation and capability reporting; capabilities must be declared and verified. **No message bus for v1.**

**Context:** M2 established a shared-secret service-authentication mechanism, not the full caller/site propagation, result, versioning, provider, error or streaming contract.

**Alternatives considered:** a message bus or new transport; browser direct to inference; a single provider-specific API.

**Consequences:** build on M2; define schemas, signed user context, capabilities, error/timeout/cancellation and per-provider conformance; no silent provider fallback.

**Code/test anchors:** `service/auth.py`, `frappe_app/erpnext_ai_copilot/api.py`, `tools/contracts.py`, `rag/providers.py`/new adapter registry; `tests/test_service_auth.py`, `tests/test_frappe_gateway.py`, new contract/version/error/timeout/capabilities/streaming/provider-conformance tests. Evidence pending.

### U7 — Durable workflow/audit

**Decision:** **At-least-once execution with persistent idempotency keys; always reconcile against ERPNext before retrying when the outcome is unknown; never create duplicate documents.** Audit records are **append-only** with role-based access and controlled redaction; no silent modification or ordinary deletion of audit history. Retention is configurable per deployment, defaulting to **one year**. Initial recovery targets: **RPO 15 minutes and RTO 24 hours**; RPO and RTO are distinct and must be verified by actual backup/restoration tests.

**Context:** M5 built a durable proposal/audit mechanism but did not select the state machine, idempotency, uncertain-outcome, retention or restore guarantees.

**Alternatives considered:** at-most-once; retry without reconciliation; shorter/longer retention; no restore target.

**Consequences:** need idempotency/reconciliation, append-only audit/RBAC/redaction, retention/restore implementation and tests; P3-2 backup/restore evidence.

**Code/test anchors:** `frappe_app/erpnext_ai_copilot/proposals.py`, `audit.py`, `tools/contracts.py`; `tests/test_durable.py`, `tests/test_audit_ledger.py`, `tests/test_write_proposals.py`; new uncertain-outcome/replay/retention/RPO/RTO/restore tests. Evidence pending.

### U8 — Versions and packaging

**Decision:** **v16-only first** (Frappe/ERPNext v16.x), **Python 3.12**, **SemVer 0.x**, **Bench + Docker**, normal `bench migrate`, tested backup/restore/rollback. No multi-version support until the first matrix is proven.

**Context:** Current metadata declares dynamic 0.1.0 and Frappe >=15 against a v16 product scope; packaging/Docker parity and upgrade/rollback are unproven.

**Alternatives considered:** multi-version from day one; Bench-only or Docker-only.

**Consequences:** update version/packaging policy; validate install/upgrade/backup/restore/rollback in both deployment forms; document the supported matrix.

**Code/test anchors:** `frappe_app/pyproject.toml`, `apps.json`, `scripts/live/compose.yaml`, `scripts/deploy-live.sh`, planned Docker packaging; `tests/test_live_deploy.py`; new install/upgrade/backup/restore/rollback matrix tests (P3-2). Evidence pending.

## [2026-12-08] GLM-5.3 replaces GLM-5.3-Flash for all active GLM roles

**Decision:** Every active bot and product role that used GLM-5.3-Flash now uses **GLM-5.3** — `opencode-go/glm-5.3` on OpenCode Go at variant **max** where the config selects a variant, and LiteLLM proxy model `glm-5.3`. This covers the Architect's small/fast model and its researcher, reviewer and security agents; the RAG rebuild's RAGAS judge; and the RAG spec, config, allowlist and tests. `glm-5.3-flash` is no longer assigned to any role or approved for any gate run.

**Context:** Owner directive 2026-12-08: use GLM-5.3, not GLM-5.3-Flash. The Orca model catalog confirms `opencode-go/glm-5.3` supports effort `max`.

**Alternatives considered:** keep `glm-5.3-flash`; switch to another GLM variant. Both rejected.

**Consequences:** active configs, agent definitions, memories, the binding RAG spec, defaults, allowlist and tests use `opencode-go/glm-5.3`/`glm-5.3`; the RAGAS judge remains a different model from the DeepSeek generator (no self-judging). Historical evidence retains the old id where it records a past run. No production-write, cloud-consent or release approval is granted by this model change.

## [2026-12-09] RAG code/gate judge moves to Muse Ember 1.1 Free (max)

**Decision:** The RAG rebuild's independent code/gate reviewer (`rag-judge`) now uses **Muse Ember 1.1 Free** — `opencode-go/muse-ember-1.1-free`, variant **max**. The bot's main model remains SubQ; the bot's small/fast model and RAG generation remain DeepSeek V4.1 Flash; the RAGAS judge remains GLM-5.3. The roles stay distinct; no self-judging.

**Context:** Owner directive 2026-12-09. Muse Ember 1.1 Free is newly available on OpenCode Go, supports effort `max`, and is free for a limited time. The previous code/gate judge was DeepSeek V4.1 Flash.

**Alternatives considered:** keep DeepSeek as the code/gate judge; use another Muse variant. Both rejected.

**Consequences:** `rag-judge` reviews run on Muse Ember 1.1 Free at max; the bot orchestrator, RAG generation and RAGAS judge are unchanged. The model is free only temporarily, so its continued availability and cost require re-approval when that changes. Historical evidence retains the old judge where it records a past review. No production-write, cloud-consent or release approval.

## [2026-12-09] RAG generation moves to Muse Ember 1.1 Free

**Decision:** The rebuilt RAG flow now generates with **Muse Ember 1.1 Free** through the LiteLLM proxy — OpenCode Go ID `opencode-go/muse-ember-1.1-free`, proxy alias `muse-ember-1.1-free`, variant **max**. The code/gate judge is also Muse Ember; the RAGAS judge remains **GLM-5.3**, so generation and RAGAS judging are still different models (no self-judging). The bot orchestrator remains SubQ.

**Context:** Owner directive 2026-12-09, following the move of the code/gate judge to Muse Ember. The model supports effort `max` and is free for a limited time. RAG generation previously used DeepSeek V4.1 Flash.

**Alternatives considered:** keep DeepSeek generation; use another Muse variant; call the OpenCode Go endpoint directly instead of the proxy. Rejected: the proxy is the existing generation/egress boundary, and a direct provider change would alter the approved architecture.

**Consequences:** `GENERATION_MODEL`, the generation allowlist, tests, binding spec/design and bot policy use `muse-ember-1.1-free`; the proxy config gains the model and the proxy was restarted. Existing dev metrics were generated with DeepSeek and must be re-baselined with Muse Ember before gate comparisons. Muse Ember's free availability is temporary; re-approve or re-pin when it changes. The code/gate judge and generation are now the same model, reducing code-review independence; the RAGAS judge remains independent. No production-write, cloud-consent or release approval.
