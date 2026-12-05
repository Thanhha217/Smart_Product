"""Hybrid candidate pool (experiment): FAISS (semantic) + db-search (keyword / category) fused by RRF.

Runs INSIDE the ranking-system container (FAISS + Postgres + db-search reachable):

    python -m evaluation.export_hybrid --queries evaluation/queries_6cat.txt --out evaluation/outh/candidates.jsonl

For each query:
  semantic  FAISS top-`pool` on the CLIP text embedding (price > 0), as export_candidates.py
  lexical   db-search /search (the Find page search: category/brand/budget understood from the text,
            remaining words must appear in the name), has_price=true, relevance order. If that
            returns nothing, the same search WITHOUT the free words (category/brand/budget only).
  hybrid    reciprocal rank fusion, score = sum 1/(k + rank) over the lists holding the product;
            the top `pool` products form the candidate pool.
Every candidate gets the 7 production features; its cosine similarity is recomputed from the
FAISS vector (NaN when the product has no vector -- CatBoost treats it as missing).
Rows keep the export_candidates.py schema; `ranks` adds "lexical" and "hybrid" (absent from a
list = rank 1000 + position).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np
import requests

from product_embeddings import create_text_embedding
from product_featurer import compute_features
from product_searcher import _load_faiss, get_products_from_ids, get_similar_products_indices
from evaluation.fusion import rrf
from ranker import _build_name_boosts, _rrf_fuse, new_ranker

DB_SEARCH_URL = os.environ.get("DB_SEARCH_URL", "http://smartproductfinder-db-search:8061")
ABSENT = 1000


def lexical_ids(query: str, n: int) -> tuple[list[int], str]:
    def fetch(params: dict) -> list[int]:
        ids: list[int] = []
        page = 1
        while len(ids) < n:
            data = requests.get(f"{DB_SEARCH_URL}/search", params={**params, "has_price": "true", "page": page,
                                                                    "page_size": 48}, timeout=60).json()
            items = data.get("items") or []
            ids += [int(it["product_id"]) for it in items]
            if len(items) < 48:
                break
            page += 1
        return ids[:n]

    ids = fetch({"q": query})
    if ids:
        return ids, "query"
    understood = requests.get(f"{DB_SEARCH_URL}/search", params={"q": query, "page_size": 1},
                              timeout=60).json().get("understood") or {}
    params = {k: understood[k] for k in ("category", "brand", "min_price", "max_price") if understood.get(k)}
    return (fetch(params), "understood_only") if params else ([], "none")


def cosine(index, query_vec: np.ndarray, pid: int) -> float:
    try:
        vec = index.reconstruct(int(pid))
    except Exception:
        return float("nan")
    vec = vec / (np.linalg.norm(vec) or 1.0)
    return float(np.dot(query_vec.reshape(-1), vec))


def export(queries: list[str], pool: int, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    text_index, _ = _load_faiss()
    summary = []
    with out.open("w", encoding="utf-8") as f:
        for qid, query in enumerate(queries, 1):
            qvec = create_text_embedding(query)
            idx, _ = get_similar_products_indices(qvec, pool)
            sem_ids = [int(i) for i in idx[0] if int(i) >= 0]
            sem_products = {int(p.product_id): p for p in get_products_from_ids(sem_ids)}
            sem_ids = [i for i in sem_ids if i in sem_products and sem_products[i].final_price
                       and sem_products[i].final_price > 0]
            lex_ids, lex_mode = lexical_ids(query, pool)
            fused = rrf([sem_ids, lex_ids])[:pool]
            products = {int(p.product_id): p for p in get_products_from_ids(fused)}
            products_list = [products[i] for i in fused if i in products and products[i].final_price
                             and products[i].final_price > 0]
            if len(products_list) < 2:
                continue
            similarity = np.array([cosine(text_index, qvec, int(p.product_id)) for p in products_list])
            features = compute_features(products_list, np.nan_to_num(similarity, nan=0.0))
            features[:, 0] = similarity          # keep NaN for products without a vector
            cat_scores = new_ranker.predict(features) + _build_name_boosts(query, products_list)
            co2 = np.array([p.co2e_kg if p.co2e_kg is not None else np.nan for p in products_list], dtype=float)
            cat_rank = {int(i): r for r, i in enumerate(np.argsort(-cat_scores, kind="stable"), 1)}
            rrf_rank = {int(i): r for r, i in enumerate(_rrf_fuse(cat_scores, co2), 1)}
            sem_pos = {pid: r for r, pid in enumerate(sem_ids, 1)}
            lex_pos = {pid: r for r, pid in enumerate(lex_ids, 1)}
            for i, p in enumerate(products_list):
                pid = int(p.product_id)
                f.write(json.dumps({
                    "qid": qid, "query": query, "product_id": pid, "name": p.product_name,
                    "platform": p.platform_name, "final_price": p.final_price,
                    "product_rating": p.product_rating, "review_count": p.review_count,
                    "description": (p.description or "")[:600], "co2e_kg": p.co2e_kg,
                    "features": [None if np.isnan(x) else round(float(x), 4) for x in features[i]],
                    "ranks": {"faiss": sem_pos.get(pid, ABSENT + i), "lexical": lex_pos.get(pid, ABSENT + i),
                              "hybrid": i + 1, "catboost": cat_rank[i], "catboost_rrf": rrf_rank[i]},
                }, ensure_ascii=False) + "\n")
            summary.append({"query": query, "semantic": len(sem_ids), "lexical": len(lex_ids),
                            "lexical_mode": lex_mode, "pool": len(products_list),
                            "no_vector": int(np.isnan(similarity).sum())})
            print(f"[{qid}/{len(queries)}] {query}: faiss {len(sem_ids)}, lexical {len(lex_ids)} ({lex_mode}), "
                  f"pool {len(products_list)}, no vector {summary[-1]['no_vector']}", flush=True)
    out.with_name("export_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", type=Path, default=Path("evaluation/queries_6cat.txt"))
    parser.add_argument("--pool", type=int, default=50)
    parser.add_argument("--out", type=Path, default=Path("evaluation/outh/candidates.jsonl"))
    args = parser.parse_args()
    queries = [q.strip() for q in args.queries.read_text(encoding="utf-8").splitlines() if q.strip()]
    export(queries, args.pool, args.out)


if __name__ == "__main__":
    main()
