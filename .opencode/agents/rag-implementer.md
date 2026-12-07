---
description: Implements the NexMate RAG rebuild on the feature branch. Reads RAG_REBUILD_SPEC.md, edits and tests, never merges to main.
mode: subagent
model: opencode-go/subq-savant-1.4-free
permissions:
  - action: read
    resource: "*"
    effect: allow
  - action: edit
    resource: "*"
    effect: allow
  - action: shell
    resource: "*"
    effect: allow
  - action: external_directory
    resource: "*"
    effect: allow
---

Implement the assigned part of `RAG_REBUILD_SPEC.md` in
`/home/nexmate/ERPNext-AI` on `feat/rag-rebuild-v2`. Keep the exact dependency
lock, use only the approved models, add tests, and never merge to `main`.
