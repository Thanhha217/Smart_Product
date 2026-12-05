"""Compare candidate generators (FAISS vs keyword vs hybrid) on the same judged products.

    python -m evaluation.compare_retrieval --faiss evaluation/out6 --hybrid evaluation/outh \
        --json docs/research/data/<date>/hybrid/compare.json

Pools differ per method, so NDCG@10 uses ONE ideal ranking per query: all judged products of the
query across both pools (one per (query, name, price), as in train_ranker). Duplicate listings
count once in every ranked list. Only queries present in both pools are compared.

Systems: faiss (FAISS order), current_production (FAISS pool + old CatBoost + CO2 RRF), lexical (db-search order), hybrid (RRF of the two), and, when
--cv is given (experiment_features.py --dump-top), the CatBoost cross-validated order inside a pool.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from evaluation.llm_judge import _cache_key
from evaluation.metrics import bootstrap_ci, dcg, paired_randomization_test, precision_at_k
from evaluation.run_eval import load_candidates

RELEVANT = 2
K = 10


def _labels(path: Path) -> dict[str, int]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["key"]] = row["label"]
    return out


def _by_query(candidates: Path) -> dict[str, list[dict]]:
    return {rows[0]["query"]: rows for rows in load_candidates(candidates).values()}


def ranked_keys(rows: list[dict], system: str) -> list[str]:
    keys, seen = [], set()
    for r in sorted(rows, key=lambda r: r["ranks"][system]):
        if system in ("faiss", "lexical") and r["ranks"][system] >= 1000:
            continue
        key = _cache_key(r["query"], r)
        if key not in seen:
            seen.add(key)
            keys.append(key)
    return keys


def score(ranked: list[int], ideal: list[int]) -> dict:
    best = dcg(sorted(ideal, reverse=True), K)
    return {"ndcg@10": dcg(ranked, K) / best if best > 0 else 0.0,
            "p@10": precision_at_k(ranked, K),
            "relevant_in_top10": float(any(l >= RELEVANT for l in ranked[:K])),
            "relevant_in_pool": float(sum(l >= RELEVANT for l in ranked))}


def compare(faiss_dir: Path, hybrid_dir: Path, cv: dict | None = None) -> dict:
    labels = _labels(hybrid_dir / "labels.jsonl")
    labels.update(_labels(faiss_dir / "labels.jsonl"))
    faiss_q, hybrid_q = _by_query(faiss_dir / "candidates.jsonl"), _by_query(hybrid_dir / "candidates.jsonl")
    queries = sorted(set(faiss_q) & set(hybrid_q))
    lists = {
        "faiss": {q: ranked_keys(faiss_q[q], "faiss") for q in queries},
        # what the site serves today: FAISS pool, old CatBoost + name boost, fused with CO2 rank
        "current_production": {q: ranked_keys(faiss_q[q], "catboost_rrf") for q in queries},
        "lexical": {q: ranked_keys(hybrid_q[q], "lexical") for q in queries},
        "hybrid": {q: ranked_keys(hybrid_q[q], "hybrid") for q in queries},
    }
    per_system: dict[str, dict[str, list[float]]] = {}
    ideal = {q: [labels[k] for k in set(lists["faiss"][q]) | set(lists["hybrid"][q])] for q in queries}
    for system, by_q in lists.items():
        rows = [score([labels[k] for k in by_q[q]], ideal[q]) for q in queries]
        per_system[system] = {m: [r[m] for r in rows] for m in rows[0]}
    for name, top in (cv or {}).items():
        rows = [score(top[q], ideal[q]) for q in queries if q in top]
        if len(rows) == len(queries):
            per_system[name] = {m: [r[m] for r in rows] for m in rows[0]}

    summary = {}
    for system, metrics in per_system.items():
        summary[system] = {}
        for m, values in metrics.items():
            mean, lo, hi = bootstrap_ci(values)
            summary[system][m] = {"mean": round(mean, 4), "ci95": [round(lo, 4), round(hi, 4)]}
        if system != "faiss":
            summary[system]["p_ndcg@10_vs_faiss"] = round(
                paired_randomization_test(metrics["ndcg@10"], per_system["faiss"]["ndcg@10"]), 4)
    no_relevant = {s: [q for q, v in zip(queries, per_system[s]["relevant_in_pool"]) if v == 0]
                   for s in ("faiss", "hybrid")}
    return {"queries": len(queries), "systems": summary, "queries_without_relevant_in_pool": no_relevant,
            "per_query_ndcg@10": {s: dict(zip(queries, [round(x, 4) for x in per_system[s]["ndcg@10"]]))
                                  for s in per_system}}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--faiss", type=Path, default=Path("evaluation/out6"))
    parser.add_argument("--hybrid", type=Path, default=Path("evaluation/outh"))
    parser.add_argument("--cv", type=Path, action="append", default=[],
                        help="experiment_features.py --dump-top output; repeat for several pools")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    cv = {}
    for path in args.cv:
        cv.update(json.loads(path.read_text(encoding="utf-8")))
    report = compare(args.faiss, args.hybrid, cv)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for system, m in report["systems"].items():
        print(f"{system:24} NDCG@10 {m['ndcg@10']['mean']:.3f} {m['ndcg@10']['ci95']}  P@10 {m['p@10']['mean']:.3f}  "
              f"relevant-in-top10 {m['relevant_in_top10']['mean']:.2f}  "
              f"p_vs_faiss {m.get('p_ndcg@10_vs_faiss', '-')}")
    for s, qs in report["queries_without_relevant_in_pool"].items():
        print(f"{s}: {len(qs)} queries without a relevant candidate")


if __name__ == "__main__":
    main()
