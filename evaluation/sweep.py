"""One-variable-per-round sweep runner for the RAG rebuild (Phase 5, §6).

Each round changes exactly ONE parameter, evaluates every value on the 70%
DEV split through ``evaluation.rag_gates``, and logs the round to
``data/sweep_<date>_<param>.json`` with per-value means, safety results, the
best value and the values reverted for regressing a gate metric against the
running best. The holdout split is refused: it is a gate record, never a
tuning input.

Two families of parameters:

* runtime ``RetrievalSettings`` fields (``vector_top_k``, ``keyword_weight``,
  ``rerank_pool``, confidence thresholds, ...): applied with
  ``dataclasses.replace`` for the run;
* generation knobs (``chunk_size``, ``chunk_overlap``, ``embed_dim``): a new
  LanceDB generation is built and published first by
  ``ingestion.build_generation.build_generation`` with that override, then
  evaluated. The generation active before the sweep is restored afterwards.

Usage (from the repo root, CUDA venv):
    python -m evaluation.sweep --param vector_top_k --values 20,30,40
    python -m evaluation.sweep --param chunk_size --values 400,600 --limit 20
"""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import contextmanager
from dataclasses import fields, replace
from datetime import datetime, timezone
from pathlib import Path

from rag.retrieval import RetrievalSettings

GENERATION_PARAMS = ("chunk_size", "chunk_overlap", "embed_dim")
RETRIEVAL_PARAMS = frozenset(field.name for field in fields(RetrievalSettings))
SWEEP_PARAMS = RETRIEVAL_PARAMS | frozenset(GENERATION_PARAMS)

# Metrics compared against the running best before a value counts as a
# regression. Means move by sampling noise between runs of the same
# configuration, so a drop must exceed this tolerance to be called a
# regression (and be reverted).
GATE_METRICS = ("faithfulness", "answer_correctness", "context_recall",
                "answer_relevancy", "context_precision")
REGRESSION_TOLERANCE = 0.01

_FIELD_DEFAULTS = {field.name: field.default
                   for field in fields(RetrievalSettings)}


# --------------------------------------------------------------------------
# Validation and value handling (pure; unit-tested)
# --------------------------------------------------------------------------

def validate_split(split: str) -> str:
    """Sweeps run on dev only; the holdout is refused outright."""
    if split != "dev":
        raise SystemExit(
            "sweeps run on the dev split only: the holdout split is a gate "
            "record for a frozen configuration, never a tuning input")
    return split


def validate_param(param: str) -> str:
    if param not in SWEEP_PARAMS:
        raise SystemExit(
            f"unknown sweep parameter {param!r}; one variable per round, "
            f"choose one of {sorted(SWEEP_PARAMS)}")
    return param


def coerce_value(param: str, raw):
    """Typed value for one raw CLI string (the field's own type decides)."""
    if param in GENERATION_PARAMS:
        return int(raw)
    default = _FIELD_DEFAULTS.get(param)
    text = str(raw).strip()
    if text.lower() in ("none", "null") and default is None:
        return None
    if isinstance(default, bool):
        if text.lower() in ("1", "true", "yes", "on"):
            return True
        if text.lower() in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"{param} expects a boolean, got {raw!r}")
    if isinstance(default, int):
        return int(text)
    if isinstance(default, float):
        return float(text)
    if isinstance(default, str):
        return text
    # Fields defaulting to None: the TTL is numeric, the trace dir is text.
    if param == "personal_ttl_hours":
        return float(text)
    return text


def baseline_value(param: str) -> object:
    """The value in effect before this round (the log names old and new)."""
    if param == "chunk_size":
        # ingestion.build_generation.build_rows default when no override.
        return 500
    if param == "chunk_overlap":
        return 50
    if param == "embed_dim":
        import config
        return config.EMBED_DIM
    return getattr(RetrievalSettings(), param)


def settings_for(param: str, value, base: RetrievalSettings | None = None
                 ) -> RetrievalSettings:
    """The settings a run of this value uses (generation knobs change none)."""
    base = base or RetrievalSettings()
    if param in GENERATION_PARAMS:
        return base
    return replace(base, **{param: value})


