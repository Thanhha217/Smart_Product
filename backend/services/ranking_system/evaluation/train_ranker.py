"""Retrain CatBoost on LLM-judged labels with a leakage-free, query-grouped CV.

The old notebook reported ~95 % because (1) augmented copies of the same query
could land in both train and test, and (2) 1/3 of the rows were synthetic
"garbage" negatives that are trivially separable.  Here:

* labels come from the Claude judge (labels.jsonl via run_eval.py),
* only real FAISS candidates are used (no synthetic rows),
* GroupKFold on the query id -> a query is never in train and test at once,
* NDCG@10 is reported per fold, not classification accuracy.

* each fold also scores the RUNNING model (--old) on the same test queries, so the new model
  replaces it only if its mean NDCG@10 is not lower AND a person has graded the whole check set
  (--human, see gate.py). Note: the old model was trained on query_list.txt, so when the
  evaluation uses those queries the comparison favours the old model.

    python -m evaluation.train_ranker --out evaluation/out --human evaluation/human_labels.csv \
        --save models/catboost_ranker_model.txt

Hybrid ranker (RANKER_MODE=hybrid, 11 features, GPT-5 labels only by project decision):

    python -m evaluation.train_ranker --out evaluation/outh --features base7+query --rank-key hybrid \
        --skip-human-check --save models/catboost_ranker_hybrid.txt
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import catboost
import numpy as np
from sklearn.model_selection import GroupKFold

from evaluation.gate import human_label_status, replacement_decision
from evaluation.llm_judge import _cache_key
from evaluation.metrics import ndcg_at_k
from evaluation.query_features import query_features
from evaluation.run_eval import load_candidates


FEATURE_SETS = ("base7", "base7+query")
BASE_FEATURES = 7


def build_matrix(candidates: Path, labels: Path, rank_key: str = "faiss", feature_set: str = "base7",
                 baseline_keys: tuple[str, ...] = ()):
    """One row per judged (query, product name, price): duplicate listings of the same product are a
    data defect (T4) and would weight that product several times, so only the first (by `rank_key`)
    is kept. feature_set "base7+query" appends the 4 query-match features (hybrid model, 11 columns);
    a missing similarity (product without a vector) stays NaN, as in the live hybrid ranker."""
    if feature_set not in FEATURE_SETS:
        raise ValueError(f"feature_set must be one of {FEATURE_SETS}")
    judged = {}
    for line in labels.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            judged[row["key"]] = row["label"]
    X, y, groups = [], [], []
    baselines: dict[str, list[float]] = {k: [] for k in baseline_keys}
    for qid, rows in sorted(load_candidates(candidates).items()):
        seen = set()
        for r in sorted(rows, key=lambda r: r["ranks"][rank_key]):
            key = _cache_key(r["query"], r)
            if key in judged and key not in seen:
                seen.add(key)
                features = [np.nan if v is None else v for v in r["features"]]
                if feature_set == "base7+query":
                    features += query_features(r["query"], r.get("name"), r.get("final_price"))
                X.append(features)
                y.append(judged[key])
                groups.append(qid)
                for k in baseline_keys:
                    baselines[k].append(-float(r["ranks"][k]))    # higher = better, like a model score
    out = (np.asarray(X, dtype=float), np.asarray(y, dtype=float), np.asarray(groups))
    if baseline_keys:
        return out + ({k: np.asarray(v) for k, v in baselines.items()},)
    return out


def ndcg_by_query(scores, y, groups, k=10) -> dict:
    """{query id: NDCG@k} when the rows of each query are ordered by `scores` (ideal = that query's rows)."""
    out = {}
    for g in np.unique(groups):
        mask = groups == g
        order = np.argsort(-scores[mask], kind="stable")
        out[int(g)] = ndcg_at_k(list(y[mask][order]), k, list(y[mask]))
    return out


def old_model_columns(old_model, n_columns: int) -> int:
    """How many leading feature columns the old model reads: all of them when its feature count matches
    (hybrid model, 11), else the 7 production features."""
    names = getattr(old_model, "feature_names_", None) or []
    return n_columns if len(names) == n_columns else BASE_FEATURES


def _system_summary(per_query: dict) -> dict:
    """Mean NDCG@10 over all test queries (each query is tested once) + paired tests vs the new model."""
    from evaluation.metrics import paired_randomization_test
    queries = sorted(per_query["new"])
    out = {}
    for name, scores in per_query.items():
        values = [scores[q] for q in queries]
        out[name] = {"ndcg@10_mean_over_queries": round(float(np.mean(values)), 4)}
        if name != "new":
            new = [per_query["new"][q] for q in queries]
            out[name]["p_value_vs_new"] = round(paired_randomization_test(new, values), 4)
            out[name]["new_better_worse_equal"] = [int(sum(a > b + 1e-12 for a, b in zip(new, values))),
                                                   int(sum(a < b - 1e-12 for a, b in zip(new, values))),
                                                   int(sum(abs(a - b) <= 1e-12 for a, b in zip(new, values)))]
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("evaluation/out"))
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--save", type=Path, help="write the model trained on all data here (only if the gate passes)")
    parser.add_argument("--old", type=Path, default=Path("models/catboost_ranker_model.txt"),
                        help="the running model, scored on the same folds")
    parser.add_argument("--human", type=Path, help="person-graded check set (evaluation/human_labels.csv)")
    parser.add_argument("--features", choices=FEATURE_SETS, default="base7",
                        help="base7 = live FAISS ranker; base7+query = hybrid ranker (11 features)")
    parser.add_argument("--rank-key", default="faiss",
                        help="candidate order used to keep one row per duplicate (faiss, or hybrid for export_hybrid pools)")
    parser.add_argument("--baseline", action="append", default=[],
                        help="candidate rank key scored on the same folds as a fixed order (e.g. catboost_rrf = "
                             "the deployed order, faiss); adds per-query paired tests")
    parser.add_argument("--candidates", type=Path, help="default <out>/candidates.jsonl")
    parser.add_argument("--labels", type=Path, help="default <out>/labels.jsonl")
    parser.add_argument("--skip-human-check", action="store_true",
                        help="project decision 05/12/2026: accept GPT-5 labels without the person-graded set "
                             "(the waiver is written into train_cv.json)")
    args = parser.parse_args()

    built = build_matrix(args.candidates or args.out / "candidates.jsonl", args.labels or args.out / "labels.jsonl",
                         rank_key=args.rank_key, feature_set=args.features, baseline_keys=tuple(args.baseline))
    X, y, groups = built[:3]
    baseline_scores = built[3] if args.baseline else {}
    per_query = {"new": {}, "old": {}, **{f"order:{k}": {} for k in args.baseline}}
    baseline_folds: dict[str, list[float]] = {}
    params = dict(iterations=500, learning_rate=0.05, depth=6, loss_function="YetiRank",
                  eval_metric="NDCG:top=10", random_seed=42, verbose=False)
    old_model = catboost.CatBoost()
    old_model.load_model(str(args.old))
    old_cols = old_model_columns(old_model, X.shape[1])

    fold_scores, old_scores = [], []
    for fold, (tr, te) in enumerate(GroupKFold(n_splits=args.folds).split(X, y, groups), 1):
        order_tr, order_te = np.argsort(groups[tr], kind="stable"), np.argsort(groups[te], kind="stable")
        tr, te = tr[order_tr], te[order_te]
        model = catboost.CatBoostRanker(**params)
        model.fit(catboost.Pool(X[tr], y[tr], group_id=groups[tr]))
        new_q = ndcg_by_query(model.predict(X[te]), y[te], groups[te])
        old_q = ndcg_by_query(old_model.predict(X[te][:, :old_cols]), y[te], groups[te])
        per_query["new"].update(new_q)
        per_query["old"].update(old_q)
        for k in args.baseline:
            base_q = ndcg_by_query(baseline_scores[k][te], y[te], groups[te])
            per_query[f"order:{k}"].update(base_q)
            baseline_folds.setdefault(k, []).append(float(np.mean(list(base_q.values()))))
        fold_scores.append(float(np.mean(list(new_q.values()))))
        old_scores.append(float(np.mean(list(old_q.values()))))
        print(f"fold {fold}: NDCG@10 new = {fold_scores[-1]:.4f}, old = {old_scores[-1]:.4f} "
              f"({len(new_q)} test queries)")

    human = human_label_status(args.human)
    replace, reason = replacement_decision(fold_scores, old_scores, human,
                                           require_human=not args.skip_human_check)
    report = {"ndcg@10_mean": float(np.mean(fold_scores)), "ndcg@10_std": float(np.std(fold_scores)),
              "folds": fold_scores, "features": args.features, "n_features": int(X.shape[1]),
              "rank_key": args.rank_key, "human_check_required": not args.skip_human_check,
              "old_model": {"path": str(args.old), "ndcg@10_mean": float(np.mean(old_scores)),
                            "ndcg@10_std": float(np.std(old_scores)), "folds": old_scores},
              "n_rows": int(len(y)), "n_queries": int(len(np.unique(groups))),
              "params": params, "human_labels": human, "old_model_columns": old_cols,
              "per_query_ndcg@10": {name: {str(q): round(v, 4) for q, v in sorted(d.items())}
                                    for name, d in per_query.items()},
              "systems": _system_summary(per_query),
              "baseline_orders": {k: {"ndcg@10_mean": float(np.mean(v)), "ndcg@10_std": float(np.std(v)), "folds": v}
                                  for k, v in baseline_folds.items()},
              "replace_running_model": replace, "decision": reason}
    (args.out / "train_cv.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

    if args.save and not replace:
        print(f"NOT saving: {reason}")
    elif args.save:
        order = np.argsort(groups, kind="stable")
        model = catboost.CatBoostRanker(**params)
        model.fit(catboost.Pool(X[order], y[order], group_id=groups[order]))
        model.save_model(str(args.save))
        print(f"model saved to {args.save}")


if __name__ == "__main__":
    main()
