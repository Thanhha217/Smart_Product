"""Find page zero-result evaluation (T18b): how many queries return nothing, or fewer than 10 products.

Runs the queries of find_queries.tsv (the 39 in-scope + 9 out-of-scope T18 queries, with the category
each one asks for) against GET /api/search exactly as the Find page calls it, and checks the top 10 of
every query against the database: the product's category (category slug of the product row) must be
the query's intended category, and a budget read from the query must hold for the product's price.

    # one run (BEFORE or AFTER), raw output into <out>/<label>.jsonl + <label>.meta.json
    python find_zero_results_eval.py fetch --base http://HOST:18000 --label before --out DIR \
        [--db-container staging-database]
    # BEFORE vs AFTER tables (markdown) + summary json
    python find_zero_results_eval.py compare --out DIR --before before --after after

Standard library only, no paid API. The search is deterministic (no randomness, no seed needed):
the same database and code give the same lists. With --db-container the category and price of every
returned product are read again from the database (docker exec ... psql), not from the API card.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUERIES = HERE / "find_queries.tsv"
K = 10
# the T18 category names -> taxonomy slugs of the database
SLUG = {"laptop": "laptops", "phone": "smartphones", "tablet": "tablets", "headphones": "headphones",
        "watch": "smartwatches", "monitor": "monitors"}
CAT_ORDER = ["laptop", "phone", "tablet", "headphones", "watch", "monitor", "out_of_scope"]


def load_queries(path: Path = QUERIES) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#") or line.startswith("query\t"):
            continue
        query, category = line.split("\t")
        rows.append({"qid": len(rows) + 1, "query": query, "category": category})
    return rows


def find_url(base: str, query: str, path: str = "/api/search") -> str:
    # what SearchResults.jsx sends for a typed query (lib/searchState.js toApiParams); the gateway
    # forwards /api/search unchanged to db-search /search (use --path /search to call db-search itself)
    params = {"q": query, "relax": "true", "sort": "relevance", "page": 1, "page_size": 24}
    return f"{base.rstrip('/')}{path}?{urllib.parse.urlencode(params)}"


def strip_accents(text: str) -> str:
    """The query as typed without Vietnamese accents (đ -> d), case kept."""
    t = unicodedata.normalize("NFKD", text)
    return "".join(c for c in t if not unicodedata.combining(c)).replace("đ", "d").replace("Đ", "D")


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def db_rows(container: str, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    sql = ("SELECT p.id, c.slug, COALESCE(NULLIF(p.final_price, 0)::text, '') FROM product p "
           f"JOIN category c ON c.id = p.category_id WHERE p.id IN ({','.join(str(int(i)) for i in ids)})")
    out = subprocess.run(["docker", "exec", container, "psql", "-U", "postgres", "-d", "smart_product_finder",
                          "-At", "-F", "\t", "-c", sql], check=True, capture_output=True, text=True).stdout
    rows = {}
    for line in out.splitlines():
        pid, slug, price = line.split("\t")
        rows[int(pid)] = {"category": slug, "price": float(price) if price else None}
    return rows


def check_item(item: dict, db: dict | None, intended: str, understood: dict) -> dict:
    src = db if db is not None else {"category": item.get("category"), "price": item.get("price_vnd")}
    out = {"category_ok": None, "price_ok": None}
    if intended in SLUG:
        out["category_ok"] = src["category"] == SLUG[intended]
    lo, hi = understood.get("min_price"), understood.get("max_price")
    if lo is not None or hi is not None:
        p = src["price"]
        out["price_ok"] = p is not None and (lo is None or p >= lo) and (hi is None or p <= hi)
    return out


def fetch(args) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    rows = []
    for q in load_queries():
        url = find_url(args.base, q["query"], args.path)
        t0 = time.time()
        data = get(url)
        ms = round((time.time() - t0) * 1000)
        # the same query typed without accents must give the same list
        plain = strip_accents(q["query"])
        accent_same = None
        if plain != q["query"]:
            other = get(find_url(args.base, plain, args.path))
            accent_same = (other.get("total") == data.get("total")
                           and [i["product_id"] for i in other.get("items") or []] == [i["product_id"] for i in data.get("items") or []])
        items = data.get("items") or []
        top = items[:K]
        db = db_rows(args.db_container, [int(i["product_id"]) for i in top]) if args.db_container else {}
        und = data.get("understood") or {}
        checked = []
        for rank, it in enumerate(top, 1):
            c = check_item(it, db.get(int(it["product_id"])) if args.db_container else None, q["category"], und)
            checked.append({"rank": rank, "product_id": it["product_id"], "name": it.get("name"),
                            "category": (db.get(int(it["product_id"])) or {}).get("category", it.get("category")),
                            "price_vnd": it.get("price_vnd"), **c})
        rows.append({**q, "url": url, "ms": ms, "total": data.get("total"), "n_items": len(items), "accent_same": accent_same,
                     "understood": und, "unsupported": data.get("unsupported"),
                     "relaxations": data.get("relaxations"), "top": checked})
        print(f"{q['qid']:>2} {data.get('total'):>4}  {q['query']}", file=sys.stderr)
    with open(out / f"{args.label}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    meta = {"base": args.base, "path": args.path, "label": args.label, "k": K, "started_utc": started,
            "finished_utc": datetime.now(timezone.utc).isoformat(), "n_queries": len(rows),
            "db_checked": bool(args.db_container), "queries_file": str(QUERIES.name),
            "summary": summarize(rows)}
    (out / f"{args.label}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta["summary"], ensure_ascii=False, indent=2))


def summarize(rows: list[dict]) -> dict:
    by = defaultdict(Counter)
    cat_ok = Counter()
    price_ok = Counter()
    for r in rows:
        c = r["category"]
        by[c]["queries"] += 1
        by[c]["zero"] += r["total"] == 0
        by[c]["lt10"] += (r["total"] or 0) < K
        for it in r["top"]:
            if it["category_ok"] is not None:
                cat_ok[(c, it["category_ok"])] += 1
            if it["price_ok"] is not None:
                price_ok[it["price_ok"]] += 1
    in_scope = [r for r in rows if r["category"] in SLUG]
    out = {"in_scope": {"queries": len(in_scope), "zero": sum(r["total"] == 0 for r in in_scope),
                        "lt10": sum((r["total"] or 0) < K for r in in_scope)},
           "per_category": {c: dict(by[c]) for c in CAT_ORDER if c in by},
           "top10_category_match": {c: {"ok": cat_ok[(c, True)], "checked": cat_ok[(c, True)] + cat_ok[(c, False)]}
                                    for c in CAT_ORDER if c in SLUG},
           "top10_budget_ok": {"ok": price_ok[True], "checked": price_ok[True] + price_ok[False]},
           "unaccented_same_list": {"same": sum(r.get("accent_same") is True for r in rows),
                                    "checked": sum(r.get("accent_same") is not None for r in rows)}}
    return out


def _load(out: Path, label: str) -> list[dict]:
    return [json.loads(line) for line in (out / f"{label}.jsonl").read_text(encoding="utf-8").splitlines() if line]


def compare(args) -> None:
    out = Path(args.out)
    before, after = _load(out, args.before), _load(out, args.after)
    sb, sa = summarize(before), summarize(after)
    lines = ["| Category | Queries | Zero results before | Zero after | < 10 before | < 10 after |",
             "|---|---|---|---|---|---|"]
    for c in CAT_ORDER:
        if c in sb["per_category"]:
            b, a = sb["per_category"][c], sa["per_category"][c]
            lines.append(f"| {c} | {b['queries']} | {b['zero']} | {a['zero']} | {b['lt10']} | {a['lt10']} |")
    lines.append(f"| **in scope (39)** | {sb['in_scope']['queries']} | {sb['in_scope']['zero']} | {sa['in_scope']['zero']} "
                 f"| {sb['in_scope']['lt10']} | {sa['in_scope']['lt10']} |")
    lines += ["", "| Category | Top-10 items in the intended category, before | after |", "|---|---|---|"]
    for c in CAT_ORDER:
        if c in SLUG:
            b, a = sb["top10_category_match"][c], sa["top10_category_match"][c]
            lines.append(f"| {c} | {b['ok']}/{b['checked']} | {a['ok']}/{a['checked']} |")
    lines.append(f"| budget held (queries with a price) | {sb['top10_budget_ok']['ok']}/{sb['top10_budget_ok']['checked']} "
                 f"| {sa['top10_budget_ok']['ok']}/{sa['top10_budget_ok']['checked']} |")
    ub, ua = sb.get("unaccented_same_list") or {}, sa.get("unaccented_same_list") or {}
    lines.append(f"| same list when typed without accents | {ub.get('same', '–')}/{ub.get('checked', '–')} "
                 f"| {ua.get('same', '–')}/{ua.get('checked', '–')} |")
    lines += ["", "| # | Query | Intended | Total before → after | Category after | Relaxed (after) | Words found / not found |",
              "|---|---|---|---|---|---|---|"]
    for b, a in zip(before, after):
        ub, ua = b["understood"], a["understood"]
        if b["total"] == a["total"] and ub.get("category") == ua.get("category") and \
                [t["product_id"] for t in b["top"]] == [t["product_id"] for t in a["top"]]:
            continue
        rel = ua.get("relaxed") or {}
        words = f"{', '.join(rel.get('matched') or []) or '–'} / {', '.join(rel.get('unmatched') or []) or '–'}" if rel else ""
        cats = Counter(t["category"] for t in a["top"])
        lines.append(f"| {a['qid']} | {a['query']} | {a['category']} | {b['total']} → {a['total']} | "
                     f"{', '.join(f'{k} {v}' for k, v in cats.most_common()) or '–'} | {rel.get('rule', '') or ''} | {words} |")
    md = "\n".join(lines) + "\n"
    (out / "compare.md").write_text(md, encoding="utf-8")
    (out / "compare.json").write_text(json.dumps({"before": sb, "after": sa}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(md)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--base", required=True)
    f.add_argument("--label", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--db-container")
    f.add_argument("--path", default="/api/search")
    c = sub.add_parser("compare")
    c.add_argument("--out", required=True)
    c.add_argument("--before", default="before")
    c.add_argument("--after", default="after")
    args = ap.parse_args(argv)
    fetch(args) if args.cmd == "fetch" else compare(args)


if __name__ == "__main__":
    main()
