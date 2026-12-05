"""Draw the (query, product) pairs a PERSON grades, to check the LLM judge (T2 step 3, E1).

    python -m evaluation.sample_human_pairs --candidates evaluation/out/candidates.jsonl \
        --out evaluation/human_labels.csv

Per query: `top` pairs from the FAISS top-10 and `rest` pairs from ranks 11+, so the set holds
both likely-relevant and likely-irrelevant products; duplicate product names count once.
Same candidates + same seed -> same file. Draw it AFTER the database clean-up (T4) and the FAISS
rebuild, otherwise the pairs point at listings that are about to be removed.
The `label` column is left EMPTY: a person fills it with 0-3 using the scale in llm_judge.py.
Never fill it automatically.
"""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

from evaluation.run_eval import load_candidates

FIELDS = ["query", "product_id", "label", "name", "platform", "final_price", "faiss_rank"]


def sample_pairs(by_query: dict[int, list[dict]], top: int = 2, rest: int = 3, seed: int = 42) -> list[dict]:
    rng = random.Random(seed)
    out = []
    for qid in sorted(by_query):
        rows = sorted(by_query[qid], key=lambda r: (r["ranks"]["faiss"], r["product_id"]))
        # one row per product name: duplicate listings would make the person grade the same item twice
        seen, unique = set(), []
        for r in rows:
            name = " ".join((r.get("name") or "").lower().split())
            if name not in seen:
                seen.add(name)
                unique.append(r)
        head = [r for r in unique if r["ranks"]["faiss"] <= 10]
        tail = [r for r in unique if r["ranks"]["faiss"] > 10]
        picked = rng.sample(head, min(top, len(head))) + rng.sample(tail, min(rest, len(tail)))
        for r in sorted(picked, key=lambda r: r["ranks"]["faiss"]):
            out.append({
                "query": r["query"],
                "product_id": r["product_id"],
                "label": "",
                "name": r.get("name") or "",
                "platform": r.get("platform") or "",
                "final_price": r.get("final_price") or "",
                "faiss_rank": r["ranks"]["faiss"],
            })
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=Path, default=Path("evaluation/out/candidates.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("evaluation/human_labels.csv"))
    parser.add_argument("--top", type=int, default=2)
    parser.add_argument("--rest", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} already exists: it may hold a person's labels. Move it first.")
    pairs = sample_pairs(load_candidates(args.candidates), args.top, args.rest, args.seed)
    with args.out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(pairs)
    print(f"wrote {len(pairs)} pairs to {args.out} (seed={args.seed}); fill the label column by hand")


if __name__ == "__main__":
    main()
