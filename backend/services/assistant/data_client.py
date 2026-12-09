"""Reads product data from db-search. Nothing here computes CO2: the numbers are
the ones etl-worker stored (product.co2e_kg), so every page shows the same figure."""
from __future__ import annotations

import os
from typing import Any

import requests

DB_SEARCH_URL = os.environ.get("DB_SEARCH_URL", "http://smartproductfinder-db-search:8061")
TIMEOUT = float(os.environ.get("DB_SEARCH_TIMEOUT_S", "60"))


def card(item: dict[str, Any]) -> dict[str, Any]:
    """ProductCard of docs/demo/api-contract.md from a db-search item."""
    p = item.get("product") or {}
    rating = p.get("product_rating")
    return {
        "product_id": str(p.get("id")),
        "name": p.get("name"),
        # short name without the shop's Vietnamese category prefix ("Điện thoại iPhone 16" -> "iPhone 16"),
        # set by etl-worker (display_name.py); the full name on older rows
        "display_name": (p.get("display_name") or p.get("name") or "").strip() or None,
        "price_vnd": p.get("final_price"),
        "platform": item.get("platform_name"),
        "image_url": item.get("image_url"),
        "product_url": p.get("product_url"),
        "category": p.get("co2e_category"),
        "co2e_kg": p.get("co2e_kg"),
        "co2e_source": p.get("co2e_source") if p.get("co2e_kg") is not None else None,
        "co2e_confidence": p.get("co2e_confidence"),
        "green_score": p.get("green_score"),
        "rating": round(rating * 5, 1) if isinstance(rating, (int, float)) and rating >= 0 else None,
        "review_count": p.get("review_count"),
    }


def row(item: dict[str, Any]) -> dict[str, Any]:
    """The fields green.explain needs."""
    return dict(item.get("product") or {})


def search(query: str, limit: int = 32) -> list[dict]:
    r = requests.post(f"{DB_SEARCH_URL}/query", params={"q": query, "limit": limit}, json={}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json().get("products", [])


def product(product_id: str) -> dict | None:
    r = requests.get(f"{DB_SEARCH_URL}/product/{product_id}", timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    return None if not data or "error" in data else data


def related(product_id: str, limit: int = 6) -> dict | None:
    r = requests.get(f"{DB_SEARCH_URL}/products/{product_id}/related", params={"limit": limit}, timeout=TIMEOUT)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def stats(category: str | None, product_id: str | None = None) -> dict | None:
    if not category:
        return None
    params = {"product_id": product_id} if product_id else {}
    r = requests.get(f"{DB_SEARCH_URL}/categories/{category}/stats", params=params, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    return data if data.get("n") else None


def understand(message: str) -> dict:
    """db-search's reading of a sentence (GET /search `understood` + `unsupported`): category slug, brand,
    min/max price, low-CO2 intent. One row is fetched only to get the parse."""
    r = requests.get(f"{DB_SEARCH_URL}/search", params={"q": message, "page_size": 1}, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    return {**(data.get("understood") or {}), "unsupported": data.get("unsupported")}


def browse(category: str | None = None, brand: str | None = None, min_price: float | None = None,
           max_price: float | None = None, q: str | None = None, sort: str = "co2_asc", max_items: int = 192) -> list[dict]:
    """Search cards (db-search GET /search items) matching explicit filters, products with a price only."""
    params = {k: v for k, v in {"category": category, "brand": brand, "min_price": min_price, "max_price": max_price,
                                "q": q, "sort": sort, "has_price": "true", "page_size": 48}.items() if v is not None}
    out: list[dict] = []
    page = 1
    while len(out) < max_items:
        r = requests.get(f"{DB_SEARCH_URL}/search", params={**params, "page": page}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        items = data.get("items") or []
        out.extend(items)
        if not items or len(out) >= (data.get("total") or 0):
            break
        page += 1
    return out[:max_items]


def products(ids: list[str]) -> list[dict]:
    """Full db-search items (same shape as /query results), in the order of `ids`."""
    if not ids:
        return []
    r = requests.post(f"{DB_SEARCH_URL}/products-from-ids", json={"product_ids": [int(i) for i in ids]}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def specs(product_id: str) -> dict | None:
    """The shop's spec rows and the numbers read from them (GET /products/{id}/specs, Vietnamese rows)."""
    try:
        r = requests.get(f"{DB_SEARCH_URL}/products/{product_id}/specs", timeout=TIMEOUT)
    except requests.RequestException:
        return None
    return r.json() if r.status_code == 200 else None


def specs_many(ids: list[str], workers: int = 8) -> dict[str, dict]:
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return {pid: s for pid, s in zip(ids, pool.map(specs, ids)) if s}
