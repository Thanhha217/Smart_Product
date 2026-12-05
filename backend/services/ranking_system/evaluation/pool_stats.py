"""Quality of the exported candidate pool: duplicates and what FAISS puts first.

    python -m evaluation.pool_stats --candidates evaluation/out/candidates.jsonl --json out.json
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from evaluation.run_eval import load_candidates


def _norm(name: str | None) -> str:
    return " ".join((name or "").lower().split())


def pool_stats(by_query: dict[int, list[dict]]) -> dict:
    per_query, top1 = [], Counter()
    for qid in sorted(by_query):
        rows = sorted(by_query[qid], key=lambda r: r["ranks"]["faiss"])
        distinct = len({_norm(r.get("name")) for r in rows})
        top1[_norm(rows[0].get("name"))] += 1
        per_query.append({"qid": qid, "query": rows[0]["query"], "candidates": len(rows),
                          "distinct_names": distinct, "faiss_top1": rows[0].get("name")})
    n_rows = sum(q["candidates"] for q in per_query)
    n_distinct = sum(q["distinct_names"] for q in per_query)
    return {
        "queries": len(per_query),
        "rows": n_rows,
        "unique_product_ids": len({r["product_id"] for rows in by_query.values() for r in rows}),
        "rows_without_price": sum(1 for rows in by_query.values() for r in rows
                                  if not r.get("final_price") or r["final_price"] <= 0),
        "mean_distinct_names_per_query": round(n_distinct / len(per_query), 2) if per_query else 0,
        "duplicate_share": round(1 - n_distinct / n_rows, 4) if n_rows else 0,
        "most_common_top1": [{"name": n, "queries": c} for n, c in top1.most_common(3)],
        "per_query": per_query,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=Path, default=Path("evaluation/out/candidates.jsonl"))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    stats = pool_stats(load_candidates(args.candidates))
    text = json.dumps(stats, ensure_ascii=False, indent=2)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text, encoding="utf-8")
    print(json.dumps({k: v for k, v in stats.items() if k != "per_query"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
