"""Rows to judge for the text-embedding evaluation, in the fetch_topk.py format that t18_eval.py reads.

Input: one or more pairs_to_label_<system>.jsonl (written by text_embedding_eval.py: the distinct
unlabelled (query, name, price) pairs of a system's top-10) and the read-only product export
text_embedding_judge_details.sql. Output: one JSONL row per distinct pair with exactly the fields the
T18 judge saw (fetch_topk.product_row): name, platform, final_price (float), product_rating,
review_count, description cut to 600 characters. Then label with the T18 tool in an EMPTY directory,
so the cost cap counts only the new calls:

    python -m evaluation.text_embedding_judge_rows --pairs pairs_to_label_S2.jsonl --pairs ... \
        --details judge_details.jsonl --out judge/new_pairs_top10.jsonl
    python -m evaluation.t18_eval estimate --topk judge/new_pairs_top10.jsonl --out judge --usage-ref <t18>/labels.jsonl
    python -m evaluation.t18_eval label    --topk judge/new_pairs_top10.jsonl --out judge --usage-ref ... \
        --paid --cap-usd 1.50 --env-file <.env with OPENAI_API_KEY>
    python -m evaluation.text_embedding_judge_rows merge --labels <t18>/labels.jsonl --labels judge/labels.jsonl \
        --out labels_merged.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evaluation.text_embedding_eval import pair_key, read_jsonl


def judge_rows(pairs: list[dict], details: dict[int, dict], source: str = "text_embedding_eval") -> list[dict]:
    """One row per distinct label key, in first-seen order; product fields as fetch_topk.product_row."""
    rows, seen = [], set()
    for pair in pairs:
        key = pair_key(pair["query"], pair)
        if key in seen:
            continue
        seen.add(key)
        d = details[int(pair["product_id"])]
        price = d.get("final_price")
        rows.append({"qid": len(rows) + 1, "query": pair["query"], "query_set": "queries_6cat", "source": source,
                     "rank": len(rows) + 1, "product_id": int(d["product_id"]), "name": d["name"],
                     "platform": d.get("platform"), "final_price": None if price is None else float(price),
                     "product_rating": d.get("product_rating"), "review_count": d.get("review_count"),
                     "description": (d.get("description") or "")[:600], "category_name": d.get("category_name"),
                     "product_url": d.get("product_url")})
        if pair_key(pair["query"], rows[-1]) != key:
            raise ValueError(f"name/price of product {d['product_id']} changed since the pair was listed")
    return rows


def merge_labels(paths: list[Path]) -> list[dict]:
    """Label rows of several caches, first file wins on a duplicate key (the T18 file goes first)."""
    out, seen = [], set()
    for path in paths:
        for row in read_jsonl(path):
            if row["key"] not in seen:
                seen.add(row["key"])
                out.append(row)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", nargs="?", default="rows", choices=("rows", "merge"))
    ap.add_argument("--pairs", type=Path, action="append", default=[])
    ap.add_argument("--details", type=Path)
    ap.add_argument("--labels", type=Path, action="append", default=[])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.step == "merge":
        rows = merge_labels(args.labels)
    else:
        details = {int(d["product_id"]): d for d in read_jsonl(args.details)}
        rows = judge_rows([p for path in args.pairs for p in read_jsonl(path)], details)
    with args.out.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({"step": args.step, "rows": len(rows), "out": str(args.out)}))


if __name__ == "__main__":
    main()
