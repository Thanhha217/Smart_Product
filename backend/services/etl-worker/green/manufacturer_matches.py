"""Step B1 by listing: manufacturer figures matched to a listing by hand.

The partner sheet (data/seed/carbon_reference_partner.json) records, for each
manufacturer report that covers exactly the model sold, the product_url of the
listings it covers. Shop titles rarely contain the report's model name word for
word (e.g. "AirPods 5" vs "AirPods 5 with Wireless Charging Case"), so the name
rule of green.matching misses them; this table carries the human-checked match.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Mapping

PARTNER_FILE = Path(__file__).resolve().parents[1] / "data" / "seed" / "carbon_reference_partner.json"


def listing_matches(rows: list[Mapping]) -> dict[str, dict]:
    """product_url -> reference, for references marked exact_model_match with product_urls."""
    out: dict[str, dict] = {}
    for row in rows:
        if not row.get("exact_model_match"):
            continue
        ref = {"name": row["name"], "category": row.get("category"), "brand": row.get("brand"),
               "co2e_kg": float(row["co2e_kg"]), "source": row.get("source"), "url": row.get("source_url")}
        for url in row.get("product_urls") or []:
            out[url.strip()] = ref
    return out


@lru_cache(maxsize=1)
def _table(path: str = str(PARTNER_FILE)) -> dict[str, dict]:
    p = Path(path)
    if not p.exists():
        return {}
    return listing_matches(json.loads(p.read_text(encoding="utf-8")))


def match_listing(product_url: str | None) -> dict | None:
    """Manufacturer reference matched by hand to this listing, or None."""
    if not product_url:
        return None
    return _table().get(product_url.strip())
