# Phase 4 evidence — scopes and intent

- Date: 2026-12-08
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`
- Venv: `/home/nexmate/.venvs/erpnext-ai-cuda` (Python 3.12.3, torch 2.11.0+cu128)

## Delivered

| Task | Delivery |
|---|---|
| 4.1 Company vs personal separate ingestion/retrieval | `rag/personal_store.py` (personal-only tables), `POST /knowledge/personal/ingest` and `DELETE /knowledge/personal/{session_id}` in `service/knowledge.py`, and `retrieve(..., personal_session_id=...)` fused as a separate pool. The company generation is never read or written by the personal route, and the company ingest refuses personal rows. |
| 4.2 Ephemeral per-session table, TTL, strict session filter | Table `personal__<sha256(session_id)[:16]>`, sidecar timestamps under `data/generations/lancedb/personal/`, bounded purge on every personal write/read (`PERSONAL_TTL_HOURS=24`), and `session_id = '<caller>' AND visibility = 'personal'` applied inside the LanceDB prefilter plus a Python re-check. |
| 4.3 Site/company filters before candidate selection | Company predicate unchanged (`site`, `erpnext_version`, `visibility='company'`, scope→source-type mapping). Any restricted-tier scope is refused with `ScopeNotSupported` (typed refusal, never a 500), even with a personal session id. |
| 4.4 Developer/employee intent routing | `rag/intent.py`: documented weighted lexicon, deterministic, ambiguous defaults to `employee` (least privilege); `audience_filter(intent)` = `(intent, "both")`; `retrieve` classifies only when `audience` is omitted and records `intent`, `intent_terms` and `audience` in the trace. |
| 4.5 Isolation negative tests | `tests/test_isolation_negatives.py`: (a) identical text across sessions is unreachable, (b) a third session/another user sees nothing, (c) site-a never sees site-b company rows, (d) public docs are visible to both, (e) a restricted-tier scope is refused, not bypassed, (f) TTL purge drops the expired session and keeps the fresh one. |

Chat-path wiring: `orchestrator._route_question` passes the Frappe-owned
`conversation_id` as `personal_session_id` (test
`test_rag_route_wires_conversation_id_into_personal_scope`).

## Intent routing accuracy (measured, not tuned)

Deterministic lexicon over the frozen golden set, per split:

| Split | developer | erpnext_howto | overall |
|---|---|---|---|
| dev | 22/35 = 0.629 | 58/60 = 0.967 | |
| holdout | 11/18 = 0.611 | 18/19 = 0.947 | |
| all | 33/53 = 0.623 | 76/79 = 0.962 | 109/132 = 0.826 |

Developer is the weak category: most misses are Frappe platform questions
with no lexicon term ("Document Queue", "scaffold a new Frappe app", "cache",
"logs"). Reported honestly; routing is a retrieval hint, never authority, and
the lexicon was not tuned on the golden set.

## Verification (exact commands)

```
python -m unittest tests.test_personal_store tests.test_intent \
    tests.test_isolation_negatives tests.test_retrieval tests.test_knowledge_service
  -> Ran 148 tests ... OK (183 with tests.test_orchestrator's 35)
python -m unittest tests.test_orchestrator
  -> Ran 35 tests ... OK
PYTHON_DOTENV_DISABLED=1 python -m unittest discover -s tests
  -> Ran 1382 tests ... FAILED (errors=24), 0 failures
```

The 24 errors are the same pre-existing environment errors recorded in the
Phase 3 evidence (9 missing `chromadb`, 14 `tools.memory` setUp defects, 1
FastAPI 0.141 `_IncludedRouter` route-inventory mismatch). Log:
`/tmp/root-suite-phase4b.log`.

## Judge follow-ups (closed)

- B1: `tests/test_chat_boundary.py` asserted the pre-Phase-4 `retrieve` call
  shape; it now asserts `personal_session_id=None` for the stateless envelope.
  The earlier "1380 tests / 0 failures" line was wrong and is corrected above.
- B2: personal content no longer reaches the shared trace file: personal
  candidates store `null` for `text_preview`, `section`, `doc_id` and
  `url_or_path`; a personal-session query stores `sha256:<16 hex>` instead of
  the question and emits empty `unseen_terms` and `intent_terms` (the trace
  file outlives the TTL-deleted session table). Test
  `test_personal_text_and_question_never_reach_the_trace` asserts the whole
  phrase, every token and the provenance fields are absent.
- M1: stale comments that promised Phase 4 role isolation now point at the
  Phase 5/6 security review (including the raised message string); the
  personal-store docstring records the conversation-id uniqueness assumption.
- Residual notes, documented as accepted or by design:
  - Structured telemetry still logs the raw `conversation_id`
    (`service/main.py`); it is pre-existing and accepted for debugging
    correlation.
  - The personal ingest/delete endpoints rely on the existing service
    middleware; under `NEXMATE_ENV=development` + `NEXMATE_DEV_UNAUTHENTICATED=1`
    an unauthenticated caller could write/delete session tables. Dev-only, and
    the router adds no second auth scheme by design (`service/knowledge.py`).

## Known limits

- Personal-only queries still use the company keyword index for the coverage
  veto; a jargon-heavy personal query can be banded low. This is a Phase 5
  calibration input.
- The personal pool is not audience-filtered (it is the caller's own content);
  audience routing applies to the company corpus.
- Intra-site role ACLs are not represented in the rebuild's row metadata, so
  restricted-tier scopes are refused rather than approximated
  (`tasks.md` 4.3, Phase 5/6 security review).
