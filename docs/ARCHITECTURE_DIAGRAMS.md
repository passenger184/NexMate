# NexMate Architecture Diagrams

These diagrams describe the **current** implementation and the approved
target direction where labelled. `ARCHITECTURE.md` is the canonical HLD; this
page is a visual index, not a second source of authority.

## System context

```mermaid
flowchart LR
  subgraph Browser["Untrusted browser"]
    Desk["ERPNext Desk\nNexMate drawer (Vue)"]
    Preview["Standalone /ui preview\ndevelopment fixture"]
  end

  subgraph Control["Frappe control plane (authenticated)"]
    API["NexMate Frappe API\nsession identity, site, persona"]
    Conv["Conversations\nNexMate Conversation"]
    Prop["Proposals + audit\nNexMate Tool Proposal / Audit Entry"]
  end

  subgraph ERP["ERPNext"]
    Records[("Business records\nMariaDB")]
  end

  subgraph Inference["Private inference service (no workflow authority)"]
    Orch["Orchestrator\nNLU + routing + intent extraction"]
    Ret["Hybrid retrieval\nBM25 + vector + RRF"]
    Gen["LiteLLM generation"]
    Store[("Chroma + lexical index")]
  end

  subgraph Providers["Model providers (policy-gated)"]
    Local["Local Ollama / LM Studio"]
    Cloud["Cloud LLM\n(explicit consent)"]
  end

  Desk -->|"same-origin Frappe methods\nCSRF + session"| API
  Preview -->|"service credential\n(dev opt-in only)"| Orch
  API --> Conv
  API --> Prop
  API -->|"authorized reads"| Records
  API -->|"server-side credential\nbounded envelope"| Orch
  Orch --> Ret
  Ret --> Store
  Orch --> Gen
  Gen --> Local
  Gen --> Cloud
```

On the Desk path, the browser never receives the service credential and
never talks to inference or ERPNext directly; the `/ui` preview below is the
development-only exception. Frappe is the control and state authority.

## Desk ask and proposal flow

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser (Desk drawer)
  participant F as Frappe API
  participant I as Inference
  participant P as Proposal store
  participant A as Audit ledger

  B->>F: ask(question, conversation_id)
  F->>F: authenticate session, derive user/site/persona
  F->>F: append user turn (owned conversation)
  F->>I: bounded envelope + service credential
  I->>I: NLU, retrieval, grounded answer
  I-->>F: answer + sources + confidence (+ optional write_intent)
  alt write intent present
    F->>F: revalidate policy, permission, schema, bounds
    F->>P: create immutable pending proposal
    F->>A: proposal_created (fail-closed)
    F-->>B: answer + write_proposal projection (read-only)
  else no proposal
    F-->>B: answer + sources
  end
  F->>A: request/decision metadata
```

The proposal card is **read-only**. Approval, rejection and execution are
separate Frappe methods; a decision/execution UI and proposal list are
deferred.

## Retrieval pipeline

```mermaid
flowchart LR
  Docs["Public docs\n(docs.frappe.io markdown)"]
  Code["Project code + docs\n(AST / Markdown chunks)"]
  Issues["Resolved issues\n(commit + diff + context)"]

  Docs --> Chunk["Heading-aware chunking\n+ scrub + bounds"]
  Code --> Chunk
  Issues --> Chunk
  Chunk --> Embed["Local embeddings\nBAAI/bge-small-en-v1.5"]
  Embed --> Chroma[("Chroma collection\nsite/visibility metadata")]

  Q["Question"] --> QE["Query embedding"]
  Q --> BM25["BM25 lexical snapshot"]
  QE --> Vec["Vector candidates\nACL pre-filtered"]
  BM25 --> Lex["Lexical candidates\nACL filtered"]
  Chroma --> Vec
  Vec --> RRF["Weighted RRF\n+ per-document dedupe"]
  Lex --> RRF
  RRF --> Gate["Confidence heuristic\nhigh / low / no_match"]
  Gate -->|high| Answer["Cited generation"]
  Gate -->|low / no_match| Refuse["Honest refusal\n(no fabrication)"]
```

The ACL layer is coarse (site/visibility/roles) and is not full ERPNext
permission parity. Public rebuilds can remove other corpora; the BM25
snapshot is process-scoped. See `ARCHITECTURE.md`.

## Proposal lifecycle

```mermaid
stateDiagram-v2
  [*] --> pending: create (policy + precheck)
  pending --> approved: owner approve
  pending --> rejected: owner reject
  pending --> superseded: owner edit before approval
  approved --> superseded: owner edit after approval
  pending --> expired: TTL
  approved --> executing: execute (fresh rechecks)
  approved --> conflicting: execution lock conflict on the target
  executing --> succeeded: draft write committed
  executing --> reconciled: update read-back confirms
  executing --> failed: known failure
  executing --> denied: permission/policy/target refusal
  executing --> uncertain: ambiguous outcome
  uncertain --> reconciled: manual reconciliation (read-back)
  uncertain --> failed: manual reconciliation (explicit failure)
  succeeded --> audit_pending: audit write not durable
  reconciled --> audit_pending: audit write not durable
  pending --> audit_pending: creation audit not durable
  audit_pending --> reconciled: System Manager repair (success-like)
  audit_pending --> failed: System Manager repair (failure-like)
  succeeded --> [*]
  reconciled --> [*]
  failed --> [*]
  denied --> [*]
  rejected --> [*]
  superseded --> [*]
  conflicting --> [*]
  expired --> [*]
```

The diagram is the principal state set; a repair whose own audit write fails
stays `audit_pending`. Execution is **draft-only** and never happens from
`ask()` or the card. Production writes remain unapproved. A create with an unknown result name
stays `uncertain`; updates reconcile by read-back. Every transition is
audited.

## Trust and execution boundaries

```mermaid
flowchart TB
  subgraph Untrusted
    UI["Browser UI\nuntrusted content"]
  end

  subgraph Auth["Authenticated control"]
    FA["Frappe session\npermission + site + policy"]
  end

  subgraph Private["Private inference"]
    IN["NLU / retrieval / generation\nno user or workflow authority"]
  end

  subgraph Exec["Confined execution"]
    EX["Draft ORM executor\nrechecks permission, policy, target"]
    CE["Separate code/Git executor\n(target placement unresolved)"]
  end

  subgraph Data["Data and providers"]
    DB[("ERPNext records")]
    IDX[("Knowledge index\nsite/ACL scoped (target)")]
    LLM["Local or consented provider"]
  end

  UI -->|"authenticated requests only"| FA
  FA -->|"authorized bounded context"| IN
  IN --> LLM
  IN --> IDX
  FA -->|"authorized business reads"| DB
  FA -->|"approved, rechecked draft"| EX
  EX --> DB
  FA -->|"approved code action"| CE
```

The LLM may propose a tool action; it cannot authorize one, choose a site or
approve its own output. Inference never receives denied content first. The
code executor's placement, credentials and locking remain unresolved
decisions.
