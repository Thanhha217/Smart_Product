"""Offline, label-free scoring of alternative first-stage text retrievers (pretrained embeddings).

No API call is made here. The T18 labels (GPT-5, prompt v2, 0-3) only cover the old top-10 lists, so a
new system is scored with measures that need no new label:

    judged@10        share of the top-10 slots that already have a T18 label
    lower bound      P@10 / NDCG@10 / MRR with every unlabelled slot counted as not relevant
    condensed        unlabelled items removed from the ranked list (top-50), then the usual metric on
                     the first 10 labelled items (Sakai 2007, "Alternatives to Bpref", SIGIR '07,
                     https://doi.org/10.1145/1277741.1277756)
    category acc@10  share of the top-10 whose database category is the query's intended category
                     (evaluation/t18_query_categories.tsv, written before labelling)
    budget@10        share of the top-10 under the price the query states ("dưới 5 triệu"); only for
                     queries that state a number
    pairs to label   distinct (query, name, price) pairs in the top-10 that have no label yet

Lower-bound and condensed numbers are NOT the final answer: the first penalises a new system for every
unjudged item, the second is known to favour it (Sakai 2007). Final numbers need the new pairs judged.

    python -m evaluation.text_embedding_eval --products <dir>/products.jsonl --t18 <t18 dir> \
        --run S2=<dir>/run_S2.jsonl --run S2b=... --out <dir>
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from evaluation.llm_judge import _cache_key
from evaluation.metrics import bootstrap_ci, dcg, paired_randomization_test, reciprocal_rank

K = 10
THRESHOLD = 2                                   # relevant = label >= 2 (T2 / T18)
COST_PER_PAIR_USD = 1.636 / 443                 # T18: $1.636 for 443 GPT-5 labels (t18-text-search.md)
CATEGORY_FILE = Path(__file__).with_name("t18_query_categories.tsv")
QUERY_FILE = Path(__file__).with_name("queries_6cat.txt")

# intended category (t18_query_categories.tsv) -> category.name in the database
QUERY_CATEGORY_TO_DB = {
    "laptop": "Laptops", "phone": "Smartphones", "tablet": "Tablets",
    "headphones": "Headphones & Earbuds", "watch": "Smartwatches", "monitor": "Monitors",
}

# ------------------------------------------------------------------------------------- document template
# Fixed on 10/12/2026 before any result was looked at. Vietnamese category names = the 6 crawl
# categories as the project names them (CLAUDE.md crawl scope).
CATEGORY_VI = {
    "Laptops": "Laptop", "Monitors": "Màn hình", "Tablets": "Máy tính bảng", "Smartphones": "Điện thoại",
    "Smartwatches": "Đồng hồ", "Headphones & Earbuds": "Tai nghe",
}
KEY_SPECS = (
    "Loại CPU", "CPU", "Chip xử lý (CPU)", "Công nghệ CPU", "RAM", "Dung lượng RAM", "Ổ cứng",
    "Dung lượng lưu trữ", "Card màn hình", "Card đồ họa", "Kích thước màn hình", "Màn hình rộng",
    "Độ phân giải", "Độ phân giải màn hình", "Tần số quét", "Tấm nền", "Công nghệ màn hình",
    "Dung lượng pin", "Thời gian sử dụng pin", "Thời gian sử dụng", "Hệ điều hành", "Công nghệ âm thanh",
    "Công nghệ kết nối", "Theo dõi sức khoẻ", "Tính năng đặc biệt", "Thời điểm ra mắt", "Thời gian ra mắt",
)
MAX_SPECS = 10
MAX_SPEC_VALUE_CHARS = 80
TEMPLATES = ("name", "full")


def format_price(price) -> str | None:
    if price is None:
        return None
    return f"{int(round(float(price))):,}".replace(",", ".") + " đồng"


def build_document(product: dict, template: str = "full") -> str:
    """Text embedded for one product.

    name: the product name only.
    full: name, display name (if different), category, price, then up to MAX_SPECS spec values in
          KEY_SPECS order (first value of each key, cut to MAX_SPEC_VALUE_CHARS)."""
    if template not in TEMPLATES:
        raise ValueError(f"unknown template {template!r}")
    name = (product.get("name") or "").strip()
    if template == "name":
        return name
    lines = [name]
    display = (product.get("display_name") or "").strip()
    if display and display.lower() != name.lower():
        lines.append(display)
    category = product.get("category")
    if category:
        vi = CATEGORY_VI.get(category)
        lines.append(f"Danh mục: {category} ({vi})" if vi else f"Danh mục: {category}")
    price = format_price(product.get("final_price"))
    if price:
        lines.append(f"Giá: {price}")
    first: dict[str, str] = {}
    for key, value in product.get("specs") or []:
        key, value = (key or "").strip(), (value or "").strip()
        if key in KEY_SPECS and value and key not in first:
            first[key] = value[:MAX_SPEC_VALUE_CHARS]
    for key in [k for k in KEY_SPECS if k in first][:MAX_SPECS]:
        lines.append(f"{key}: {first[key]}")
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------- loading

def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def load_queries(path: Path = QUERY_FILE) -> list[str]:
    return [q.strip() for q in Path(path).read_text(encoding="utf-8").splitlines()
            if q.strip() and not q.startswith("#")]


def load_categories(path: Path = CATEGORY_FILE) -> dict[str, str]:
    cats = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#") or line.startswith("query\t"):
            continue
        query, category = line.split("\t")
        cats[query.strip()] = category.strip()
    return cats


def load_labels(path: Path) -> dict[str, int]:
    """T18 label cache: key (prompt version | model | query | name | price) -> label 0..3."""
    return {r["key"]: int(r["label"]) for r in read_jsonl(path)}


def pair_key(query: str, item: dict) -> str:
    """T18 label key. The T18 rows carried prices as floats (4990000.0) while a JSON export of the
    database may give 4990000: the price is cast to float so both give the same key."""
    price = item.get("final_price")
    return _cache_key(query, {"name": item.get("name"), "final_price": None if price is None else float(price)})


def load_run(path: Path, products: dict[int, dict]) -> dict[str, list[dict]]:
    """Run file (query, rank, product_id[, score]) -> {query: [item in rank order]} with name / price /
    category taken from the product export."""
    by_query: dict[str, list[dict]] = defaultdict(list)
    for row in read_jsonl(path):
        p = products[int(row["product_id"])]
        by_query[row["query"]].append({"rank": int(row["rank"]), "product_id": p["product_id"],
                                       "name": p["name"], "final_price": p["final_price"],
                                       "category": p["category"], "score": row.get("score")})
    for rows in by_query.values():
        rows.sort(key=lambda r: r["rank"])
    return dict(by_query)


def load_t18_list(path: Path, products: dict[int, dict], order_key: str | None = None) -> dict[str, list[dict]]:
    """A recorded T18 list (query_top10.jsonl, find_top10.jsonl or the FAISS top-50 pool). Name and price
    are the recorded ones (the labels were made on them); category comes from the product export."""
    by_query: dict[str, list[dict]] = defaultdict(list)
    for row in read_jsonl(path):
        rank = row["ranks"][order_key] if order_key else row["rank"]
        p = products.get(int(row["product_id"]), {})
        by_query[row["query"]].append({"rank": int(rank), "product_id": int(row["product_id"]),
                                       "name": row["name"], "final_price": row["final_price"],
                                       "category": p.get("category")})
    for rows in by_query.values():
        rows.sort(key=lambda r: r["rank"])
    return dict(by_query)


# ------------------------------------------------------------------------------------------- metrics

def item_labels(query: str, items: list[dict], labels: dict[str, int]) -> list[int | None]:
    """Label of every item in order; None = not labelled."""
    return [labels.get(pair_key(query, it)) for it in items]


def judged_at_k(ranked: list[int | None], k: int = K) -> float:
    """Share of the k slots that carry a label. Empty slots (fewer than k results) count as unjudged."""
    return sum(1 for r in ranked[:k] if r is not None) / k


def lower_bound(ranked: list[int | None]) -> list[int]:
    """Unlabelled items counted as not relevant (label 0)."""
    return [0 if r is None else r for r in ranked]


def condensed(ranked: list[int | None]) -> list[int]:
    """Sakai (2007) condensed list: unlabelled items removed, order of the rest kept."""
    return [r for r in ranked if r is not None]


def ndcg_with_ideal(ranked: list[int], ideal_pool: list[int], k: int = K) -> float:
    ideal = dcg(sorted(ideal_pool, reverse=True), k)
    return dcg(ranked, k) / ideal if ideal > 0 else 0.0


def list_scores(ranked: list[int], ideal_pool: list[int], k: int = K) -> dict[str, float]:
    """P@k, NDCG@k, MRR (cut at k) of a fully labelled list; missing slots count as not relevant."""
    top = ranked[:k]
    return {"p@10": sum(1 for r in top if r >= THRESHOLD) / k,
            "ndcg@10": ndcg_with_ideal(top, ideal_pool, k),
            "mrr": reciprocal_rank(top, THRESHOLD)}


def category_accuracy(items: list[dict], intended_db_category: str, k: int = K) -> float:
    """Share of the k slots holding a product of the intended category (missing slots = wrong)."""
    return sum(1 for it in items[:k] if it.get("category") == intended_db_category) / k


_BUDGET = re.compile(r"(?:dưới|duoi|under|below|<)\s*(\d+(?:[.,]\d+)?)\s*(triệu|tr|trieu|million|m)\b",
                     re.IGNORECASE)


def parse_budget(query: str) -> float | None:
    """Price ceiling in VND stated in the query ("dưới 5 triệu" -> 5_000_000), else None."""
    m = _BUDGET.search(query)
    if not m:
        return None
    return float(m.group(1).replace(",", ".")) * 1_000_000


def budget_satisfaction(items: list[dict], ceiling: float, k: int = K) -> float:
    """Share of the k slots with a known price <= ceiling (unknown price or missing slot = not met)."""
    return sum(1 for it in items[:k] if it.get("final_price") is not None
               and float(it["final_price"]) <= ceiling) / k


def ideal_pools(lists: list[dict[str, list[dict]]], labels: dict[str, int], k: int = K) -> dict[str, list[int]]:
    """Ideal ranking pool per query: every labelled (query, name, price) seen in a top-k of the given
    lists, counted as many times as it appears in the one list that shows it most often (T18 rule)."""
    copies: dict[str, dict[str, int]] = defaultdict(dict)
    for by_query in lists:
        for query, items in by_query.items():
            counts: dict[str, int] = defaultdict(int)
            for it in items[:k]:
                key = pair_key(query, it)
                if key in labels:
                    counts[key] += 1
            for key, n in counts.items():
                copies[query][key] = max(copies[query].get(key, 0), n)
    return {q: [labels[key] for key, n in c.items() for _ in range(n)] for q, c in copies.items()}


def query_record(query: str, items: list[dict], labels: dict[str, int], ideal: list[int],
                 intended: str | None, k: int = K) -> dict:
    ranked_all = item_labels(query, items, labels)
    top = ranked_all[:k]
    lb = list_scores(lower_bound(top), ideal, k)
    cd = list_scores(condensed(ranked_all), ideal, k)
    rec = {"query": query, "category": intended, "n_results": len(items),
           "judged@10": judged_at_k(top, k),
           **{f"lb_{m}": v for m, v in lb.items()},
           **{f"cond_{m}": v for m, v in cd.items()},
           "cond_depth": len(condensed(ranked_all)),
           "n_known_relevant@10": sum(1 for r in top if r is not None and r >= THRESHOLD),
           "unlabelled_keys@10": sorted({pair_key(query, it) for it, r in zip(items[:k], top) if r is None}),
           "top10": [{"product_id": it["product_id"], "name": it["name"], "final_price": it["final_price"],
                      "category": it.get("category"), "label": r} for it, r in zip(items[:k], top)]}
    db_cat = QUERY_CATEGORY_TO_DB.get(intended or "")
    if db_cat:
        rec["cat_acc@10"] = category_accuracy(items, db_cat, k)
        ranks = [i + 1 for i, it in enumerate(items) if it.get("category") == db_cat]
        rec["first_right_category_rank"] = ranks[0] if ranks else None
        rec["right_category_in_top10"] = sum(1 for r in ranks if r <= k)
        rec["right_category_in_top50"] = sum(1 for r in ranks if r <= 50)
    known = [i + 1 for i, r in enumerate(ranked_all) if r is not None and r >= THRESHOLD]
    rec["first_known_relevant_rank"] = known[0] if known else None
    ceiling = parse_budget(query)
    if ceiling is not None:
        rec["budget_vnd"] = ceiling
        rec["budget@10"] = budget_satisfaction(items, ceiling, k)
        if db_cat:
            rec["budget_and_category@10"] = sum(
                1 for it in items[:k] if it.get("category") == db_cat and it.get("final_price") is not None
                and float(it["final_price"]) <= ceiling) / k
    return rec


SUMMARY_METRICS = ("judged@10", "lb_p@10", "lb_ndcg@10", "lb_mrr", "cond_p@10", "cond_ndcg@10", "cond_mrr",
                   "cat_acc@10")


def summarise(per_query: list[dict], n_boot: int = 2000, seed: int = 42) -> dict:
    out: dict = {"n_queries": len(per_query)}
    for m in SUMMARY_METRICS:
        values = [q[m] for q in per_query if m in q]
        if values:
            mean, lo, hi = bootstrap_ci(values, n_boot=n_boot, seed=seed)
            out[m] = {"mean": round(mean, 4), "ci95": [round(lo, 4), round(hi, 4)]}
    out["zero_known_relevant_in_top10"] = sum(1 for q in per_query if q["n_known_relevant@10"] == 0)
    budget = [q for q in per_query if "budget@10" in q]
    if budget:
        out["budget@10"] = {q["query"]: {"budget@10": q["budget@10"],
                                         "budget_and_category@10": q.get("budget_and_category@10")}
                            for q in budget}
    return out


def paired(per_query_a: list[dict], per_query_b: list[dict], metric: str,
           n_boot: int = 2000, seed: int = 42) -> dict:
    """A minus B on the same queries: mean difference, bootstrap CI of the difference, permutation p."""
    b_by_q = {q["query"]: q for q in per_query_b}
    a_vals, b_vals = [], []
    for q in per_query_a:
        if q["query"] in b_by_q and metric in q and metric in b_by_q[q["query"]]:
            a_vals.append(q[metric])
            b_vals.append(b_by_q[q["query"]][metric])
    diffs = [x - y for x, y in zip(a_vals, b_vals)]
    mean, lo, hi = bootstrap_ci(diffs, n_boot=n_boot, seed=seed)
    return {"n": len(diffs), "mean_diff": round(mean, 4), "ci95": [round(lo, 4), round(hi, 4)],
            "p_permutation": round(paired_randomization_test(a_vals, b_vals, seed=seed), 4),
            "wins": sum(d > 0 for d in diffs), "losses": sum(d < 0 for d in diffs),
            "ties": sum(d == 0 for d in diffs)}


def pairs_to_label(by_query: dict[str, list[dict]], labels: dict[str, int], queries: list[str],
                   k: int = K) -> dict[str, dict]:
    """Distinct unlabelled (query, name, price) pairs in the top-k: key -> row (for a later judge run)."""
    todo: dict[str, dict] = {}
    for q in queries:
        for it in by_query.get(q, [])[:k]:
            key = pair_key(q, it)
            if key not in labels:
                todo.setdefault(key, {"query": q, "product_id": it["product_id"], "name": it["name"],
                                      "final_price": it["final_price"]})
    return todo


# ------------------------------------------------------------------------------------------- report tables

def _cell(x: dict) -> str:
    return f"{x['mean']:.3f} ({x['ci95'][0]:.2f}–{x['ci95'][1]:.2f})"


def markdown_tables(results: dict) -> str:
    """The report tables (results.md), straight from results.json."""
    systems = list(results["systems"])
    cols = ("judged@10", "lb_p@10", "lb_ndcg@10", "lb_mrr", "cond_p@10", "cond_ndcg@10", "cond_mrr", "cat_acc@10")
    out = ["| System | " + " | ".join(cols) + " | queries with 0 known relevant in top-10 |",
           "|---|" + "---|" * (len(cols) + 1)]
    for s in systems:
        m = results["systems"][s]["summary"]
        out.append(f"| {s} | " + " | ".join(_cell(m[c]) for c in cols) + f" | {m['zero_known_relevant_in_top10']} |")
    out += ["", "| Comparison | metric | mean diff (95 % CI) | p (paired permutation) | wins/losses/ties |",
            "|---|---|---|---|---|"]
    for name, by_metric in results["paired"].items():
        for metric, x in by_metric.items():
            out.append(f"| {name} | {metric} | {x['mean_diff']:+.3f} ({x['ci95'][0]:+.2f} to {x['ci95'][1]:+.2f}) "
                       f"| {x['p_permutation']:.4f} | {x['wins']}/{x['losses']}/{x['ties']} |")
    out += ["", "| System | category acc@10 per intended category |", "|---|---|"]
    for s in systems:
        by_cat: dict[str, list[float]] = defaultdict(list)
        for q in results["systems"][s]["per_query"]:
            if "cat_acc@10" in q:
                by_cat[q["category"]].append(q["cat_acc@10"])
        out.append(f"| {s} | " + ", ".join(f"{c} {sum(v) / len(v):.2f} (n={len(v)})" for c, v in sorted(by_cat.items()))
                   + " |")
    out += ["", "| System | new (query, name, price) pairs in top-10 | cost at the T18 rate (USD) |", "|---|---|---|"]
    for name, v in results["pairs_to_label"].items():
        if isinstance(v, dict):
            out.append(f"| {name} | {v['distinct_pairs']} | {v['cost_usd_at_t18_rate']:.2f} |")
    out += ["", "Failing T18 queries: right-category products in top-10 / in top-50 / rank of the first one",
            "", "| Query | " + " | ".join(systems) + " |", "|---|" + "---|" * len(systems)]
    for q in results["failing_queries_s0"]:
        cells = []
        for s in systems:
            r = next(x for x in results["systems"][s]["per_query"] if x["query"] == q)
            first = r.get("first_right_category_rank")
            cells.append(f"{r.get('right_category_in_top10')}/10 · {r.get('right_category_in_top50')} · "
                         f"#{first if first else '-'}")
        out.append(f"| {q} | " + " | ".join(cells) + " |")
    out += ["", "| System | query | budget@10 | budget and category@10 |", "|---|---|---|---|"]
    for s in systems:
        for q, v in results["systems"][s]["summary"].get("budget@10", {}).items():
            out.append(f"| {s} | {q} | {v['budget@10']:.1f} | {v['budget_and_category@10']:.1f} |")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------- CLI

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", type=Path, required=True)
    ap.add_argument("--t18", type=Path, required=True, help="T18 data dir (labels.jsonl, *_top10.jsonl, pool50)")
    ap.add_argument("--run", action="append", default=[], help="NAME=path of a run file (top-50 per query)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--labels", type=Path, help="label cache to use instead of <t18>/labels.jsonl "
                                                "(e.g. T18 labels merged with new ones)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    products = {int(p["product_id"]): p for p in read_jsonl(args.products)}
    labels = load_labels(args.labels or args.t18 / "labels.jsonl")
    cats = load_categories()
    queries = load_queries()
    missing = [q for q in queries if q not in cats]
    if missing:
        raise SystemExit(f"queries without an intended category: {missing}")

    t18_query = load_t18_list(args.t18 / "query_top10.jsonl", products)
    t18_find = load_t18_list(args.t18 / "find_top10.jsonl", products)
    systems: dict[str, dict[str, list[dict]]] = {
        "S0_query_deployed": t18_query,
        "S0_clip_faiss50": load_t18_list(args.t18 / "query_candidates_pool50_unused.jsonl", products, "faiss"),
    }
    for spec in args.run:
        name, path = spec.split("=", 1)
        systems[name] = load_run(Path(path), products)

    # sanity check: the T18 /query numbers with the T18 ideal pool (its two lists only)
    t18_pool = ideal_pools([t18_query, t18_find], labels)
    sanity = summarise([query_record(q, t18_query.get(q, []), labels, t18_pool.get(q, []), cats[q])
                        for q in queries])

    common_pool = ideal_pools([t18_query, t18_find, *systems.values()], labels)
    results: dict = {"n_products": len(products), "n_labels": len(labels), "queries": len(queries),
                     "bootstrap": {"n": 2000, "seed": 42}, "relevant_threshold": THRESHOLD, "k": K,
                     "sanity_t18_query_with_t18_pool": {m: sanity[m] for m in ("lb_p@10", "lb_ndcg@10", "lb_mrr",
                                                                                 "judged@10")},
                     "systems": {}, "paired": {}, "pairs_to_label": {}}
    per_system: dict[str, list[dict]] = {}
    all_todo: dict[str, dict] = {}
    for name, by_query in systems.items():
        recs = [query_record(q, by_query.get(q, []), labels, common_pool.get(q, []), cats[q]) for q in queries]
        per_system[name] = recs
        todo = pairs_to_label(by_query, labels, queries)
        all_todo.update(todo)
        results["systems"][name] = {"summary": summarise(recs), "per_query": recs}
        results["pairs_to_label"][name] = {"distinct_pairs": len(todo),
                                           "cost_usd_at_t18_rate": round(len(todo) * COST_PER_PAIR_USD, 2)}
        with (args.out / f"pairs_to_label_{name}.jsonl").open("w", encoding="utf-8") as f:
            for key in sorted(todo):
                f.write(json.dumps({"key": key, **todo[key]}, ensure_ascii=False) + "\n")
    new_systems = [n for n in systems if not n.startswith("S0")]
    union_new = {k for n in new_systems for k in pairs_to_label(systems[n], labels, queries)}
    results["pairs_to_label"]["union_new_systems"] = {
        "distinct_pairs": len(union_new), "cost_usd_at_t18_rate": round(len(union_new) * COST_PER_PAIR_USD, 2)}
    results["pairs_to_label"]["cost_per_pair_usd"] = round(COST_PER_PAIR_USD, 5)

    failing = [q["query"] for q in per_system["S0_query_deployed"] if q["n_known_relevant@10"] == 0]
    results["failing_queries_s0"] = failing
    for base in ("S0_query_deployed", "S0_clip_faiss50"):
        for name in systems:
            if name.startswith("S0"):
                continue
            results["paired"][f"{name}_vs_{base}"] = {
                m: paired(per_system[name], per_system[base], m)
                for m in ("lb_p@10", "lb_ndcg@10", "lb_mrr", "cond_p@10", "cond_ndcg@10", "cond_mrr", "cat_acc@10")}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    (args.out / "results.md").write_text(markdown_tables(results), encoding="utf-8")
    # results.json has no time stamp so two runs can be compared byte for byte (cmp); the time goes here
    (args.out / "score_meta.json").write_text(json.dumps({"run_utc": datetime.now(timezone.utc).isoformat(),
                                                          "runs": args.run, "labels": str(args.labels or args.t18 / "labels.jsonl")},
                                                         indent=1), encoding="utf-8")
    print(json.dumps({"sanity": results["sanity_t18_query_with_t18_pool"],
                      "summary": {n: {m: v for m, v in s["summary"].items() if m != "budget@10"}
                                  for n, s in results["systems"].items()},
                      "pairs_to_label": results["pairs_to_label"], "failing": failing}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
