"""T18: text-search accuracy of the deployed search on the current data (top-10 only).

Input: the top-10 lists recorded by fetch_topk.py (one JSONL per source). Steps:

    estimate  count the pairs still to label and the dry cost (no API call)
    label     GPT-5 labels, same model / prompt / 0-3 scale as T2 (llm_judge.py), hard cost cap
    score     P@5, P@10, NDCG@10, MRR (+ 95 % bootstrap CI, n=2000, seed 42), per category

    python -m evaluation.t18_eval estimate --topk <dir>/query_top10.jsonl --out <dir> \
        --usage-ref <T2 labels.jsonl> ...
    python -m evaluation.t18_eval label    --topk ... --out <dir> --usage-ref ... --paid --cap-usd 1.10 \
        --env-file ~/smart_latest/.env
    python -m evaluation.t18_eval score    --topk ... --out <dir>

Labels are cached in <out>/labels.jsonl by (prompt version, model, query, name, price): only labels made
in this run are reused. `label` refuses to start if already-spent + estimate > cap, reserves the worst
T2 per-call cost before every call, counts real billed tokens (reasoning included) and stops at the
first quota / limit error without retrying (OpenAI client max_retries=0).
"""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from evaluation.llm_judge import (
    JUDGE_EFFORT, JUDGE_MODEL, JUDGE_PROVIDER, PROMPT_VERSION, CapReached, CostCap, LLMJudge, QuotaStop, call_cost,
)
from evaluation.metrics import bootstrap_ci, ndcg_at_k, precision_at_k, reciprocal_rank

K = 10
THRESHOLD = 2                     # relevant = label >= 2, as in T2 (metrics.py)
METRICS = ("p@5", "p@10", "ndcg@10", "mrr")
CATEGORY_FILE = Path(__file__).with_name("t18_query_categories.tsv")


# ---------------------------------------------------------------------------- loading

def load_topk(paths: list[Path]) -> dict[str, dict[str, list[dict]]]:
    """{source: {query: [row, ... in rank order]}}. Queries with 0 results come from the .meta.json."""
    out: dict[str, dict[str, list[dict]]] = {}
    for path in paths:
        meta_path = path.with_suffix(".meta.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else None
        by_query: dict[str, list[dict]] = {}
        if meta:
            for q in meta["per_query"]:
                by_query[q["query"]] = []
        source = meta["source"] if meta else path.stem
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                source = row.get("source", source)
                by_query.setdefault(row["query"], []).append(row)
        for rows in by_query.values():
            rows.sort(key=lambda r: r["rank"])
        out[source] = by_query
    return out


def load_categories(path: Path = CATEGORY_FILE) -> dict[str, str]:
    cats = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#") or line.startswith("query\t"):
            continue
        query, category = line.split("\t")
        cats[query.strip()] = category.strip()
    return cats


def distinct_pairs(topk: dict[str, dict[str, list[dict]]], judge: LLMJudge) -> dict[str, dict]:
    unique: dict[str, dict] = {}
    for by_query in topk.values():
        for rows in by_query.values():
            for row in rows:
                unique.setdefault(judge.key(row["query"], row), row)
    return unique


# ---------------------------------------------------------------------------- cost

def usage_reference(paths: list[Path]) -> dict:
    """Per-call cost observed in earlier GPT-5 runs (real billed tokens), used for the dry estimate."""
    costs = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                usage = json.loads(line).get("usage")
                if usage:
                    costs.append(call_cost(usage))
    if not costs:
        raise SystemExit("no usage rows in --usage-ref files: cannot estimate the cost")
    costs.sort()
    return {"files": [str(p) for p in paths], "calls": len(costs), "mean_usd": sum(costs) / len(costs),
            "p95_usd": costs[int(0.95 * len(costs))], "max_usd": costs[-1]}


def spent_in_run(judge: LLMJudge) -> float:
    return sum(call_cost(r["usage"]) for r in judge.cache.values() if r.get("usage"))


def estimate(topk, judge: LLMJudge, ref: dict, cap_usd: float) -> dict:
    unique = distinct_pairs(topk, judge)
    todo = [k for k in unique if k not in judge.cache]
    spent = spent_in_run(judge)
    est_mean, est_p95 = len(todo) * ref["mean_usd"], len(todo) * ref["p95_usd"]
    return {"sources": sorted(topk), "rows": sum(len(r) for bq in topk.values() for r in bq.values()),
            "distinct_pairs": len(unique), "already_labelled": len(unique) - len(todo), "to_label": len(todo),
            "spent_usd_so_far": round(spent, 4), "estimate_usd_mean": round(est_mean, 4),
            "estimate_usd_p95": round(est_p95, 4), "cap_usd": cap_usd,
            "within_cap": spent + est_mean <= cap_usd, "usage_reference": ref,
            "judge": {"provider": JUDGE_PROVIDER, "model": JUDGE_MODEL, "effort": JUDGE_EFFORT,
                      "prompt_version": PROMPT_VERSION}}


def read_key(env_file: Path) -> None:
    """Put OPENAI_API_KEY from env_file into this process's environment only. Never printed or written."""
    if os.environ.get("OPENAI_API_KEY"):
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("OPENAI_API_KEY="):
            os.environ["OPENAI_API_KEY"] = line.split("=", 1)[1].strip().strip('"').strip("'")
            return
    raise SystemExit(f"OPENAI_API_KEY not found in {env_file}")


def label(topk, judge: LLMJudge, workers: int = 4) -> dict:
    """Label every distinct pair not yet cached. Stops cleanly on CapReached / QuotaStop."""
    unique = distinct_pairs(topk, judge)
    todo = [r for k, r in unique.items() if k not in judge.cache]
    stop = None
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(judge.judge, r["query"], r) for r in todo]
        for future in as_completed(futures):
            try:
                future.result()
                done += 1
            except (CapReached, QuotaStop) as exc:
                if stop is None:
                    stop = exc
                    judge.stopped = exc          # no new call starts after the first stop
                    for f in futures:
                        f.cancel()
            if done and done % 25 == 0:
                print(f"labelled {done}/{len(todo)}", flush=True)
    return {"to_label": len(todo), "labelled_now": done,
            "stopped": None if stop is None else f"{type(stop).__name__}: {stop}"}


