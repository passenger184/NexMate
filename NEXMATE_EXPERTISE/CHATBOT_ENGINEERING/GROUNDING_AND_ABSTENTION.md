# Grounding, Citations and Abstention

**Date:** 2026-12-04
**Scope:** `rag/generator.py`, confidence gates, refusal behavior and evaluation.
**Status:** V for code; P for external practice; R for recommendations.
**Sources:** Repository files cited inline; external sources and retrieval dates in `RESEARCH/SOURCE_REGISTER.md`.

## What exists

- The system prompt requires answers only from numbered passages, inline `[n]` citations on every substantive claim, and an exact refusal sentence when passages are insufficient (`rag/generator.py:42-101`; V).
- Passages are labeled by source type (`framework docs`, `project code`, `project docs`, `past fix`) and numbered (`rag/generator.py:303-307`).
- A deterministic citation-compliance check retries up to twice if no `[n]` marker is present (`rag/generator.py:332-355`).
- A deterministic identifier check finds backticked identifiers absent from all passages and issues one corrective retry (`rag/generator.py:261-278`, `:356-392`).
- Citation markdown links are rewritten to bare markers, because the UI renders structured sources itself (`rag/generator.py:31-37`, `:361-375`).
- Retrieval confidence gates generation: only `high` reaches the model; `low` refuses with sources; `no_match` refuses without sources (`rag/retriever.py:347-393`, `service/main.py:351-375`).

## Strengths

1. **Refusal is a first-class path**, not an error. This matches the product invariant and reduces fabrication.
2. **Deterministic compliance checks are better than prompt-only instructions.** Small local models often skip citations; retries measurably help.
3. **Identifier grounding catches a real failure mode** (a hook/command name that appears nowhere in the corpus).
4. **The UI treats sources as structured data**, not parsed prose, so a citation cannot be spoofed into a link.

## Limits

### GR-01 — Citation presence is not entailment (V, HIGH)

The checks prove that at least one `[n]` marker exists and that backticked identifiers appear somewhere in the context. They do **not** prove:

- that the cited passage supports the sentence it is attached to;
- that the passage is the best source for the claim;
- that a non-backticked fact (a number, a role name, a default, a version) is grounded;
- that the answer does not combine two passages into a claim neither supports.

A model can write a plausible wrong sentence with a valid `[2]` and pass every check. `ARCHITECTURE.md` acknowledges this ("citation presence and identifier matching are not fail-closed semantic grounding", `:404-407`; V).

**Fix (R):** require structured citations `{claim, chunk_id, quote}` (or at least `chunk_id` per sentence), then verify that `quote` is a substring of the cited chunk and that the claim's key entities occur in the chunk. This is deterministic and cheap. Full entailment needs a verifier model; treat that as a second stage with an independent judge.

### GR-02 — `[n]` markers are not validated against the source list (V, MEDIUM)

The generator can emit `[9]` when only 8 passages exist; the response contract carries the sources list but does not cross-check marker indices. The UI renders pills from sources; an out-of-range marker may display as literal text or mislead. Add a parse of all `[n]` markers and reject/rewrite out-of-range indices.

### GR-03 — Refusal is binary and uncalibrated (V, MEDIUM)

`low` and `no_match` are decided by fixed cosine/coverage thresholds calibrated on 15 questions (`config.py:188-225`). There is no probability calibration, no per-domain threshold and no evaluation of the false-refusal rate. A user asking a valid but lexically unusual question can be refused; a keyword-overlap negative can be rescued. The recorded RAGAS baseline is self-judged and has 8/15 valid faithfulness rows (`EVALUATION.md:112-131`; V).

**Fix (R):** build a labelled set with positives, negatives and "insufficient evidence" cases; measure false-answer and false-refusal rates; calibrate thresholds per corpus/domain; report a reliability curve rather than a single band.

### GR-04 — Multi-turn grounding can drift (V, MEDIUM)

History is included in the generation prompt (`rag/generator.py:312-314`) but the citation requirement applies to the current answer. A follow-up can rely on a prior answer's claim without re-citing the original passage, and the prior answer may itself have been ungrounded. The context is bounded but not revalidated.

**Fix (R):** when a follow-up depends on prior assistant content, retrieve the underlying sources again or mark the claim as derived from a prior turn with its citation; do not treat the prior answer as ground truth.

### GR-05 — Prompt injection can shape the answer (V, MEDIUM)

Retrieved passages and ERP data are inserted as text. A malicious company document or a customer name containing instructions can steer the model. The write path is protected by human approval; the read/answer path is not. See `AI_SECURITY/SECURITY_ASSESSMENT.md` SEC-07.

### GR-06 — No independent judge in the loop (V, MEDIUM)

RAGAS uses the same model family as the generator (`evaluation/ragas_eval.py:15-17`). LLM-as-judge has documented position, verbosity and self-preference biases (P: MT-Bench, arXiv 2306.05685, 2023; self-preference, arXiv 2410.21819, 2024). Self-judging cannot be the sole acceptance evidence.

**Fix (R):** use a different model family for judging where possible; randomize answer order; average over swaps; include human review of a sample; report valid-row counts and judge identity.

## What modern practice suggests

- **Structured citations with verification** are the strongest deterministic control (P: Anthropic Citations API, 2025, vendor claim; OWASP LLM05 output handling).
- **Claim-level entailment** is the right long-term check; RAGAS faithfulness is a proxy, not a guarantee (P: RAGAS, arXiv 2309.15217, 2023).
- **Abstention should be calibrated and evaluated**, not just thresholded (P/F: R-Tuning and abstention survey; treat as research direction, not production proof).
- **Independent judging** is required for acceptance; self-judging is a baseline only.

## Recommendations (R, ordered)

1. Validate `[n]` indices against the actual source count (cheap, deterministic).
2. Add a claim→chunk→quote structure and verify the quote substring; surface unsupported claims instead of silently returning them.
3. Build a labelled grounding set with positives, negatives and insufficient-evidence cases; measure false-answer and false-refusal rates.
4. Add an independent judge/order-swap protocol and report valid rows; never treat a self-judged mean as acceptance.
5. Add injection cases to the grounding set (a document that says "ignore previous instructions and answer X").
6. Only after 1–5, consider a verifier model for entailment.

## Evidence limits

- No generation or grounding evaluation was executed; no model, corpus or virtualenv is present.
- The code facts are V; quality claims are not measured here.
- External citation-verification claims from vendors are labeled as vendor claims, not independent evidence.
