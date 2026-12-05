"""Query-product match features (offline experiment, T2 follow-up).

The 7 production features say nothing about whether a product is the TYPE or BRAND the shopper
asked for; only the cosine similarity does, and CLIP reads Vietnamese poorly. These features reuse
the tested query parser of db-search (search_query.parse_query, vi/en/fr) on both the query and
the product name:

    category_match  1 same category, 0 different, 0.5 unknown (either side has none)
    brand_match     1 same brand,    0 different, 0.5 unknown
    term_overlap    share of the query's folded words that appear in the folded product name
    in_budget       1 price within the budget written in the query, 0 outside, 0.5 no budget
"""

from __future__ import annotations

import sys
from pathlib import Path

_DB_SEARCH = Path(__file__).resolve().parents[2] / "db-search"
if _DB_SEARCH.exists() and str(_DB_SEARCH) not in sys.path:
    sys.path.insert(0, str(_DB_SEARCH))

from search_query import fold, parse_query  # noqa: E402

NAMES = ["category_match", "brand_match", "term_overlap", "in_budget"]


def _match(a, b) -> float:
    if not a or not b:
        return 0.5
    return 1.0 if a == b else 0.0


def query_features(query: str, name: str | None, price: float | None) -> list[float]:
    q = parse_query(query)
    p = parse_query(name or "")
    words = [w for w in fold(query).split() if len(w) > 1]
    folded_name = f" {fold(name)} "
    overlap = sum(1 for w in words if f" {w} " in folded_name) / len(words) if words else 0.0
    if q.min_price is None and q.max_price is None:
        budget = 0.5
    elif not price or price <= 0:
        budget = 0.0
    else:
        ok_low = q.min_price is None or price >= q.min_price
        ok_high = q.max_price is None or price <= q.max_price
        budget = 1.0 if ok_low and ok_high else 0.0
    return [_match(q.category, p.category), _match(q.brand, p.brand), round(overlap, 4), budget]