# ---------------------------------------------------------------------------- scoring

def label_lookup(topk, judge: LLMJudge) -> tuple[dict[str, int], int]:
    labels, missing = {}, 0
    for k, row in distinct_pairs(topk, judge).items():
        if k in judge.cache:
            labels[k] = int(judge.cache[k]["label"])
        else:
            missing += 1
    return labels, missing


def query_scores(ranked: list[int], pool: list[int]) -> dict[str, float]:
    """Scores of one top-10 list. Empty slots (fewer than 10 results) count as not relevant."""
    return {"p@5": sum(1 for r in ranked[:5] if r >= THRESHOLD) / 5,
            "p@10": sum(1 for r in ranked[:K] if r >= THRESHOLD) / K,
            "ndcg@10": ndcg_at_k(ranked, K, pool),
            "mrr": reciprocal_rank(ranked[:K], THRESHOLD)}


def summarise(per_query: list[dict]) -> dict:
    out = {"n_queries": len(per_query)}
    for m in METRICS:
        values = [q[m] for q in per_query]
        if values:
            mean, lo, hi = bootstrap_ci(values, n_boot=2000, seed=42)
            out[m] = {"mean": round(mean, 4), "ci95": [round(lo, 4), round(hi, 4)]}
    out["zero_relevant_in_top10"] = sum(1 for q in per_query if q["n_relevant"] == 0)
    out["zero_results"] = sum(1 for q in per_query if q["n_results"] == 0)
    return out


def score(topk, labels: dict[str, int], judge: LLMJudge, categories: dict[str, str]) -> dict:
    # ideal ranking pool per query = every labelled product of that query over all sources. A duplicate
    # listing (same key) counts as many times as it appears in the one list that shows it most often, so a
    # returned list is always a sub-multiset of the pool and NDCG stays <= 1.
    pool: dict[str, dict[str, int]] = defaultdict(dict)        # query -> key -> max copies in one list
    for by_query in topk.values():
        for query, rows in by_query.items():
            counts: dict[str, int] = defaultdict(int)
            for row in rows[:K]:
                counts[judge.key(query, row)] += 1
            for key, n in counts.items():
                pool[query][key] = max(pool[query].get(key, 0), n)
    result = {}
    for source, by_query in topk.items():
        per_query = []
        for query, rows in by_query.items():
            ranked = [labels[judge.key(query, r)] for r in rows[:K]]
            ideal = [labels[key] for key, n in pool[query].items() for _ in range(n)]
            s = query_scores(ranked, ideal)
            per_query.append({"query": query, "category": categories.get(query, "unknown"),
                              "n_results": len(rows), "n_relevant": sum(r >= THRESHOLD for r in ranked),
                              "labels": ranked, **{m: round(v, 4) for m, v in s.items()}})
        in_scope = [q for q in per_query if q["category"] != "out_of_scope"]
        out_scope = [q for q in per_query if q["category"] == "out_of_scope"]
        by_cat = defaultdict(list)
        for q in in_scope:
            by_cat[q["category"]].append(q)
        result[source] = {
            "in_scope": summarise(in_scope),
            "out_of_scope": summarise(out_scope),
            "per_category": {c: summarise(v) for c, v in sorted(by_cat.items())},
            "worst_in_scope": [q["query"] for q in sorted(in_scope, key=lambda q: (q["ndcg@10"], q["p@10"]))[:8]],
            "per_query": per_query,
        }
    dist = defaultdict(int)
    for v in labels.values():
        dist[v] += 1
    result["label_distribution"] = {str(k): dist[k] for k in sorted(dist)}
    return result


