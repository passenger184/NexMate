"""Dev-split retrieval probe: vector-only vs hybrid+rerank (Phase 3).

Runs the REAL serving path (rag/retrieval.py) on the GPU over the dev split
of ``evaluation/golden_set.json`` and reports hit@4, hit@10 and MRR for:

  (a) vector-only   - BM25 pool off, keyword weight 0, reranking disabled;
  (b) hybrid+rerank - the Phase 3 defaults (top-30 vector + top-30 BM25,
                      weighted RRF, Qwen3 reranker).

Refusal items are excluded (they have no gold source to hit); only items
with ``expected == "answer"`` and a non-empty ``gold_sources`` list are
scored. A retrieved ``url_or_path`` matches a gold source when their
canonical forms are equal, or when the retrieved page is nested under the
gold page (gold sources are doc URLs for docs and repo-relative paths for
company knowledge).

Writes ``data/retrieval_probe_<date>.json`` (gitignored) and prints a table.

Usage:
    /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m evaluation.compare_retrieval
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import config
from rag import acl, lancedb_store, metadata, retrieval
from rag.retrieval import RetrievalSettings

GOLDEN_SET = config.ROOT_DIR / "evaluation" / "golden_set.json"
PROBE_K = 10


def load_dev_answer_items(path: Path = GOLDEN_SET) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = data["items"] if isinstance(data, dict) else data
    selected = []
    for item in items:
        if item.get("split") != "dev" or item.get("expected") != "answer":
            continue
        gold = [source for source in item.get("gold_sources") or [] if source]
        if gold:
            selected.append(item)
    return selected


def probe_scope() -> dict:
    """Company scope for the probe: the active generation's own site.

    The golden set mixes public-doc and company-specific questions, so the
    probe runs with the company scope of the corpus (public rows still match:
    their site is ""). Falls back to the legacy public scope when no site is
    stamped anywhere.
    """
    active = retrieval.get_active_index()
    column = active.table.to_lance().to_table(columns=["site"])
    sites = [site for site in column.column("site").to_pylist() if site]
    if not sites:
        return acl.legacy_public_scope()
    site = max(set(sites), key=sites.count)
    return {"site": site, "tiers": ["public", "site"], "roles": [],
            "derived_by": acl.DERIVED_BY_MARKER}


def source_matches(url: str, gold_sources: list[str]) -> bool:
    canonical = metadata.canonical_url(str(url or ""))
    if not canonical:
        return False
    for gold in gold_sources:
        target = metadata.canonical_url(str(gold or ""))
        if not target:
            continue
        if canonical == target or canonical.startswith(target + "/"):
            return True
    return False


def summarize(ranks: list[int | None]) -> dict:
    total = len(ranks)
    if not total:
        return {"hit@4": 0.0, "hit@10": 0.0, "mrr": 0.0, "items": 0}
    return {
        "hit@4": sum(1 for r in ranks if r is not None and r <= 4) / total,
        "hit@10": sum(1 for r in ranks if r is not None and r <= PROBE_K) / total,
        "mrr": sum(1.0 / r for r in ranks if r is not None) / total,
        "items": total,
    }


CONFIGS = {
    "vector_only": RetrievalSettings(
        keyword_weight=0.0, bm25_top_k=0, rerank_enabled=False,
        trace_enabled=False),
    "hybrid_rerank": RetrievalSettings(trace_enabled=False),
}


def run(items: list[dict], scope: dict) -> dict:
    configs: dict[str, dict] = {}
    for name, settings in CONFIGS.items():
        ranks: list[int | None] = []
        per_item = []
        for number, item in enumerate(items, start=1):
            chunks = retrieval.retrieve(
                item["question"], scope=scope, settings=settings, k=PROBE_K)
            rank = next(
                (position for position, chunk in enumerate(chunks, start=1)
                 if source_matches(chunk["url_or_path"], item["gold_sources"])),
                None)
            ranks.append(rank)
            per_item.append({
                "id": item["id"],
                "question": item["question"],
                "gold_sources": item["gold_sources"],
                "rank": rank,
                "retrieved": [chunk["url_or_path"] for chunk in chunks],
            })
            if number % 10 == 0:
                print(f"  {name}: {number}/{len(items)}", file=sys.stderr)
        configs[name] = {"summary": summarize(ranks), "per_item": per_item}
    return configs


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--golden-set", default=str(GOLDEN_SET))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    items = load_dev_answer_items(Path(args.golden_set))
    if not items:
        print("no dev answer items with gold sources", file=sys.stderr)
        return 1
    scope = probe_scope()
    generation = lancedb_store.active_generation()
    print(f"probe: {len(items)} dev items, generation {generation}, "
          f"scope site={scope.get('site')!r}, k={PROBE_K}", file=sys.stderr)

    configs = run(items, scope)

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out_path = Path(args.out) if args.out else (
        config.DATA_DIR / f"retrieval_probe_{stamp}.json")
    payload = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "golden_set": str(args.golden_set),
        "golden_set_sha256": hashlib.sha256(
            Path(args.golden_set).read_bytes()).hexdigest(),
        "generation": generation,
        "scope": scope,
        "k": PROBE_K,
        "configs": {name: {"summary": data["summary"],
                           "per_item": data["per_item"]}
                    for name, data in configs.items()},
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    header = f"{'config':<16}{'hit@4':>8}{'hit@10':>8}{'MRR':>8}"
    print(header)
    print("-" * len(header))
    for name in CONFIGS:
        summary = configs[name]["summary"]
        print(f"{name:<16}{summary['hit@4']:>8.3f}"
              f"{summary['hit@10']:>8.3f}{summary['mrr']:>8.3f}")
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