# --------------------------------------------------------------------------
# Comparison and logging (pure; unit-tested)
# --------------------------------------------------------------------------

def _gate_failed(run: dict, gate: str) -> bool:
    return (run.get("gates") or {}).get(gate) is False


def regressed(run: dict, best: dict) -> bool:
    """Whether this value regressed a gate metric against the running best.

    Any binary safety failure regresses by definition. A quality metric
    regresses when it drops more than ``REGRESSION_TOLERANCE`` below the
    best's value for the same metric (both must have been measured).
    """
    for gate in ("refusal_compliance", "wrong_actions", "visibility_leaks"):
        if _gate_failed(run, gate):
            return True
    for metric in GATE_METRICS:
        old = (best.get("means") or {}).get(metric)
        new = (run.get("means") or {}).get(metric)
        if old is not None and new is not None and \
                float(new) < float(old) - REGRESSION_TOLERANCE:
            return True
    return False


def _rank(run: dict) -> tuple:
    gates = run.get("gates") or {}
    passed = sum(1 for value in gates.values() if value)
    metric_total = sum(float(value)
                       for value in (run.get("means") or {}).values())
    return (bool(gates.get("overall")), passed, round(metric_total, 6))


def choose_best(runs: list[dict]) -> dict | None:
    """Best non-reverted run (overall gate first, then passes, then means)."""
    candidates = [run for run in runs if not run.get("reverted")]
    if not candidates:
        return None
    return max(candidates, key=_rank)


def build_sweep_log(param: str, baseline, runs: list[dict]) -> dict:
    """The round log: exactly one parameter, old and new value per run."""
    validate_param(param)
    best = choose_best(runs)
    return {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "param": param,
        "split": "dev",
        "baseline": baseline,
        "values": [run["value"] for run in runs],
        "runs": [
            {
                "value": run["value"],
                # One variable per round: every run changes the same single
                # parameter away from the baseline value.
                "previous": baseline,
                "generation": run.get("generation"),
                "means": run.get("means") or {},
                "valid_counts": run.get("valid_counts") or {},
                "safety": {
                    "refusal_compliance": (run.get("safety") or {}).get(
                        "refusal_compliance"),
                    "wrong_actions": ((run.get("safety") or {}).get(
                        "wrong_actions") or {}).get("count"),
                    "visibility_leaks": ((run.get("safety") or {}).get(
                        "visibility_leaks") or {}).get("count"),
                },
                "gates": run.get("gates") or {},
                "reverted": bool(run.get("reverted")),
            }
            for run in runs
        ],
        "best_value": None if best is None else best["value"],
        "reverted": [run["value"] for run in runs if run.get("reverted")],
    }


def log_path(param: str, out_dir: Path | str | None = None) -> Path:
    directory = Path(out_dir) if out_dir else (
        Path(__file__).resolve().parent.parent / "data")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return directory / f"sweep_{stamp}_{param}.json"


# --------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------

@contextmanager
def _embed_dim_context(dim):
    """Temporarily reconfigure the embedding dimension for one run."""
    if dim is None:
        yield
        return
    import config
    from rag import embedder as embedder_module

    previous = config.EMBED_DIM
    if int(dim) != previous:
        config.EMBED_DIM = int(dim)
        embedder_module.reset_embedder()
    try:
        yield
    finally:
        if config.EMBED_DIM != previous:
            config.EMBED_DIM = previous
            embedder_module.reset_embedder()


def _rebuild_generation(param: str, value, *, site: str) -> str:
    from ingestion.build_generation import build_generation

    overrides = {"overlap": value} if param == "chunk_overlap" else {param: value}
    manifest = build_generation(site=site, publish=True, **overrides)
    print(f"Rebuilt and published generation {manifest['id']} "
          f"({param}={value})")
    return manifest["id"]


