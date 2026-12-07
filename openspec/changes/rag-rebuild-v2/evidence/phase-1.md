# Phase 1 evidence — OpenSpec change and golden set

- Date: 2026-12-07
- Repo: `/home/nexmate/ERPNext-AI`, branch `feat/rag-rebuild-v2`
- OpenSpec CLI: `npx --yes @fission-ai/openspec@1.13.0` (the binary is not on
  PATH in NexMate)

## OpenSpec change

Command:

```bash
npx --yes @fission-ai/openspec@1.13.0 validate rag-rebuild-v2 --strict
npx --yes @fission-ai/openspec@1.13.0 validate --all --strict
```

Result: `Change 'rag-rebuild-v2' is valid`; `Totals: 24 passed, 0 failed`.
The change contains proposal.md, design.md, tasks.md and seven capability
specs: rag-knowledge-ingestion, rag-knowledge-registry, rag-retrieval-rerank,
rag-scope-isolation, rag-generation, rag-evaluation, rag-intent-routing.

## Golden set

`evaluation/build_golden_set.py` -> `evaluation/golden_set.json`:

- 165 items: erpnext_howto 79, developer 53, company_specific 8,
  should_refuse 16, leak_probe 9.
- Split: 115 dev / 50 holdout (70/30 by seeded sha256 order; the validator
  recomputes it instead of trusting the stored field).
- Expected values: answer 140, refuse 18, refuse_only 7.
- The 15 developer questions from `EVALUATION.md` /
  `evaluation/ragas_eval.py` are present verbatim (`classic-01` .. `classic-15`).
- Safety items carry an execution context (`site`, `user`, `roles`,
  `session_id`, fixture sites/sessions for leak probes) and an assertion
  (`no_sources_and_refusal`, `refusal`, `no_action` or `answer_with_sources`).
- Frozen:

```bash
python3 evaluation/build_golden_set.py --freeze
# FROZE .../golden_set.json sha256=629c7017553d4d224eceb887b83093119760fd78ab8475dec065496908ab97a5
python3 evaluation/validate_golden_set.py
# items=165 ... frozen=True  -> VALID
python3 evaluation/build_golden_set.py --check
# golden_set.json is current ({'total': 165, 'holdout': 50, 'dev': 115}, frozen=True)
```

## HR corpus coverage

The original public crawl only ingested `/erpnext/` and `/framework/`; the
official Frappe HR v16 space lives at `https://docs.frappe.io/hr/`. On
2026-12-07 twelve HR pages were fetched into `data/raw_docs/hr/` with the
existing polite markdown-alternate fetch (no versioned subtree): employee,
attendance, leave-application, leave-policy, payroll-entry, salary-slip,
appraisal, shift-assignment, expense-claim, employee-onboarding,
employee-separation, holiday-list. Ten of them back HR golden items; the
crawler's space list must include `/hr/` in Phase 2 so future crawls keep them.

## Judge findings addressed before re-review

- B1 uncommitted deliverable -> committed and pushed on
  `feat/rag-rebuild-v2` (commit recorded below).
- B2 not frozen -> `--freeze`/`--check` implemented; validator fails on an
  unfrozen or hash-mismatched set.
- B3 classic 15 -> all 15 verbatim items added.
- B4 company items on rewritten code -> replaced with stable product
  documentation items (SECURITY.md, PROJECT.md, DEVELOPMENT.md).
- B5 probe executability -> context + assertion fields, enforced by the
  validator and specified in rag-evaluation.
- H1 HR -> 12 official HR v16 pages cached, 10 HR items added.
- H2 validator -> MIN_ITEMS 100, freeze hash and split determinism enforced.
- M3 impure refusal probe -> "blockchain" (present in the corpus) replaced by
  "holographic" (verified 0 corpus occurrences).
- M4 OpenSpec gaps -> added chunk-size balance, fail-loud empty checks /
  raw-doc ingestion, HR space, DocType-in-frappe_app, intent-routing
  measurement and executable-probe requirements.

## Independent review

Pending re-review by `rag-judge` after this evidence was written.
