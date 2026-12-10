#!/usr/bin/env python3
"""Black-box audit of the advisor assistant (POST /api/assistant) against the product database.

    python scripts/research/assistant_audit.py --api http://100.76.168.97:18000 \
        --out docs/research/data/2026-12-09/t33-assistant/before

Sends every question of scripts/research/assistant_audit_queries.txt once (the page text may
vary between runs when an LLM writes it; the product choice is deterministic for the rule-based
plan), then checks each page against the database, read-only:
  * HTTP status, client latency, meta.latency_ms, meta.model, number_check_failures, warnings
  * every product on the page exists in the database; recommended products are in the asked
    category, within the asked budget, have a price, and pass the line's checks (brand, screen
    size from the spec table, RAM, gaming name, compare names)
  * summary / bullets / reasons: empty answer, language (Vietnamese vs English), unfilled
    placeholders, out-of-scope categories (home appliances), hand-written digits
The API does not report part 1-2 timing separately (T23): only the full page latency is measured.

Database access goes through `--db-cmd` (default: psql in the staging database container),
with SELECT statements only. Writes <out>/raw/<id>.json, <out>/results.json and <out>/summary.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shlex
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_OF_SCOPE = ("máy lạnh", "điều hòa", "điều hoà", "tủ lạnh", "máy giặt", "tivi", "quạt", "nồi cơm", "máy lọc",
                "air conditioner", "fridge", "refrigerator", "washing machine", "television", "electric fan",
                "rice cooker", "purifier", "vacuum")
VI_CHARS = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
GAMING_RE = re.compile(r"\b(gaming|game|rtx\s*\d{3,4}|gtx\s*\d{3,4}|rog\b|tuf\b|nitro\b|predator\b|legion\b|loq\b|"
                       r"katana\b|cyborg\b|victus\b|omen\b|alienware\b|raider\b|strix\b|helios\b|scar\b)", re.I)
BRAND_ALIASES = {"apple": ("apple", "iphone", "ipad", "macbook", "airpods", "watch"), "samsung": ("samsung", "galaxy")}


def fold(text: str | None) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c)).replace("đ", "d")


def load_queries(path: Path) -> list[dict]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        qid, lang, cat, budget, checks, question = line.split("\t")
        out.append({"id": qid, "lang": lang, "category": cat, "max_price": None if budget == "-" else float(budget),
                    "checks": [] if checks == "-" else checks.split(","), "question": question})
    return out


def http(method: str, url: str, body: dict | None = None, timeout: float = 180) -> tuple[int, dict | None, float]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = json.loads(r.read().decode())
            return r.status, payload, time.monotonic() - started
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read().decode())
        except Exception:
            payload = None
        return e.code, payload, time.monotonic() - started
    except Exception as e:  # timeout, connection refused
        return 0, {"error": str(e)}, time.monotonic() - started


def db_rows(db_cmd: str, ids: list[str]) -> dict[str, dict]:
    ids = [i for i in ids if i.isdigit()]
    if not ids:
        return {}
    sql = ("SELECT id, co2e_category, final_price, co2e_kg, replace(name, '|', '/') FROM product "
           f"WHERE id IN ({','.join(ids)})")
    res = subprocess.run(shlex.split(db_cmd) + ["-At", "-c", sql], capture_output=True, text=True, check=True)
    rows = {}
    for line in res.stdout.splitlines():
        pid, cat, price, kg, name = line.split("|", 4)
        rows[pid] = {"category": cat, "price": float(price) if price else None, "co2e_kg": float(kg) if kg else None,
                     "name": name}
    return rows


def spec_number(api: str, pid: str, field: str) -> float | None:
    status, body, _ = http("GET", f"{api}/api/products/{pid}/specs", timeout=30)
    if status != 200 or not body:
        return None
    item = (body.get("normalized") or {}).get(field)
    return item.get("value") if item and isinstance(item.get("value"), (int, float)) else None


def price_extreme(api: str, category: str, order: str) -> float | None:
    """Lowest / highest price the catalogue lists for a category (GET /api/search, priced products, accessories
    excluded the way the web excludes them)."""
    slug = {"laptop": "laptops", "computer_monitor": "monitors", "smartphone": "smartphones", "tablet": "tablets",
            "smartwatch": "smartwatches", "headphone": "headphones"}.get(category)
    if not slug:
        return None
    status, body, _ = http("GET", f"{api}/api/search?category={slug}&sort={order}&has_price=true&page_size=1", timeout=30)
    items = (body or {}).get("items") or [] if status == 200 else []
    return items[0].get("price_vnd") if items else None


def price_check(check: str, recs: list[dict], plan: dict, api: str, category: str) -> tuple[list[str], list[str]]:
    """price=around:X | max:X | min:X | range:A-B | cheapest | priciest -> (issues, notes)."""
    issues, notes = [], []
    spec = check.split("=", 1)[1]
    kind, _, value = spec.partition(":")
    relaxed = set(plan.get("relaxed") or [])
    band = plan.get("price_band") or {}
    if kind in ("cheapest", "priciest"):
        ref = price_extreme(api, category, "price_asc" if kind == "cheapest" else "price_desc")
        first = recs[0]["price"] if recs else None
        if ref is None or first is None:
            issues.append(f"{kind}: no recommended price / no catalogue reference")
        elif first != ref:
            issues.append(f"{kind}: first recommended {first:.0f} != catalogue {ref:.0f}")
        return issues, notes
    if kind == "around":
        target = float(value)
        lo, hi = 0.8 * target, 1.2 * target
    elif kind == "max":
        lo, hi = None, float(value)
    elif kind == "min":
        lo, hi = float(value), None
    else:
        a, b = value.split("-")
        lo, hi = float(a), float(b)
    for r in recs:
        price = r["price"]
        if price is None:
            continue
        inside = (lo is None or price >= lo) and (hi is None or price <= hi)
        if inside:
            continue
        if kind == "around" and band.get("widened") and band.get("min_vnd") is not None \
                and band["min_vnd"] <= price <= band["max_vnd"]:
            r["disclosed"] = f"outside ±20 % but inside the widened band the page states ({band.get('pct')} %)"
        elif relaxed & {"budget", "price"}:
            r["disclosed"] = "outside the asked price, the page says nothing fits"
        else:
            r["problems"].append(f"price {price:.0f} outside {lo or 0:.0f}–{hi or float('inf'):.0f}")
    if any(r.get("disclosed") for r in recs):
        notes.append("price: some products outside the asked price, page says so")
    return issues, notes


def page_texts(page: dict) -> list[str]:
    texts = [page.get("summary") or ""]
    for s in page.get("sections", []):
        if s.get("type") == "why_low_co2":
            texts += s.get("bullets", [])
        if s.get("type") == "recommendations":
            texts += list((s.get("reasons") or {}).values())
    return [t for t in texts if t]


def language_of(text: str) -> str | None:
    if not text.strip():
        return None
    return "vi" if VI_CHARS.search(text) else "en"


def audit_one(q: dict, page: dict | None, db: dict[str, dict], api: str) -> dict:
    issues: list[str] = []
    notes: list[str] = []     # limits the page itself tells the shopper (not counted as defects)
    if not page:
        return {"issues": ["no page"], "notes": [], "recommended": []}
    plan = page.get("plan") or {}
    relaxed_budget = "budget" in (plan.get("relaxed") or [])
    rec_ids: list[str] = []
    for s in page.get("sections", []):
        if s.get("type") == "recommendations":
            rec_ids = [str(i) for i in s.get("product_ids", [])]
    products = page.get("products") or {}
    missing = [pid for pid in products if pid not in db]
    if missing:
        issues.append(f"products not in DB: {missing}")
    recs = []
    for pid in rec_ids:
        row = db.get(pid, {})
        r = {"id": pid, "name": row.get("name"), "category": row.get("category"), "price": row.get("price"),
             "co2e_kg": row.get("co2e_kg"), "problems": []}
        if q["category"] not in ("-", "unsupported") and row.get("category") != q["category"]:
            r["problems"].append(f"category {row.get('category')} != {q['category']}")
        if row.get("price") is None:
            r["problems"].append("no price")
        elif q["max_price"] and row["price"] > q["max_price"]:
            if relaxed_budget:
                r["disclosed"] = f"over budget ({row['price']:.0f} > {q['max_price']:.0f}), page says so"
            else:
                r["problems"].append(f"over budget ({row['price']:.0f} > {q['max_price']:.0f})")
        name = fold(row.get("name"))
        for check in q["checks"]:
            if check == "gaming" and not GAMING_RE.search(row.get("name") or ""):
                r["problems"].append("not a gaming model (name)")
            elif check.startswith("brand="):
                brand = check.split("=", 1)[1].lower()
                if not any(w in name for w in BRAND_ALIASES.get(brand, (brand,))):
                    r["problems"].append(f"brand is not {brand}")
            elif check.startswith("screen="):
                want = float(check.split("=", 1)[1])
                got = spec_number(api, pid, "screen_inch")
                if got is None:   # the name, as written by the shop
                    m = re.search(r"\b(\d{2}(?:[.,]\d)?)\s*(?:inch|\"|”)", row.get("name") or "", re.I)
                    got = float(m.group(1).replace(",", ".")) if m else None
                r["screen_inch"] = got
                if got is None:
                    r["problems"].append("screen size unknown")
                elif abs(got - want) > 0.6:
                    r["problems"].append(f"screen {got} != {want}")
            elif check.startswith("price="):
                pass   # whole-list check below
            elif check.startswith("ram>="):
                want = float(check.split("=", 1)[1])
                got = spec_number(api, pid, "ram_gb")
                r["ram_gb"] = got
                if got is None:
                    r["problems"].append("RAM unknown")
                elif got < want:
                    r["problems"].append(f"RAM {got} < {want}")
        recs.append(r)
    for check in q["checks"]:
        if check.startswith("names="):
            for want in check.split("=", 1)[1].split("|"):
                if not any(all(w in fold(r["name"]) for w in want.split()) for r in recs):
                    missing = " ".join(plan.get("compare_missing") or [])
                    if all(w in missing for w in want.split()):
                        notes.append(f"compare: '{want}' not in DB, page says so")
                    else:
                        issues.append(f"compare: no recommended product matches '{want}'")
    for check in q["checks"]:
        if check.startswith("price="):
            i, n = price_check(check, recs, plan, api, q["category"])
            issues += i
            notes += n
    keys = [re.sub(r"\s-\s.*$|\(.*?\)", "", fold(r["name"])).strip() for r in recs]
    if len(set(keys)) < len(keys):
        issues.append("same model recommended twice (shop or colour variant)")
    bad = [r for r in recs if r["problems"]]
    if bad:
        issues.append(f"{len(bad)}/{len(recs)} recommended products fail a constraint")
    texts = page_texts(page)
    joined = " ".join(texts)
    # product names are the shop's (Vietnamese) text: leave them out of the language check
    names = sorted({n for p in products.values() for n in (p.get("name"), p.get("display_name")) if n}, key=len, reverse=True)
    prose = joined
    for n in names:
        prose = prose.replace(n, " ")
    if q["category"] == "unsupported":
        if recs:
            issues.append("recommends products for a category the catalogue does not carry")
    elif not recs and q["category"] != "-":
        if plan.get("compare_missing") or (plan.get("retrieval") == "structured" and (page.get("summary") or "").strip()):
            notes.append("no recommendation, page says nothing matches")
        else:
            issues.append("no recommendation")
    if relaxed_budget:
        notes.append("nothing within budget: cheapest matches shown, page says so")
    if not (page.get("summary") or "").strip():
        issues.append("empty summary")
    lang = language_of(prose)
    if lang and lang != q["lang"]:
        issues.append(f"answer language {lang} != question language {q['lang']}")
    if "{{" in joined or "}}" in joined:
        issues.append("unfilled placeholder in text")
    low = joined.lower()
    # whole words only ("tivi" is inside "productivity")
    hits = [w for w in OUT_OF_SCOPE if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", low) and w not in q["question"].lower()]
    if hits and q["category"] == "unsupported" and plan.get("unsupported"):
        notes.append(f"names the unsupported category to say it has no data: {hits}")
    elif hits:
        issues.append(f"mentions out-of-scope category: {hits}")
    meta = page.get("meta") or {}
    if meta.get("number_check_failures"):
        issues.append(f"number_check_failures={meta['number_check_failures']}")
    return {"issues": issues, "notes": notes, "recommended": recs, "texts": texts, "answer_lang": lang}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://100.76.168.97:18000")
    ap.add_argument("--queries", default=str(HERE / "assistant_audit_queries.txt"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--db-cmd", default="docker exec staging-database psql -U postgres -d smart_product_finder")
    ap.add_argument("--only", default="", help="comma-separated question ids")
    ap.add_argument("--rescore", action="store_true",
                    help="re-check the pages saved in <out>/raw (no request to the assistant)")
    args = ap.parse_args(argv)

    out = Path(args.out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    queries = load_queries(Path(args.queries))
    if args.only:
        keep = set(args.only.split(","))
        queries = [q for q in queries if q["id"] in keep or any(c == f"parent={q['id']}" for k in queries
                                                                 if k["id"] in keep for c in k["checks"])]
    _, llm, _ = http("GET", f"{args.api}/api/llm", timeout=15)
    run = {"date": dt.datetime.now().isoformat(timespec="seconds"), "api": args.api, "rescored": args.rescore,
           "model": (llm or {}).get("model"), "queries": args.queries, "runs_per_question": 1, "results": []}
    page_ids: dict[str, str] = {}
    for q in queries:
        parent = next((c.split("=", 1)[1] for c in q["checks"] if c.startswith("parent=")), None)
        body = {"message": q["question"], "lang": q["lang"], "parent_id": page_ids.get(parent) if parent else None}
        if args.rescore:
            saved = json.loads((out / "raw" / f"{q['id']}.json").read_text())
            body, status, resp, seconds = saved["request"], saved["status"], saved["response"], saved["seconds"]
        else:
            status, resp, seconds = http("POST", f"{args.api}/api/assistant", body)
        page = (resp or {}).get("page") if status == 200 else None
        if page:
            page_ids[q["id"]] = page["id"]
        if not args.rescore:
            (out / "raw" / f"{q['id']}.json").write_text(json.dumps({"request": body, "status": status, "seconds": seconds,
                                                                    "response": resp}, ensure_ascii=False, indent=1))
        db = db_rows(args.db_cmd, list((page or {}).get("products", {}).keys()))
        checked = audit_one(q, page, db, args.api)
        meta = (page or {}).get("meta") or {}
        result = {"id": q["id"], "question": q["question"], "lang": q["lang"], "expected_category": q["category"],
                  "max_price": q["max_price"], "checks": q["checks"], "status": status,
                  "client_s": round(seconds, 2), "latency_ms": meta.get("latency_ms"), "model": meta.get("model"),
                  "number_check_failures": meta.get("number_check_failures"),
                  "warnings": (page or {}).get("warnings"), "plan": (page or {}).get("plan"),
                  "summary": (page or {}).get("summary"), "retrieval": ((page or {}).get("plan") or {}).get("retrieval"),
                  "tools": meta.get("tools"), "llm_usage": meta.get("llm_usage"), **checked}
        if "cheaper" in q["checks"] and parent:
            before = [x["price"] for r in run["results"] if r["id"] == parent for x in r["recommended"] if x["price"]]
            cap = min(before) if before else None
            dear = [x["id"] for x in result["recommended"] if cap and x["price"] and x["price"] >= cap]
            if dear:
                result["issues"].append(f"not cheaper than the previous page's cheapest ({cap:.0f}): {dear}")
        run["results"].append(result)
        print(f"{q['id']} {status} {seconds:5.1f}s issues={len(checked['issues'])} {q['question'][:50]}", flush=True)

    (out / "results.json").write_text(json.dumps(run, ensure_ascii=False, indent=1))
    res = run["results"]
    if args.rescore:
        models = [r["model"] for r in res if r["model"]]
        run["model"] = max(set(models), key=models.count) if models else None
    lines = [f"# Assistant audit {run['date']}", "", f"API {run['api']} · model `{run['model']}` · one run per question", "",
             "| id | status | page s | failures | recommended (ok/total) | recommended prices | retrieval / tools | issues | disclosed by the page | question |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in res:
        recs = r["recommended"]
        ok = sum(1 for x in recs if not x["problems"])
        prices = ", ".join(f"{x['price'] / 1e6:g}M" for x in recs if x.get("price")) or "—"
        tools = ", ".join(t.get("name", "?") for t in (r.get("tools") or [])) or "—"
        lines.append(f"| {r['id']} | {r['status']} | {r['client_s']} | {r['number_check_failures']} | {ok}/{len(recs)} | "
                     f"{prices} | {r.get('retrieval') or '—'} / {tools} | {'; '.join(r['issues']) or '—'} | {'; '.join(r.get('notes') or []) or '—'} | {r['question']} |")
    with_issue = sum(1 for r in res if r["issues"])
    recs_all = [x for r in res for x in r["recommended"]]
    lat = sorted(r["client_s"] for r in res if r["status"] == 200)
    totals = {"questions": len(res), "http_200": sum(1 for r in res if r["status"] == 200),
              "questions_with_issue": with_issue,
              "recommended_total": len(recs_all), "recommended_ok": sum(1 for x in recs_all if not x["problems"]),
              "number_check_failures": sum(r["number_check_failures"] or 0 for r in res),
              "latency_p50_s": lat[len(lat) // 2] if lat else None, "latency_max_s": lat[-1] if lat else None}
    price = [r for r in res if any(c.startswith("price=") for c in r["checks"])]
    price_recs = [x for r in price for x in r["recommended"]]
    usage = [r["llm_usage"] for r in res if r.get("llm_usage")]
    totals.update({
        "price_questions": len(price), "price_questions_with_issue": sum(1 for r in price if r["issues"]),
        "price_recommended_total": len(price_recs), "price_recommended_ok": sum(1 for x in price_recs if not x["problems"]),
        "price_recommended_disclosed": sum(1 for x in price_recs if x.get("disclosed")),
        "llm_input_tokens": sum(u.get("input_tokens", 0) for u in usage),
        "llm_cached_input_tokens": sum(u.get("cached_input_tokens", 0) for u in usage),
        "llm_output_tokens": sum(u.get("output_tokens", 0) for u in usage),
        "llm_calls": sum(u.get("calls", 0) for u in usage),
        "mcp_tool_calls": sum(len(r.get("tools") or []) for r in res),
    })
    run["totals"] = totals
    (out / "results.json").write_text(json.dumps(run, ensure_ascii=False, indent=1))
    lines += ["", "Totals: " + json.dumps(totals)]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(totals))
    return 0


if __name__ == "__main__":
    sys.exit(main())