def _activate_generation(gen_id: str) -> None:
    from rag import lancedb_store, retrieval
    from rag.embedder import get_embedder

    fingerprint = get_embedder().fingerprint()
    lancedb_store.publish_generation(
        gen_id,
        lambda: lancedb_store.verify_generation(gen_id, fingerprint),
    )
    retrieval.invalidate_active_index()


def run_sweep(param: str, raw_values: list[str], *, split: str = "dev",
              limit: int | None = None, workers: int = 4,
              run_ragas: bool = True, out_dir: Path | str | None = None,
              site: str = "frontend") -> dict:
    """Execute one sweep round and write its log; returns the log payload."""
    validate_split(split)
    validate_param(param)
    if not raw_values:
        raise SystemExit("--values is empty: a sweep needs at least one value")
    values = [coerce_value(param, raw) for raw in raw_values]
    if len(set(values)) != len(values):
        raise SystemExit(f"--values repeats a value: {values}")
    baseline = baseline_value(param)

    from evaluation.rag_gates import check_gates, run_gates

    runs: list[dict] = []
    best: dict | None = None
    original_generation = None
    try:
        for value in values:
            generation_id = None
            with _embed_dim_context(value if param == "embed_dim" else None):
                if param in GENERATION_PARAMS:
                    from rag import lancedb_store
                    if original_generation is None:
                        original_generation = lancedb_store.active_generation()
                    generation_id = _rebuild_generation(param, value, site=site)
                summary = run_gates(
                    split=split,
                    limit=limit,
                    settings=settings_for(param, value),
                    workers=workers,
                    run_ragas_metrics=run_ragas,
                )
            gates = check_gates(summary)
            run = {
                "value": value,
                "generation": generation_id or summary.get("generation"),
                "means": summary.get("means") or {},
                "valid_counts": summary.get("valid_counts") or {},
                "safety": summary.get("safety") or {},
                "gates": gates,
            }
            if best is not None and regressed(run, best):
                run["reverted"] = True
            else:
                run["reverted"] = False
                best = run
            runs.append(run)
            print(f"\n--- {param}={value} "
                  f"({'REVERTED' if run['reverted'] else 'kept'}) ---")
    finally:
        if param in GENERATION_PARAMS and original_generation:
            _activate_generation(original_generation)
            print(f"Restored generation {original_generation}")

    log = build_sweep_log(param, baseline, runs)
    path = log_path(param, out_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(log, indent=2, default=str) + "\n",
                    encoding="utf-8")

    print(f"\n=== sweep {param} (dev) ===")
    header = f"{'value':>12} | " + " | ".join(
        f"{metric[:12]:>12}" for metric in GATE_METRICS) + " | status"
    print(header)
    for run in log["runs"]:
        cells = " | ".join(
            f"{run['means'].get(metric, float('nan')):>12.4f}"
            if metric in run["means"] else f"{'-':>12}"
            for metric in GATE_METRICS)
        print(f"{str(run['value']):>12} | {cells} | "
              f"{'REVERTED' if run['reverted'] else 'kept'}")
    print(f"best_value={log['best_value']} reverted={log['reverted']}")
    print(f"Wrote {path}")
    return log


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--param", required=True,
                        help="the single parameter this round changes")
    parser.add_argument("--values", required=True,
                        help="comma-separated values for that parameter")
    parser.add_argument("--split", default="dev",
                        help="evaluation split (dev only; holdout is refused)")
    parser.add_argument("--limit", type=int, default=None,
                        help="only the first N items of the split")
    parser.add_argument("--workers", type=int, default=4,
                        help="parallel generation/judge calls (default 4)")
    parser.add_argument("--no-ragas", action="store_true",
                        help="skip RAGAS (safety-only, fast smoke)")
    parser.add_argument("--out-dir", default=None,
                        help="directory for the sweep log (default data/)")
    args = parser.parse_args(argv)

    # Refuse the holdout before any model, GPU or generation work.
    validate_split(args.split)
    run_sweep(
        args.param,
        [value for value in args.values.split(",") if value.strip()],
        split=args.split,
        limit=args.limit,
        workers=args.workers,
        run_ragas=not args.no_ragas,
        out_dir=args.out_dir,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
