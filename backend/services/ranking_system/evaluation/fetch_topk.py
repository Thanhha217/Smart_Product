"""T18: record the top-k results the DEPLOYED search returns, through the public gateway (read-only).

Two sources, both called exactly as the web front end calls them (frontend/src/api/client.js):

    find   GET  /api/search?q=<q>&sort=relevance&page=1&page_size=24   (Find products page, /search)
    query  POST /query?q=<q>&limit=12  body {}                         (FAISS + CatBoost + CO2 RRF;
                                                                        CO2 book shelf, WebMCP)

The first k items are kept. Each distinct product is then read once from GET /product/<id> so the
judge sees the same fields as in T2 (name, platform, final_price, product_rating 0-1, review_count,
description). The category is kept as `category_name` for the per-category report only: T2's
candidate rows had no category, so it is not passed to the judge.

    python -m evaluation.fetch_topk --base http://127.0.0.1:8010 --source find \
        --queries evaluation/queries_6cat.txt --queries evaluation/queries_out_of_scope.txt \
        --out <dir>/find_top10.jsonl

Only GET/POST search and product reads; nothing is written to the site. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

FIND_PAGE_SIZE = 24      # frontend/src/lib/searchState.js PAGE_SIZE
QUERY_LIMIT = 12         # api.searchProducts default (BookShelf)


def _http(method: str, url: str, timeout: float = 180.0) -> dict:
    data = b"{}" if method == "POST" else None
    req = urllib.request.Request(url, data=data, method=method, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def find_url(base: str, q: str) -> str:
    qs = urllib.parse.urlencode({"q": q, "sort": "relevance", "page": 1, "page_size": FIND_PAGE_SIZE})
    return f"{base}/api/search?{qs}"


def query_url(base: str, q: str) -> str:
    return f"{base}/query?q={urllib.parse.quote(q)}&limit={QUERY_LIMIT}"


def ids_from_find(payload: dict) -> list[int]:
    return [int(it["product_id"]) for it in payload.get("items") or []]


def ids_from_query(payload: dict) -> list[int]:
    products = payload.get("products")
    if isinstance(products, dict):
        products = products.get("products")
    return [int(p["product"]["id"]) for p in products or []]


def product_row(detail: dict) -> dict:
    """GET /product/<id> payload -> the judge's product fields."""
    outer = detail["product"]
    inner = outer["product"]
    return {
        "product_id": int(inner["id"]),
        "name": inner.get("name"),
        "platform": outer.get("platform_name"),
        "final_price": inner.get("final_price"),
        "product_rating": inner.get("product_rating"),
        "review_count": inner.get("review_count"),
        "description": (inner.get("description") or "")[:600],
        "category_name": outer.get("category_name"),
        "product_url": inner.get("product_url"),
    }


def read_queries(paths: list[Path]) -> list[tuple[str, str]]:
    """(query, query-set file stem), in file order."""
    out = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append((line.strip(), path.stem))
    return out


def fetch(base: str, source: str, queries: list[tuple[str, str]], k: int, out: Path, http=_http) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    details: dict[int, dict] = {}
    meta = {"base": base, "source": source, "k": k, "started_utc": datetime.now(timezone.utc).isoformat(),
            "n_queries": len(queries), "per_query": []}
    rows = []
    for qid, (query, qset) in enumerate(queries, 1):
        url = find_url(base, query) if source == "find" else query_url(base, query)
        t0 = time.perf_counter()
        payload = http("GET" if source == "find" else "POST", url)
        ms = round((time.perf_counter() - t0) * 1000)
        ids = (ids_from_find(payload) if source == "find" else ids_from_query(payload))[:k]
        extra = {}
        if source == "find":
            extra = {"total": payload.get("total"), "understood": payload.get("understood"),
                     "unsupported": payload.get("unsupported"), "relaxations": payload.get("relaxations"),
                     "effective_sort": payload.get("effective_sort")}
        meta["per_query"].append({"qid": qid, "query": query, "set": qset, "url": url, "ms": ms,
                                  "n_results": len(ids), **extra})
        for rank, pid in enumerate(ids, 1):
            if pid not in details:
                details[pid] = product_row(http("GET", f"{base}/product/{pid}"))
            rows.append({"qid": qid, "query": query, "query_set": qset, "source": source, "rank": rank,
                         **details[pid], "ranks": {source: rank}})
        print(f"[{qid}/{len(queries)}] {query}: {len(ids)} results ({ms} ms)", flush=True)
    with out.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    meta["finished_utc"] = datetime.now(timezone.utc).isoformat()
    meta["n_rows"] = len(rows)
    out.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8010")
    parser.add_argument("--source", choices=("find", "query"), required=True)
    parser.add_argument("--queries", type=Path, action="append", required=True)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    fetch(args.base.rstrip("/"), args.source, read_queries(args.queries), args.k, args.out)


if __name__ == "__main__":
    main()
