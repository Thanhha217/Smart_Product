"""GET /products/{id}/specs: the shop's own spec rows of one product (product_spec, filled by
etl-worker from the crawler, T7), the numbers read from them and the rows sorted into parts.

A database made before T7 has no product_spec table: every product then answers with no specs
(and the search cards say has_specs = false) instead of an error.
"""
from __future__ import annotations

from sqlmodel import Session, text

from spec_normalize import normalize, parts
from spec_translate import translate

LANGS = ("vi", "en")

SPEC_TABLE = "SELECT to_regclass('public.product_spec') IS NOT NULL"
HAS_SPECS_SQL = "EXISTS (SELECT 1 FROM product_spec s WHERE s.product_id = p.id)"


def has_spec_table(session) -> bool:
    return bool(session.exec(text(SPEC_TABLE)).one()[0])


def specs_for(engine, product_id: int, lang: str = "vi") -> dict | None:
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
    return build(dict(product), rows, lang)


def _row_en(row: dict) -> dict:
    return {**row, "group": translate(row.get("group")), "key": translate(row.get("key")),
            "value": translate(row.get("value"))}


def _normalized_en(normalized: dict) -> dict:
    """The parsed numbers stay as they are; only the words beside them are translated (the row's
    key and value, and the place of origin, which is text)."""
    out = {}
    for field, item in normalized.items():
        value = item["value"]
        out[field] = {**item, "value": translate(value) if isinstance(value, str) else value,
                      "from_key": translate(item.get("from_key")), "from_value": translate(item.get("from_value"))}
    return out


def build(product: dict, rows: list[dict], lang: str = "vi") -> dict:
    """lang="en": group names, keys and values in English (spec_translate). The numbers
    (`normalized`) and the part of each row are worked out on the shop's Vietnamese first."""
    lang = lang if lang in LANGS else "vi"
    specs = [{"group": r["group_name"], "key": r["spec_key"], "value": r["spec_value"]} for r in rows]
    scraped = max((r["scraped_at"] for r in rows if r.get("scraped_at")), default=None)
    normalized, grouped = normalize(specs), parts(specs)
    if lang == "en":
        specs = [_row_en(r) for r in specs]
        normalized = _normalized_en(normalized)
        grouped = [{"part": p["part"], "rows": [_row_en(r) for r in p["rows"]]} for p in grouped]
    return {
        "product_id": str(product["id"]),
        "name": (product.get("name") or "").strip(),
        "display_name": (product.get("display_name") or product.get("name") or "").strip(),
        "category": product.get("category"),
        "count": len(specs),
        # every row of one product comes from the same page read (the loader replaces them together)
        "source_url": rows[0]["source_url"] if rows else None,
        "scraped_at": scraped.isoformat(timespec="seconds") if hasattr(scraped, "isoformat") else scraped,
        "lang": lang,
        "specs": specs,
        "normalized": normalized,
        "parts": grouped,
    }
