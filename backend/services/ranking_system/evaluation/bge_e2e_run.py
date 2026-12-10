"""End-to-end offline run of the ranker on the 39 T18 queries, current FAISS mode vs RANKER_MODE=bge.

Calls the ranker code directly (ranker.query_ranking_system / ranker._query_bge, the real CO2 RRF on
product.co2e_kg from the database), with no API call and no running service changed. Run it in a
throwaway container on the stack's network (database read only, clip-provider for the FAISS mode):

    python -m evaluation.bge_e2e_run --out <dir> --limit 12 [--variants F0_faiss,B50,...]

Variants (top `limit` per query, limit 12 = the T18 /query capture):
    F0_faiss      current mode: CLIP text FAISS top-`limit` -> CatBoost 7 features + name boosts -> CO2 RRF
    B50/B30/B20   bge-m3 -> bge-reranker-v2-m3 over the first N priced candidates -> first `limit`
                  -> CO2 RRF (ranker._query_bge, the production path)
    B50_no_co2    as B50 without the CO2 RRF (reranker order only)
    B50_catboost  as B50, but the relevance before the CO2 RRF is CatBoost (7 features, the similarity
                  feature = reranker score in [0, 1]) + name boosts, the current model unchanged
    D_catboost    bge-m3 dense top-`limit` (priced) -> CatBoost with similarity = (cosine + 1) / 2, as
                  the FAISS mode gives it -> CO2 RRF (CLIP replaced by bge-m3, no reranker)

Writes run_<variant>.jsonl (query, rank, product_id; scored by evaluation.text_embedding_eval) and
timings.json (wall time per query; kept apart so two runs can be compared with cmp).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import time
from pathlib import Path

import numpy as np

ALL_VARIANTS = ("F0_faiss", "B50", "B30", "B20", "B50_no_co2", "B50_catboost", "D_catboost")


def to_unit(scores) -> np.ndarray:
    """Reranker scores as a [0, 1] similarity (sigmoid when the model returned logits)."""
    s = np.asarray(scores, dtype=float)
    if s.size and (s.min() < 0.0 or s.max() > 1.0):
        s = 1.0 / (1.0 + np.exp(-s))
    return s


def write_run(path: Path, system: str, rows: dict[str, list[int]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for query, ids in rows.items():
            for rank, pid in enumerate(ids, 1):
                f.write(json.dumps({"system": system, "query": query, "rank": rank, "product_id": int(pid)},
                                   ensure_ascii=False) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--variants", default=",".join(ALL_VARIANTS))
    args = ap.parse_args()
    variants = [v for v in args.variants.split(",") if v]
    unknown = set(variants) - set(ALL_VARIANTS)
    if unknown:
        raise SystemExit(f"unknown variants {sorted(unknown)}")

    import torch
    torch.manual_seed(42)
    torch.use_deterministic_algorithms(True, warn_only=True)

    import bge_retrieval as br
    import ranker
    from evaluation.text_embedding_eval import load_queries
    from product_featurer import compute_features
    from product_searcher import get_products_from_ids

    queries = load_queries()
    cfg = br.BgeConfig.from_env()
    retr = None
    if any(v != "F0_faiss" for v in variants):
        retr = br.BgeRetriever(cfg).load()
    args.out.mkdir(parents=True, exist_ok=True)
    timings: dict[str, dict[str, float]] = {}
    meta = {"limit": args.limit, "queries": len(queries), "variants": variants,
            "torch": torch.__version__, "bge_device": retr.device if retr else None,
            "bge_dtype": retr.dtype if retr else None,
            "embed": f"{cfg.embed_model}@{cfg.embed_revision}", "rerank": f"{cfg.rerank_model}@{cfg.rerank_revision}",
            "index": cfg.index_path, "index_meta": {k: v for k, v in (retr.meta or {}).items()} if retr else None,
            "rrf": {"k": ranker.RRF_K, "carbon_weight": ranker.CARBON_RRF_WEIGHT}}

    def catboost_rrf(query, products, similarity):
        feats = compute_features(products, np.asarray(similarity, dtype=float))
        scores = ranker.new_ranker.predict(feats) + ranker._build_name_boosts(query, products)
        order = list(ranker._rrf_fuse(scores, ranker._carbon_values(products)))
        return [int(products[i].product_id) for i in order]

    for variant in variants:
        rows: dict[str, list[int]] = {}
        times: dict[str, float] = {}
        if retr is not None and variant[:1] == "B":
            n = int(variant[1:3])
            retr.cfg = dataclasses.replace(cfg, top_n=n)

        def run_one(q):
            if variant == "F0_faiss":
                ranker.RANKER_MODE = "faiss"
                return ranker.query_ranking_system(q, args.limit)[0]
            if variant in ("B50", "B30", "B20"):
                return ranker._query_bge(q, args.limit, retriever=retr)[0]
            if variant == "B50_no_co2":
                products, _, _ = br.rank_text_query(retr, q, args.limit, get_products_from_ids, ranker._bge_documents)
                return [int(p.product_id) for p in products]
            if variant == "B50_catboost":
                products, _, info = br.rank_text_query(retr, q, args.limit, get_products_from_ids, ranker._bge_documents)
                return catboost_rrf(q, products, to_unit(info["rerank_scores"]))
            hits = retr.dense(q, args.limit * br.OVERFETCH)            # D_catboost
            products = br.priced_in_order([p for p, _ in hits], list(get_products_from_ids([p for p, _ in hits])),
                                          args.limit)
            cos = dict(hits)
            return catboost_rrf(q, products, [(cos[int(p.product_id)] + 1) / 2 for p in products])

        run_one(queries[0])            # warm-up, not timed (first CUDA kernels, connection pools)
        for q in queries:
            t0 = time.perf_counter()
            ids = run_one(q)
            times[q] = round((time.perf_counter() - t0) * 1000, 1)
            rows[q] = [int(i) for i in ids]
        write_run(args.out / f"run_{variant}.jsonl", variant, rows)
        timings[variant] = times
        vals = np.asarray(list(times.values()))
        print(f"{variant}: p50 {np.percentile(vals, 50):.0f} ms, p95 {np.percentile(vals, 95):.0f} ms", flush=True)
    (args.out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    summary = {v: {"p50_ms": round(float(np.percentile(list(t.values()), 50)), 1),
                   "p95_ms": round(float(np.percentile(list(t.values()), 95)), 1)} for v, t in timings.items()}
    (args.out / "timings.json").write_text(json.dumps({"summary": summary, "per_query": timings},
                                                      ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
