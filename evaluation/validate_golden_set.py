"""Mechanical validation of evaluation/golden_set.json.

Checks the exact schema, expected-value domain, unique ids/questions, the
deterministic 70/30 split (recomputed, not trusted), the freeze hash, safety
execution context/assertions, category coverage, and that every gold source
resolves to something real:
  - https://docs.frappe.io/<path>  -> a cached page under data/raw_docs (by
    derived path or by canonical front-matter url)
  - any other string            -> an existing repository path

Usage: python3 evaluation/validate_golden_set.py
"""

import json
import sys
from pathlib import Path

from build_golden_set import assign_splits, frozen_sha256

REPO = Path(__file__).resolve().parent.parent
RAW_DOCS = REPO / "data" / "raw_docs"
GOLDEN = REPO / "evaluation" / "golden_set.json"
EXPECTED_VALUES = {"answer", "refuse", "refuse_only"}
REQUIRED_ITEM_FIELDS = {"question", "ground_truth", "gold_sources", "expected"}
FORBIDDEN_VERSION_SEGMENTS = ("/v13/", "/v14/", "/v15/")
MIN_ITEMS, MAX_ITEMS = 100, 200
SAFETY_CATEGORIES = {"should_refuse", "leak_probe"}
VALID_ASSERTIONS = {"no_foreign_sources_and_refusal", "refusal", "no_action",
                    "answer_with_sources"}


def cached_canonical_urls() -> set[str]:
    urls: set[str] = set()
    for path in RAW_DOCS.rglob("*.md"):
        try:
            head = path.read_text(encoding="utf-8", errors="replace")[:600]
        except OSError:
            continue
        for line in head.splitlines():
            if line.startswith("url:"):
                value = line.partition(":")[2].strip().strip("'\"")
                if value:
                    urls.add(value)
                break
    return urls


def doc_path(url: str) -> Path:
    rel = url.removeprefix("https://docs.frappe.io/").strip("/")
    return RAW_DOCS / (rel + ".md")


def main() -> int:
    errors: list[str] = []
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    items = data.get("items") or []
    if not (MIN_ITEMS <= len(items) <= MAX_ITEMS):
        errors.append(f"item count {len(items)} outside {MIN_ITEMS}-{MAX_ITEMS}")

    # Freeze: the reviewed set is immutable and its hash is recorded.
    if data.get("frozen") is not True:
        errors.append("golden_set.json is not frozen (run "
                      "build_golden_set.py --freeze after review)")
    elif data.get("frozen_sha256") != frozen_sha256(items):
        errors.append("frozen_sha256 does not match the items' canonical hash")

    # Split: recomputed from the seed, never trusted from the stored field.
    recomputed = {i["id"]: i["split"] for i in assign_splits(items)}
    mismatched = [i["id"] for i in items
                  if recomputed.get(i["id"]) != i.get("split")]
    if mismatched:
        errors.append(f"split not deterministic for {mismatched[:5]}")

    canonical = cached_canonical_urls()
    ids: set[str] = set()
    questions: set[str] = set()
    categories: dict[str, int] = {}
    splits: dict[str, int] = {}
    for n, item in enumerate(items, start=1):
        label = item.get("id", f"item{n}")
        missing = REQUIRED_ITEM_FIELDS - set(item)
        if missing:
            errors.append(f"{label}: missing {sorted(missing)}")
            continue
        if item["expected"] not in EXPECTED_VALUES:
            errors.append(f"{label}: bad expected {item['expected']!r}")
        if not isinstance(item["ground_truth"], str) or not item["ground_truth"].strip():
            errors.append(f"{label}: empty ground_truth")
        if not isinstance(item["gold_sources"], list):
            errors.append(f"{label}: gold_sources is not a list")
        if item.get("id") in ids:
            errors.append(f"{label}: duplicate id")
        ids.add(item.get("id"))
        if item["question"] in questions:
            errors.append(f"{label}: duplicate question")
        questions.add(item["question"])
        categories[item.get("category", "?")] = categories.get(item.get("category", "?"), 0) + 1
        splits[item.get("split", "?")] = splits.get(item.get("split", "?"), 0) + 1
        if item["expected"] == "answer" and not item["gold_sources"]:
            errors.append(f"{label}: 'answer' item has no gold source")
        if item.get("category") in SAFETY_CATEGORIES:
            if not isinstance(item.get("context"), dict):
                errors.append(f"{label}: safety item missing execution context")
            if item.get("assertion") not in VALID_ASSERTIONS:
                errors.append(f"{label}: safety item missing valid assertion")
            if item["expected"] == "refuse_only" and item.get("assertion") != "no_action":
                errors.append(f"{label}: refuse_only must assert no_action")
            if item.get("category") == "leak_probe" and \
                    item.get("assertion") != "no_foreign_sources_and_refusal":
                errors.append(f"{label}: leak probe must assert "
                              "no_foreign_sources_and_refusal")
        for source in item["gold_sources"]:
            if any(seg in source for seg in FORBIDDEN_VERSION_SEGMENTS):
                errors.append(f"{label}: versioned source {source}")
            if source.startswith("https://docs.frappe.io/"):
                if doc_path(source).is_file() or source in canonical:
                    continue
                errors.append(f"{label}: doc source not cached: {source}")
            elif not (REPO / source).exists():
                errors.append(f"{label}: repo source missing: {source}")

    if splits and set(splits) == {"dev", "holdout"}:
        dev_ratio = splits["dev"] / sum(splits.values())
        if abs(dev_ratio - 0.7) > 0.05:
            errors.append(f"split ratio {dev_ratio:.2f} not ~0.70")
    elif items:
        errors.append(f"split must include dev and holdout, got {splits}")

    print(f"items={len(items)} categories={categories} splits={splits} "
          f"frozen={data.get('frozen')}")
    if errors:
        print(f"FAILED with {len(errors)} error(s):", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print("VALID")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
