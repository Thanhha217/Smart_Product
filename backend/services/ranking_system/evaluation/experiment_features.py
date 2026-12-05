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


def cross_validate(X, y, groups, folds=5):
    fold_scores, per_query = [], {}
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
            per_query[int(g)] = ndcg_at_k(list(y[te][m][order]), 10, list(y[te][m]))
            fold.append(per_query[int(g)])
        fold_scores.append(float(np.mean(fold)))
    return fold_scores, per_query


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("evaluation/out"))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    pools = judged_pools(args.out / "candidates.jsonl", args.out / "labels.jsonl")
    X, y, groups = matrices(pools)
    has_relevant = {qid for qid, rows in pools.items() if any(r["label"] >= 2 for r in rows)}

    results, base_q = {}, None
    for name in VARIANTS:
        folds, per_query = cross_validate(X[name], y, groups)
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


if __name__ == "__main__":
    main()
