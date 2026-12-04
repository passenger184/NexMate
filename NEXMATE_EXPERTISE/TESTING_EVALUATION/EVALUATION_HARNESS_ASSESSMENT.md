# Evaluation Harness Assessment

**Date:** 2026-12-04
**Scope:** `evaluation/ragas_eval.py`, `ragas_score_helpers.py`, `retrieval_probe.py`, `routing_cases.json`, `EVALUATION.md`.
**Status:** V for code; P for evaluation practice; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## What exists

### RAGAS harness

Two phases:

1. **Generate** runs the real retriever + generator over 15 developer questions, mirrors the service's confidence gate, and writes `data/ragas_samples_<stamp>.json`.
2. **Score** feeds rows to RAGAS `faithfulness`, `answer_relevancy`, `context_precision` and writes a baseline JSON.

The judge is the same local Ollama `GENERATION_MODEL` used for generation, with `bge-small-en-v1.5` embeddings (`ragas_eval.py:15-17`, `ragas_score_helpers.py:56-79`; V). Scoring needs a separate Python ≤3.13 environment because RAGAS 0.2.x is incompatible with the dev Python 3.14 asyncio.

Recorded result (2026-09-08, recovered 2026-09-09): faithfulness 0.734 (8/15 valid), answer relevancy 0.939 (11/15), context precision 0.564 (9/15). Pre-hybrid: 0.992 (12/15), 0.941 (15/15), 0.562 (15/15). The docs correctly refuse a clean causal comparison (`EVALUATION.md:112-131`; V).

### Routing dataset

29 cases with expected route/rag/tools/clarify/fallback, driven by `tests/test_routing_eval.py`. The NLU is scripted per case, so this measures wiring, not model behavior (`tests/test_routing_eval.py:6-10`, `:71-97`; V).

### Retrieval probe

A manual CLI that prints cosine, BM25, term coverage and confidence for 15 questions + 3 hard-coded negatives; no pass/fail and no persisted result (`evaluation/retrieval_probe.py:18-39`; V).

## Findings

### EV-01 — Dead duplicate `run_ragas` with a missing import (V, MEDIUM)

`evaluation/ragas_eval.py:91-130` defines a `run_ragas` that uses `os.environ` (lines 107-108) but the module has **no `import os`** (imports are argparse/json/time/datetime/dotenv). `main()` imports the real implementation from `ragas_score_helpers` at line 153, shadowing the dead function. Calling the dead function directly raises `NameError`. Remove it; a linter would have caught it.

### EV-02 — Self-judging and NaN-heavy means (V, HIGH for evidence)

The judge is the same model family as the generator; RAGAS itself is a reference-free LLM-judge metric. LLM-as-judge has documented position, verbosity and self-preference biases (P: MT-Bench, arXiv 2306.05685, 2023; self-preference, arXiv 2410.21819, 2024). The recorded results drop NaN rows and average the rest; valid coverage was 8/15, 11/15 and 9/15. A mean over half the rows is not a stable acceptance metric.

**Fix (R):** use an independent model family for judging where possible; randomize/swap answer order; record per-row valid/NaN counts and judge identity in the output; require a minimum valid coverage before quoting a mean; include human review of a sample.

### EV-03 — No held-out set (V, CRITICAL for acceptance)

`progress/BLOCKERS.md:156` says no held-out grounded/negative set exists. `EVALUATION.md` G7 requires held-out cases. The 15 questions are the same ones used to calibrate thresholds; the 29 routing cases are hand-written for the known routes. This is training-on-test at the system level, even if no model was fine-tuned.

**Fix (R):** create a held-out set disjoint from the 15/29, covering accounting, stock, HR, custom apps, version-specific questions, negatives and "insufficient evidence" cases. Version it in `evaluation/heldout/`. Do not tune thresholds on it; use a separate dev set.

### EV-04 — Evaluation artifacts are gitignored (V, MEDIUM)

`data/` is gitignored (`.gitignore:7`), so the recorded baseline artifacts are not in the repository. The evidence is prose plus file names. A future reviewer cannot reproduce or inspect the rows. **Fix:** commit the samples/results (sanitized) or upload them as CI artifacts with a stable link; record the index generation, model, embedding revision and judge in the JSON.

### EV-05 — No retrieval-quality metric (V, HIGH)

There is no Recall@k, nDCG@10, MRR or gold-passage annotation for retrieval. RAGAS context precision is a judge proxy, not retrieval evaluation. BEIR's standard metrics and a gold set are the right method (P: BEIR 2021; Järvelin & Kekäläinen 2002). **Fix:** annotate gold pages for the held-out set; measure candidate Recall@k and final nDCG@10; gate changes on a regression budget.

### EV-06 — Routing evaluation is single-pass and mocked (V, MEDIUM)

Even the historical live runs are single-pass (28/29 best). Agent reliability needs pass^k (all k trials succeed), not a single success rate (P: τ-bench, arXiv 2406.12045). **Fix:** run the live routing set k=3–5 times at a fixed temperature (or the provider's deterministic setting), report pass^k and per-case variance.

### EV-07 — Retrieval probe is not a gate (V, MEDIUM)

The probe prints numbers but exits 0 regardless. **Fix:** add assertions: every positive must be `high`, every negative must be `no_match`/`low` without generation; exit nonzero on violation; run it in CI with a deterministic embedding or a cached store.

## What good looks like

| Layer | Metric | Gate |
|---|---|---|
| Retrieval | Recall@50, nDCG@10 on held-out gold pages | No regression beyond agreed budget |
| Grounding | claim support rate, unsupported-claim count | 0 unsupported claims in a reviewed sample |
| Abstention | false-answer rate, false-refusal rate | Agreed thresholds; no fabricated negatives |
| Routing | pass^k on live model | ≥ agreed k-of-n |
| Writes | end-state assertions + idempotency + concurrency | 100% on the live suite |
| Latency/cost | p50/p95, tokens/turn, cost/turn | Agreed budgets (U9) |

## Recommendations (R, ordered)

1. Delete the dead `run_ragas`; add `ruff` to CI.
2. Build the held-out set and gold passages (EV-03/05).
3. Make the probe a pass/fail gate with deterministic embeddings (EV-07).
4. Add independent judging, order swap and valid-row reporting (EV-02).
5. Commit or upload evaluation artifacts with full provenance (EV-04).
6. Add pass^k live routing (EV-06).
7. Only then re-baseline RAGAS and publish a quality claim.

## Evidence limits

- No evaluation was run; no model, corpus or Python environment is present.
- The recorded RAGAS numbers are historical reported evidence, not reruns.
- The 15-question and 29-case sets are small; all conclusions about statistical power are estimates, not measurements.
