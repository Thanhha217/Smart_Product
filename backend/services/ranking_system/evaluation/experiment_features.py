"""Compare feature sets for the ranker on the same GroupKFold folds (offline, no API call).

    python -m evaluation.experiment_features --out evaluation/out --json <file>

Variants:
    base7          the 7 production features
    base7+query    + category_match, brand_match, term_overlap, in_budget (query_features.py)
    live3+query    similarity, price, product rating + the 4 query features
                   (drops seller_rating / days_for_return / warranty, constant in ~all queries)
Reports NDCG@10 per fold, mean +/- std, and a paired randomization test per query vs base7.
Same CatBoost parameters and seed as train_ranker.py.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import catboost
import numpy as np
from sklearn.model_selection import GroupKFold

from evaluation.diagnose import judged_pools
from evaluation.metrics import ndcg_at_k, paired_randomization_test
from evaluation.query_features import query_features
from rrf import _rrf_fuse

PARAMS = dict(iterations=500, learning_rate=0.05, depth=6, loss_function="YetiRank",
              eval_metric="NDCG:top=10", random_seed=42, verbose=False)
VARIANTS = {
    "base7": lambda base, qf: base,
    "base7+query": lambda base, qf: base + qf,
    "live3+query": lambda base, qf: base[:3] + qf,
}


def matrices(pools):
    rows = [(qid, r) for qid in sorted(pools) for r in pools[qid]]
    groups = np.array([qid for qid, _ in rows])
    y = np.array([r["label"] for _, r in rows], dtype=float)
    qf = [query_features(r["query"], r.get("name"), r.get("final_price")) for _, r in rows]
    X = {name: np.array([build(r["features"], f) for (_, r), f in zip(rows, qf)], dtype=float)
         for name, build in VARIANTS.items()}
    return X, y, groups


def co2_values(pools) -> np.ndarray:
    """kg CO2e per row in matrices() order (NaN when not estimated), for the live CO2 RRF."""
    return np.array([np.nan if r.get("co2e_kg") is None else float(r["co2e_kg"])
                     for qid in sorted(pools) for r in pools[qid]], dtype=float)


def cross_validate(X, y, groups, folds=5, co2=None):
    """GroupKFold CV. With `co2`, also returns each query's label order after the live CO2 RRF
    (rrf._rrf_fuse: relevance rank + 0.2 x CO2 rank), i.e. the order the site serves."""
    fold_scores, per_query, ranked, ranked_co2 = [], {}, {}, {}
    for tr, te in GroupKFold(n_splits=folds).split(X, y, groups):
        tr = tr[np.argsort(groups[tr], kind="stable")]
        te = te[np.argsort(groups[te], kind="stable")]
        model = catboost.CatBoostRanker(**PARAMS)
        model.fit(catboost.Pool(X[tr], y[tr], group_id=groups[tr]))
        scores = model.predict(X[te])
        fold = []
        for g in np.unique(groups[te]):
            m = groups[te] == g
            order = np.argsort(-scores[m], kind="stable")
            ranked[int(g)] = [int(v) for v in y[te][m][order]]
            per_query[int(g)] = ndcg_at_k(list(y[te][m][order]), 10, list(y[te][m]))
            fold.append(per_query[int(g)])
            if co2 is not None:
                fused = _rrf_fuse(scores[m], co2[te][m])
                ranked_co2[int(g)] = [int(v) for v in y[te][m][fused]]
        fold_scores.append(float(np.mean(fold)))
    if co2 is not None:
        return fold_scores, per_query, ranked, ranked_co2
    return fold_scores, per_query, ranked


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("evaluation/out"))
    parser.add_argument("--json", type=Path)
    parser.add_argument("--dump-top", type=Path, help="write each variant's cross-validated label order per query")
    parser.add_argument("--tag", default="", help="prefix for variant names in --dump-top (e.g. the pool name)")
    args = parser.parse_args()
    pools = judged_pools(args.out / "candidates.jsonl", args.out / "labels.jsonl")
    X, y, groups = matrices(pools)
    co2 = co2_values(pools)
    has_relevant = {qid for qid, rows in pools.items() if any(r["label"] >= 2 for r in rows)}

    query_of = {qid: rows[0]["query"] for qid, rows in pools.items()}
    results, base_q, dumped = {}, None, {}
    for name in VARIANTS:
        folds, per_query, ranked, ranked_co2 = cross_validate(X[name], y, groups, co2=co2)
        dumped[f"{args.tag}{name}"] = {query_of[q]: labels for q, labels in ranked.items()}
        dumped[f"{args.tag}{name}+co2rrf"] = {query_of[q]: labels for q, labels in ranked_co2.items()}
        qids = sorted(per_query)
        rel = [per_query[q] for q in qids if q in has_relevant]
        results[name] = {
            "features": X[name].shape[1],
            "ndcg@10_mean": round(float(np.mean(folds)), 4), "ndcg@10_std": round(float(np.std(folds)), 4),
            "folds": [round(f, 4) for f in folds],
            "ndcg@10_queries_with_relevant": round(float(np.mean(rel)), 4),
        }
        if name == "base7":
            base_q = per_query
        else:
            results[name]["p_value_vs_base7"] = round(paired_randomization_test(
                [per_query[q] for q in qids], [base_q[q] for q in qids]), 4)
        print(name, json.dumps(results[name]))
    report = {"rows": int(len(y)), "queries": int(len(np.unique(groups))),
              "queries_with_relevant": len(has_relevant), "params": PARAMS, "variants": results}
    if args.json:
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.dump_top:
        args.dump_top.write_text(json.dumps(dumped, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
