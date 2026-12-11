"""Recompute CO2 for the products already in Postgres, without touching any search index.

Used when the reference catalogue changes (data/seed/*.json) or the CO2 method changes.
tools.backfill does the same but also rewrites the FAISS text index; this tool only
writes the co2e_* columns.

    # report only (default): counts by source before/after, nothing written
    docker compose -f docker-compose.dev.yml run --rm --no-deps backend-etl-worker python -m tools.recompute_co2
    # write the new numbers (take a pg_dump first)
    ... python -m tools.recompute_co2 --apply --report /tmp/co2_recompute.csv

Each product goes through carbon_estimator.estimate_product_co2e on a copy whose CO2
columns are cleared, so step 1 ("already estimated") never returns the old number.
"""
from __future__ import annotations

import argparse
import csv
import time
from collections import Counter

from sqlmodel import Session, select

from data import engine
from data.process import carbon_estimator
from data.process.data_transformer import encode_texts
from data.schemes.category import Category
from data.schemes.product import Product
from data.seed.carbon_seeder import seed_carbon_reference

BATCH = 64
CO2_COLUMNS = ("co2e_kg", "co2e_source", "co2e_confidence", "co2e_explanation", "co2e_explanation_vi",
               "co2e_category", "co2e_references", "co2e_detail", "co2e_breakdown")


def _text(p: Product) -> str:
    return f"{p.name or ''} {p.description or ''}".strip()


class _Scratch:
    """Stand-in for a Product with empty CO2 columns (estimate_product_co2e fills it in place)."""

    def __init__(self, product: Product):
        for attr in ("id", "name", "description", "final_price", "product_url", "category_id"):
            setattr(self, attr, getattr(product, attr))
        for col in CO2_COLUMNS:
            setattr(self, col, None)


def recompute(apply: bool, report: str | None, limit: int = 0) -> dict:
    seed_carbon_reference()
    carbon_estimator._already_estimated = lambda product: None  # recompute every product
    with Session(engine) as session:
        slugs = {c.id: c.slug for c in session.exec(select(Category)).all()}
        ids = list(session.exec(select(Product.id).order_by(Product.id)).all())
    if limit:
        ids = ids[:limit]
    before, after, changed, rows = Counter(), Counter(), 0, []
    started = time.monotonic()
    for start in range(0, len(ids), BATCH):
        with Session(engine) as session:
            products = session.exec(select(Product).where(Product.id.in_(ids[start:start + BATCH]))).all()
            vectors = encode_texts([_text(p) for p in products])
            for product, vector in zip(products, vectors):
                before[product.co2e_source or "empty"] += 1
                new = _Scratch(product)
                if vector:
                    carbon_estimator.estimate_product_co2e(new, vector, slugs.get(product.category_id))
                after[new.co2e_source or "empty"] += 1
                if (new.co2e_kg, new.co2e_source) != (product.co2e_kg, product.co2e_source):
                    changed += 1
                rows.append({"id": product.id, "name": product.name, "old_kg": product.co2e_kg,
                             "old_source": product.co2e_source, "new_kg": new.co2e_kg, "new_source": new.co2e_source})
                if apply and vector:
                    for col in CO2_COLUMNS:
                        setattr(product, col, getattr(new, col))
                    session.add(product)
            if apply:
                session.commit()
        print(f"{min(start + BATCH, len(ids))}/{len(ids)} ({time.monotonic() - started:.0f} s)", flush=True)
    if report:
        with open(report, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    summary = {"products": len(ids), "changed": changed, "before": dict(before), "after": dict(after),
               "applied": apply}
    print(summary, flush=True)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the new numbers (default: report only)")
    ap.add_argument("--report", help="CSV with old/new number per product")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    recompute(args.apply, args.report, args.limit)


if __name__ == "__main__":
    main()
