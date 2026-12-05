"""Where does the low NDCG@10 come from: the candidate pool (retrieval), the features, or the ranker?

    python -m evaluation.diagnose --out evaluation/out --json docs/research/data/<date>/t2/diagnose.json

Uses candidates.jsonl + labels.jsonl only (no API call). One row per (query, name, price), as in
train_ranker. Reports:
  * pool ceiling: queries whose 50 candidates hold no relevant product (label >= 2) score 0 for
    EVERY ranker -- that part of the gap is retrieval, not ranking;
  * NDCG@10 per system on all queries and on queries with at least one relevant candidate;
  * per feature: share of queries where it is constant (carries no signal), and the NDCG@10 of
    ranking by that feature alone.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from evaluation.llm_judge import _cache_key
from evaluation.metrics import ndcg_at_k
from evaluation.run_eval import SYSTEMS, load_candidates

FEATURES = ["similarity", "price_low", "product_rating", "seller_rating", "free_delivery",
            "days_for_return", "warranty"]
RELEVANT = 2


def judged_pools(candidates: Path, labels: Path) -> dict[int, list[dict]]:
    judged = {}
    for line in labels.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            judged[row["key"]] = row["label"]
    pools: dict[int, list[dict]] = defaultdict(list)
    for qid, rows in load_candidates(candidates).items():
        seen = set()
        for r in sorted(rows, key=lambda r: r["ranks"]["faiss"]):
            key = _cache_key(r["query"], r)
            if key in judged and key not in seen:
                seen.add(key)
                pools[qid].append(dict(r, label=judged[key]))
    return pools


def _ndcg(rows: list[dict], order_key, k: int = 10) -> float:
    ranked = [r["label"] for r in sorted(rows, key=order_key)]
    return ndcg_at_k(ranked, k, [r["label"] for r in rows])


def diagnose(pools: dict[int, list[dict]]) -> dict:
    per_query = []
    for qid in sorted(pools):
        rows = pools[qid]
        labels = [r["label"] for r in rows]
        per_query.append({
            "qid": qid, "query": rows[0]["query"], "candidates": len(rows),
            "relevant": sum(l >= RELEVANT for l in labels), "perfect": sum(l == 3 for l in labels),
            "max_label": max(labels),
            **{f"ndcg@10_{s}": round(_ndcg(rows, lambda r, s=s: r["ranks"][s]), 4) for s in SYSTEMS},
        })
    with_rel = [q for q in per_query if q["relevant"] > 0]

    def mean(rows, key):
        return round(float(np.mean([q[key] for q in rows])), 4) if rows else None

    features = {}
    for j, name in enumerate(FEATURES):
        constant = sum(1 for rows in pools.values() if len({r["features"][j] for r in rows}) == 1)
        alone = [_ndcg(rows, lambda r, j=j: (-r["features"][j], r["ranks"]["faiss"])) for rows in pools.values()]
        features[name] = {"constant_in_queries": constant, "ndcg@10_alone": round(float(np.mean(alone)), 4)}

    return {
        "queries": len(per_query),
        "rows": sum(q["candidates"] for q in per_query),
        "queries_without_relevant_candidate": len(per_query) - len(with_rel),
        "queries_without_perfect_candidate": sum(1 for q in per_query if q["perfect"] == 0),
        "ndcg@10_all_queries": {s: mean(per_query, f"ndcg@10_{s}") for s in SYSTEMS},
        "ndcg@10_queries_with_relevant": {s: mean(with_rel, f"ndcg@10_{s}") for s in SYSTEMS},
        "features": features,
        "per_query": per_query,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("evaluation/out"))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = diagnose(judged_pools(args.out / "candidates.jsonl", args.out / "labels.jsonl"))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "per_query"}, ensure_ascii=False, indent=2))
    print("\nqueries without a relevant candidate:")
    for q in report["per_query"]:
        if q["relevant"] == 0:
            print(f"  {q['query']}  (max label {q['max_label']})")


if __name__ == "__main__":
    main()