def write_latex(results: dict, path: Path) -> None:
    names = {"query": "POST /query (FAISS + CatBoost + CO$_2$ RRF)", "find": "Find page (GET /api/search)"}
    lines = ["\\begin{table}[htbp]", "\\caption{Text search, top-10 of the deployed system "
             "(39 in-scope queries, GPT-5 labels, 95\\% bootstrap CI)}", "\\centering",
             "\\begin{tabular}{lcccc}", "\\toprule",
             "\\textbf{System} & \\textbf{P@5} & \\textbf{P@10} & \\textbf{NDCG@10} & \\textbf{MRR} \\\\",
             "\\midrule"]
    for source in ("query", "find"):
        if source not in results:
            continue
        s = results[source]["in_scope"]
        cells = [f"{s[m]['mean']:.3f} ({s[m]['ci95'][0]:.2f}--{s[m]['ci95'][1]:.2f})" for m in METRICS]
        lines.append(f"{names[source]} & " + " & ".join(cells) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------- CLI

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("estimate", "label", "score"))
    parser.add_argument("--topk", type=Path, action="append", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--usage-ref", type=Path, action="append", default=[])
    parser.add_argument("--cap-usd", type=float, default=1.10)
    parser.add_argument("--paid", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    topk = load_topk(args.topk)

    if args.step in ("estimate", "label"):
        judge = LLMJudge(args.out / "labels.jsonl", paid=False)
        est = estimate(topk, judge, usage_reference(args.usage_ref), args.cap_usd)
        est["run_utc"] = datetime.now(timezone.utc).isoformat()
        (args.out / "estimate.json").write_text(json.dumps(est, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in est.items() if k != "usage_reference"}, indent=2))
        if args.step == "estimate":
            return
        if not args.paid:
            raise SystemExit("label needs --paid")
        if not est["within_cap"]:
            raise SystemExit(f"STOP: spent ${est['spent_usd_so_far']} + estimate ${est['estimate_usd_mean']} "
                             f"> cap ${args.cap_usd}. No paid call made.")
        if args.env_file:
            read_key(args.env_file)
        import openai
        cap = CostCap(args.cap_usd, reserve_usd=est["usage_reference"]["max_usd"],
                      spent_usd=est["spent_usd_so_far"])
        judge = LLMJudge(args.out / "labels.jsonl", client=openai.OpenAI(max_retries=0), paid=True, cost_cap=cap)
        run = label(topk, judge, args.workers)
        log = {"run_utc": datetime.now(timezone.utc).isoformat(), **run, **cap.summary(),
               "spent_usd_total_in_run_dir": round(spent_in_run(judge), 6)}
        with (args.out / "cost_log.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(log) + "\n")
        print(json.dumps(log, indent=2))
        return

    judge = LLMJudge(args.out / "labels.jsonl", paid=False)
    labels, missing = label_lookup(topk, judge)
    if missing:
        raise SystemExit(f"{missing} pairs have no label in {args.out / 'labels.jsonl'}: run the label step first")
    results = score(topk, labels, judge, load_categories())
    results["run_utc"] = datetime.now(timezone.utc).isoformat()
    results["bootstrap"] = {"n": 2000, "seed": 42, "relevant_threshold": THRESHOLD, "k": K}
    results["judge"] = {"provider": JUDGE_PROVIDER, "model": JUDGE_MODEL, "effort": JUDGE_EFFORT}
    (args.out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    write_latex(results, args.out / "results_table.tex")
    print(json.dumps({s: results[s]["in_scope"] for s in topk}, indent=2))


if __name__ == "__main__":
    main()
