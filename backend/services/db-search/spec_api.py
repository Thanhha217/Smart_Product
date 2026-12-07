"""GET /products/{id}/specs: the shop's own spec rows of one product (product_spec, filled by
etl-worker from the crawler, T7), the numbers read from them and the rows sorted into parts.

A database made before T7 has no product_spec table: every product then answers with no specs
(and the search cards say has_specs = false) instead of an error.
"""
from __future__ import annotations

from sqlmodel import Session, text

from spec_normalize import normalize, parts

SPEC_TABLE = "SELECT to_regclass('public.product_spec') IS NOT NULL"
HAS_SPECS_SQL = "EXISTS (SELECT 1 FROM product_spec s WHERE s.product_id = p.id)"


def has_spec_table(session) -> bool:
    return bool(session.exec(text(SPEC_TABLE)).one()[0])


def specs_for(engine, product_id: int) -> dict | None:
    """None when the product does not exist."""
    with Session(engine) as session:
        product = session.exec(text("""
            SELECT p.id, p.name, p.display_name, p.product_url, c.slug AS category
            FROM product p JOIN category c ON c.id = p.category_id WHERE p.id = :id"""),
            params={"id": product_id}).mappings().first()
        if product is None:
            return None
        rows = []
        if has_spec_table(session):
            rows = [dict(r) for r in session.exec(text("""
                SELECT group_name, spec_key, spec_value, source_url, scraped_at
                FROM product_spec WHERE product_id = :id ORDER BY id"""), params={"id": product_id}).mappings().all()]
    return build(dict(product), rows)


def build(product: dict, rows: list[dict]) -> dict:
    specs = [{"group": r["group_name"], "key": r["spec_key"], "value": r["spec_value"]} for r in rows]
    scraped = max((r["scraped_at"] for r in rows if r.get("scraped_at")), default=None)
    return {
        "product_id": str(product["id"]),
        "name": (product.get("name") or "").strip(),
        "display_name": (product.get("display_name") or product.get("name") or "").strip(),
        "category": product.get("category"),
        "count": len(specs),
        # every row of one product comes from the same page read (the loader replaces them together)
        "source_url": rows[0]["source_url"] if rows else None,
        "scraped_at": scraped.isoformat(timespec="seconds") if hasattr(scraped, "isoformat") else scraped,
        "specs": specs,
        "normalized": normalize(specs),
        "parts": parts(specs),
    }
