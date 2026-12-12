"""Build the partner part of the reference catalogue from the partner PCF sheet.

The output (118 references, 12/2026) was merged into data/seed/carbon_reference.json
on 12/12/2026; rerun it to rebuild that part after the sheet changes.

The sheet holds one row per product model. The partner and a follow-up web search
filled it in from manufacturer reports (PCF / PER / EPD) only.

Every row with a figure becomes one reference, after merging duplicates. A row marked
exact_model_match = yes also lists the product_url of its listings: the estimator then
uses that figure as the manufacturer figure for those listings (step B1, human-checked
match). Rows marked "no" (same series, other configuration) are references only, so
they can feed the neighbour average (B2) and the category model (B3b).

    python scripts/research/build_partner_reference_seed.py \
        --sheet docs/research/data/2026-12-11/partner-pcf/merged/partner_filled.csv \
        --products docs/research/data/2026-12-11/partner-pcf/merged/products_live_2026-12-11.csv \
        --out <partner.json>
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]

DOMAIN_BRAND = {
    "lenovo": "Lenovo", "samsung": "Samsung", "apple": "Apple", "dell": "Dell", "asus": "ASUS",
    "hp.com": "HP", "honor": "HONOR", "acer": "Acer", "logitech": "Logitech", "lgmonitorpc": "LG",
    "viewsonic": "ViewSonic", "vivo": "vivo", "static.pub": "Lenovo",
}


def slug_table() -> dict[str, str]:
    src = (ROOT / "backend/services/etl-worker/data/process/carbon_estimator.py").read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "_SLUG_TO_REF":
            return ast.literal_eval(node.value)
    raise RuntimeError("_SLUG_TO_REF not found")


def brand_of(row: dict) -> str:
    host = urlparse(row.get("source_url") or "").netloc.lower()
    for key, brand in DOMAIN_BRAND.items():
        if key in host:
            return brand
    return (row.get("matched_model_name") or row["model"]).split(" ")[0]


def build(sheet: Path, products: Path) -> list[dict]:
    slug_to_ref = slug_table()
    prod = {int(p["id"]): p for p in csv.DictReader(open(products, encoding="utf-8"))}
    refs: dict[tuple, dict] = {}
    for row in csv.DictReader(open(sheet, encoding="utf-8-sig")):
        kg = (row.get("pcf_kg_co2e") or "").strip()
        if not kg:
            continue
        ids = [int(x) for x in row["product_ids"].split(";") if x.strip()]
        slug = prod[ids[0]]["category"]
        exact = (row.get("exact_model_match") or "").strip().lower() == "yes"
        name = (row.get("matched_model_name") or row["model"]).strip()
        source_url = (row.get("source_url") or "").strip()
        key = (name.lower(), float(kg), source_url)
        ref = refs.get(key)
        if ref is None:
            scope = (row.get("scope") or "").lower()
            ref = refs[key] = {
                "name": name,
                "category": slug_to_ref.get(slug, slug),
                "brand": brand_of(row),
                "co2e_kg": float(kg),
                "scope": "cradle-to-grave" if "grave" in scope or "life" in scope else (row.get("scope") or "").strip(),
                "source": " · ".join(x for x in ((row.get("report_title") or "").strip(),
                                                  (row.get("report_date") or "").strip()) if x),
                "source_url": source_url,
                "verification": ("Partner đối chiếu tay, đúng mẫu" if exact else "Partner đối chiếu tay, cùng dòng máy")
                                + f" (truy cập {(row.get('access_date') or '').strip()})",
                "exact_model_match": exact,
                "product_urls": [],
                "lifetime_years": (row.get("lifetime_years_in_report") or "").strip() or None,
                "use_region": (row.get("use_region_in_report") or "").strip() or None,
                "use_share_pct": (row.get("use_share_pct") or "").strip() or None,
                "notes": (row.get("partner_notes") or "").strip()[:500],
            }
        if exact:
            ref["exact_model_match"] = True
            for pid in ids:
                url = prod[pid]["product_url"] if "product_url" in prod[pid] else None
                if url and url not in ref["product_urls"]:
                    ref["product_urls"].append(url)
    return sorted(refs.values(), key=lambda r: (r["category"], r["name"]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", type=Path, required=True)
    ap.add_argument("--products", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    refs = build(args.sheet, args.products)
    args.out.write_text(json.dumps(refs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(refs)} references, {sum(r['exact_model_match'] for r in refs)} exact, "
          f"{sum(len(r['product_urls']) for r in refs)} listings matched -> {args.out}")


if __name__ == "__main__":
    main()
