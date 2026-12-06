"""Average rating and rating count from product pages (located 06/12/2026, docs/research/t5-crawler.md).

Each shop rebuilt its product pages (Next.js), so the old CSS selectors returned nothing:

  CellphoneS, TGDD, DMX  JSON-LD Product / ProductGroup -> aggregateRating
  FPT Shop               the `comment` object in the Next.js flight data (self.__next_f). FPT's JSON-LD
                         aggregateRating is hard-coded in its own JavaScript (always 4.9, and 89 reviews
                         when a product has none) -- never read it.
  Phong Vu               __NEXT_DATA__ props.pageProps.serverProduct.rating (reviews by the shop's own
                         staff accounts are excluded, see phongvu_rating)

A product with no rating returns rating None (stored NULL, "Chưa có số" -- rule 1), never 0 or 5 stars.
The rating is on the shop's 0-5 scale; the item loader divides by 5.
"""
from __future__ import annotations

import json
import re

STAFF_EMAIL_DOMAINS = ("@phongvu-office.vn",)


def jsonld_objects(html: str) -> list[dict]:
    """Every JSON-LD object of the page (lists and @graph flattened)."""
    out: list[dict] = []
    for raw in re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', html or "", re.S | re.I):
        try:
            data = json.loads(raw.strip())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            obj = stack.pop(0)
            if isinstance(obj, dict):
                out.append(obj)
                stack.extend(obj.get("@graph") or [])
            elif isinstance(obj, list):
                stack.extend(obj)
    return out


def _number(value):
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def jsonld_rating(html: str, count_key: str = "reviewCount") -> dict:
    """{rating, count} from the JSON-LD Product/ProductGroup aggregateRating.
    count_key: which count goes with the rating (TGDD/DMX: "ratingCount", the number of star ratings
    the average is computed on; CellphoneS: "reviewCount"). No aggregateRating -> no rating, count 0."""
    for obj in jsonld_objects(html):
        types = obj.get("@type")
        types = types if isinstance(types, list) else [types]
        if not {"Product", "ProductGroup"} & set(types):
            continue
        agg = obj.get("aggregateRating")
        if not isinstance(agg, dict):
            continue
        rating = _number(agg.get("ratingValue"))
        count = _number(agg.get(count_key) if agg.get(count_key) is not None else agg.get("reviewCount"))
        if rating is None or not count:
            return {"rating": None, "count": 0}
        return {"rating": rating, "count": int(count)}
    return {"rating": None, "count": 0}


_FPT_COMMENT = re.compile(
    r'"comment":\{"score":([\d.]+),"rating":(\d+),"comment":(\d+),"ratingItems":(\[[^\]]*\])')


def fpt_rating(html: str) -> dict | None:
    """{rating, count, distribution} from FPT's flight data; None when the block is not on the page.
    rating is the exact mean of the star distribution (the page rounds it); None with 0 ratings."""
    m = _FPT_COMMENT.search((html or "").replace('\\"', '"'))
    if not m:
        return None
    count = int(m.group(2))
    try:
        items = json.loads(m.group(4))
    except ValueError:
        items = []
    dist = {int(i.get("score")): int(i.get("totalRating") or 0) for i in items if i.get("score") is not None}
    if count <= 0:
        return {"rating": None, "count": 0, "distribution": dist}
    total = sum(dist.values())
    mean = sum(s * n for s, n in dist.items()) / total if total else float(m.group(1))
    return {"rating": round(mean, 2), "count": count, "distribution": dist}


def phongvu_rating(next_data: dict | None) -> dict | None:
    """{rating, count} from Phong Vu's serverProduct.rating, without reviews written from the shop's
    own staff accounts (06/12/2026 every review seen came from intern.seo@phongvu-office.vn).
    Only the first page of reviews is embedded: when the total is larger than that page the staff
    reviews cannot all be removed, so the shop's aggregate is kept as is. None when absent."""
    try:
        rating = next_data["props"]["pageProps"]["serverProduct"]["rating"]
    except (KeyError, TypeError):
        return None
    if not isinstance(rating, dict):
        return None
    total = int(rating.get("totalReviews") or 0)
    reviews = rating.get("reviews") or []
    if total <= 0:
        return {"rating": None, "count": 0}

    def is_staff(r):
        contact = str(r.get("userContact") or "").lower()
        return any(contact.endswith(d) for d in STAFF_EMAIL_DOMAINS)

    if total <= len(reviews):
        kept = [_number((r.get("review") or {}).get("rating")) for r in reviews if not is_staff(r)]
        kept = [x for x in kept if x is not None]
        if not kept:
            return {"rating": None, "count": 0}
        return {"rating": round(sum(kept) / len(kept), 2), "count": len(kept)}
    avg = _number(rating.get("averageRating"))
    return {"rating": avg if avg else None, "count": total if avg else 0}


def jsonld_description(html: str) -> str | None:
    """One-line description of the JSON-LD Product/ProductGroup (CellphoneS, TGDD, DMX), or None."""
    for obj in jsonld_objects(html):
        types = obj.get("@type")
        types = types if isinstance(types, list) else [types]
        if {"Product", "ProductGroup"} & set(types) and str(obj.get("description") or "").strip():
            return " ".join(str(obj["description"]).split())
    return None


# Product article on TGDD / DMX ("Thông tin sản phẩm" tab). The same id is reused 3-5 times per page
# (warranty, box contents), so it is anchored on the tab heading. DMX pages may have no such tab.
MWG_DESCRIPTION_XPATH = ('//h2[normalize-space()="Thông tin sản phẩm"]/ancestor::section[1]'
                         '//div[@id="description-text-detail"]//text()')
# CellphoneS article: "Đặc điểm nổi bật" list + body (#cpsContentSEO) inside #content-editor, without the
# heading. The .cps-content-introduction div in the same section is empty on the pages checked 06/12/2026.
CELLPHONES_DESCRIPTION_CSS = "#content-editor > :not(h2) ::text"
