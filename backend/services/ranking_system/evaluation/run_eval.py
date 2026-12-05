"""Judge the exported candidates with Claude and report ranking quality.

Does not need FAISS / Postgres -- only the JSONL from export_candidates.py:

    python -m evaluation.run_eval --candidates evaluation/out/candidates.jsonl \
        --human evaluation/human_labels.csv --out evaluation/out

Outputs (in --out):
    labels.jsonl        cached LLM judgements (re-runs are free)
    results.json        per-system metrics with 95 % bootstrap CI + p-values
    results_table.tex   LaTeX table ready for paper/research_paper.tex
    fig_ndcg.png        NDCG@k per system (bar chart with CI)
    fig_agreement.png   LLM-vs-human confusion matrix (only with --human)

--human is an optional CSV (query,product_id,label) of manually graded pairs
used to validate the judge itself (quadratic weighted kappa, accuracy).
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from evaluation.llm_judge import JUDGE_MODEL, JUDGE_PROVIDER, LLMJudge
from evaluation.metrics import (
    accuracy, average_precision, bootstrap_ci, ndcg_at_k, paired_randomization_test,
    precision_at_k, quadratic_weighted_kappa, reciprocal_rank,
)

SYSTEMS = ("faiss", "catboost", "catboost_rrf")
KS = (5, 10, 20)


def load_candidates(path: Path) -> dict[int, list[dict]]:
    by_query: dict[int, list[dict]] = defaultdict(list)
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            by_query[row["qid"]].append(row)
    return by_query


def uncached_pairs(by_query: dict[int, list[dict]], judge: LLMJudge) -> int:
    return sum(1 for rows in by_query.values() for r in rows if not judge.is_cached(r["query"], r))


def api_usage(judge: LLMJudge) -> dict:
    """Tokens actually billed for the judgements in the cache (rows written before usage logging count as unknown)."""
    total = {"calls": 0, "calls_without_usage": 0}
    for row in judge.cache.values():
        total["calls"] += 1
        usage = row.get("usage")
        if not usage:
            total["calls_without_usage"] += 1
            continue
        for k, v in usage.items():
            total[k] = total.get(k, 0) + int(v or 0)
    models = sorted({row.get("model") for row in judge.cache.values() if row.get("model")})
    total["models"] = models
    return total


def judge_all(by_query: dict[int, list[dict]], judge: LLMJudge, workers: int = 1) -> None:
    """Judge each distinct (query, name, price) once, in parallel, then copy the label to duplicates."""
    unique: dict[str, dict] = {}
    for rows in by_query.values():
        for row in rows:
            unique.setdefault(judge.key(row["query"], row), row)
    todo = [r for k, r in unique.items() if k not in judge.cache]
    print(f"{len(unique)} distinct pairs, {len(todo)} to judge", flush=True)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(judge.judge, r["query"], r) for r in todo]
        for done, future in enumerate(as_completed(futures), 1):
            future.result()
            if done % 25 == 0 or done == len(todo):
                print(f"judged {done}/{len(todo)}", flush=True)
    for rows in by_query.values():
        for row in rows:
            row["label"] = judge.judge(row["query"], row).label


def per_query_scores(by_query: dict[int, list[dict]]) -> dict[str, dict[str, list[float]]]:
    scores: dict[str, dict[str, list[float]]] = {s: defaultdict(list) for s in SYSTEMS}
    for rows in by_query.values():
        pool = [r["label"] for r in rows]
        for system in SYSTEMS:
            ranked = [r["label"] for r in sorted(rows, key=lambda r: r["ranks"][system])]
            for k in KS:
                scores[system][f"ndcg@{k}"].append(ndcg_at_k(ranked, k, pool))
                scores[system][f"p@{k}"].append(precision_at_k(ranked, k))
            scores[system]["map"].append(average_precision(ranked))
            scores[system]["mrr"].append(reciprocal_rank(ranked))
    return scores


def summarise(scores) -> dict:
    summary = {}
    for system, metrics in scores.items():
        summary[system] = {}
        for metric, values in metrics.items():
            mean, lo, hi = bootstrap_ci(values)
            summary[system][metric] = {"mean": round(mean, 4), "ci95": [round(lo, 4), round(hi, 4)]}
    summary["p_values_vs_faiss"] = {
        system: {m: round(paired_randomization_test(scores[system][m], scores["faiss"][m]), 4)
                 for m in ("ndcg@10", "map")}
        for system in SYSTEMS if system != "faiss"
    }
    return summary


def human_agreement(by_query, human_csv: Path) -> dict:
    llm = {(r["query"], r["product_id"]): r["label"] for rows in by_query.values() for r in rows}
    pairs = []
    with human_csv.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not (row.get("label") or "").strip():
                continue    # not graded by the person yet
            key = (row["query"], int(row["product_id"]))
            if key in llm:
                pairs.append((int(row["label"]), llm[key]))
    if not pairs:
        return {}
    human, model = zip(*pairs)
    confusion = [[0] * 4 for _ in range(4)]
    for h, m in pairs:
        confusion[h][m] += 1
    return {
        "n": len(pairs),
        "accuracy": round(accuracy(human, model), 4),
        "within_one": round(sum(abs(h - m) <= 1 for h, m in pairs) / len(pairs), 4),
        "quadratic_kappa": round(quadratic_weighted_kappa(list(human), list(model)), 4),
        "confusion": confusion,
    }


def write_latex(summary: dict, path: Path) -> None:
    names = {"faiss": "FAISS (cosine)", "catboost": "CatBoost", "catboost_rrf": "CatBoost + CO$_2$ RRF"}
    cols = ["ndcg@5", "ndcg@10", "map", "mrr", "p@10"]
    lines = [
        "\\begin{table}[htbp]", "\\caption{Ranking quality (LLM-judged, 95\\% CI)}", "\\centering",
        "\\begin{tabular}{l" + "c" * len(cols) + "}", "\\toprule",
        "\\textbf{System} & " + " & ".join(f"\\textbf{{{c.upper()}}}" for c in cols) + " \\\\", "\\midrule",
    ]
    for system in SYSTEMS:
        cells = [f"{summary[system][c]['mean']:.3f}" for c in cols]
        lines.append(f"{names[system]} & " + " & ".join(cells) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def plot(summary: dict, agreement: dict, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 3.5))
    width = 0.25
    for i, system in enumerate(SYSTEMS):
        means = [summary[system][f"ndcg@{k}"]["mean"] for k in KS]
        errs = [[m - summary[system][f"ndcg@{k}"]["ci95"][0] for k, m in zip(KS, means)],
                [summary[system][f"ndcg@{k}"]["ci95"][1] - m for k, m in zip(KS, means)]]
        ax.bar([x + i * width for x in range(len(KS))], means, width, yerr=errs, capsize=3, label=system)
    ax.set_xticks([x + width for x in range(len(KS))], [f"NDCG@{k}" for k in KS])
    ax.set_ylim(0, 1)
    ax.set_ylabel("score")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out / "fig_ndcg.png", dpi=200)

    if agreement:
        fig, ax = plt.subplots(figsize=(3.6, 3.2))
        ax.imshow(agreement["confusion"], cmap="Blues")
        for i in range(4):
            for j in range(4):
                ax.text(j, i, agreement["confusion"][i][j], ha="center", va="center")
        ax.set_xlabel("LLM label")
        ax.set_ylabel("Human label")
        ax.set_title(f"kappa={agreement['quadratic_kappa']:.2f}")
        fig.tight_layout()
        fig.savefig(out / "fig_agreement.png", dpi=200)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=Path, default=Path("evaluation/out/candidates.jsonl"))
    parser.add_argument("--human", type=Path)
    parser.add_argument("--out", type=Path, default=Path("evaluation/out"))
    parser.add_argument("--paid", action="store_true", help="allow paid judge calls for pairs not in the cache")
    parser.add_argument("--workers", type=int, default=8, help="parallel judge calls")
    parser.add_argument("--judge-only", action="store_true", help="label the pairs, skip metrics and figures")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    by_query = load_candidates(args.candidates)
    judge = LLMJudge(args.out / "labels.jsonl", paid=args.paid)
    missing = uncached_pairs(by_query, judge)
    if missing and not args.paid:
        raise SystemExit(f"{missing} of {sum(len(v) for v in by_query.values())} pairs have no cached judgement. "
                         f"Re-run with --paid to call the paid judge ({JUDGE_PROVIDER}: {JUDGE_MODEL}).")
    judge_all(by_query, judge, args.workers)
    if args.judge_only:
        print(json.dumps(api_usage(judge), indent=2))
        return

    summary = summarise(per_query_scores(by_query))
    summary["n_queries"] = len(by_query)
    summary["n_pairs"] = sum(len(v) for v in by_query.values())
    agreement = human_agreement(by_query, args.human) if args.human else {}
    summary["judge_vs_human"] = agreement
    summary["api_usage"] = api_usage(judge)

    (args.out / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_latex(summary, args.out / "results_table.tex")
    plot(summary, agreement, args.out)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
