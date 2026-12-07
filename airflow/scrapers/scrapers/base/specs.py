"""Technical specifications from a product page (T7), as a list of {"group", "key", "value"}.

Every value is read from structured data the shop puts in the page; nothing is typed in or guessed.
Sources (checked on GPU staging samples, 07/12/2026: one page per shop and category):

  TGDĐ / ĐMX   Next.js data "specificationTemplate": groups ("Bộ xử lý", "Kích thước - Khối lượng - Pin")
               with label + valueList; fallback JSON-LD Product.additionalProperty (same labels, no group)
  CellphoneS   Next.js data "specification.full_by_group" (group label + key/label/value); fallback
               "specification.basic", then JSON-LD
  Phong Vũ     JSON-LD Product.additionalProperty (CPU, RAM, Khối lượng, ...; no group)
  FPT Shop     the full table from FPT's public attribute API, the one the page calls for "Xem tất cả
               thông số" (fpt_attribute_specs; found on the GPU machine 08/12/2026), plus the page's
               JSON-LD and "productAttributeHighlight" headline rows the API does not have. When the API
               call fails the page rows alone are kept.

The source of every row is the product URL the item already carries (product_spec.source_url).
"""
from __future__ import annotations

import html as html_lib
import json
import re

from scrapers.base.ratings import jsonld_objects

MAX_VALUE = 500
_PUSH = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.S)
_BR = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"<[^>]+>")


def clean(value) -> str:
    """One line of plain text: <br> -> "; ", other tags dropped, entities decoded, spaces collapsed."""
    if isinstance(value, (list, tuple)):
        value = ", ".join(clean(v) for v in value if clean(v))
    text = html_lib.unescape(_TAG.sub(" ", _BR.sub("; ", str(value if value is not None else ""))))
    text = " ".join(text.split()).strip(" ;,")
    return text[:MAX_VALUE]


def _rows(rows) -> list[dict]:
    """Drop empty keys/values and repeats of the same (group, key)."""
    out, seen = [], set()
    for group, key, value in rows:
        group, key, value = clean(group) or None, clean(key), clean(value)
        if not key or not value or (group, key.lower()) in seen:
            continue
        seen.add((group, key.lower()))
        out.append({"group": group, "key": key, "value": value})
    return out


def _with_extras(primary: list[dict], extra: list[dict]) -> list[dict]:
    """Primary rows, plus rows of another source whose key they do not have (TGDĐ's grouped table
    folds the weight into "Kích thước", its JSON-LD has "Khối lượng máy" on its own)."""
    keys = {r["key"].lower() for r in primary}
    return primary + [r for r in extra if r["key"].lower() not in keys]


def next_flight(page: str) -> str:
    """The text of the Next.js App Router payload (self.__next_f.push([1, "..."]))."""
    parts = []
    for m in _PUSH.finditer(page or ""):
        try:
            parts.append(json.loads(m.group(1)))
        except ValueError:
            continue
    return "".join(parts)


def json_after(text: str, key: str):
    """The JSON value after the first "key": in text, or None."""
    i = (text or "").find(f'"{key}":')
    if i < 0:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text, i + len(key) + 3)
    except ValueError:
        return None
    return value


def jsonld_specs(page: str) -> list[dict]:
    rows = []
    for obj in jsonld_objects(page):
        if obj.get("@type") == "Product":
            for prop in obj.get("additionalProperty") or []:
                if isinstance(prop, dict):
                    rows.append((None, prop.get("name"), prop.get("value")))
    return _rows(rows)


def mwg_specs(page: str) -> list[dict]:
    template = json_after(next_flight(page), "specificationTemplate")
    rows = []
    for group in template if isinstance(template, list) else []:
        for prop in (group or {}).get("propertyList") or []:
            values = [v.get("name") for v in prop.get("valueList") or [] if isinstance(v, dict)]
            rows.append((group.get("groupName"), prop.get("label"), values))
    return _with_extras(_rows(rows), jsonld_specs(page))


def cellphones_specs(page: str) -> list[dict]:
    spec = json_after(next_flight(page), "specification")
    rows = []
    if isinstance(spec, dict):
        for group in spec.get("full_by_group") or []:
            for prop in (group or {}).get("value") or []:
                rows.append((group.get("label"), prop.get("label"), prop.get("value")))
        if not rows:
            rows = [(None, p.get("label"), p.get("value")) for p in spec.get("basic") or [] if isinstance(p, dict)]
    return _with_extras(_rows(rows), jsonld_specs(page))


def fpt_specs(page: str) -> list[dict]:
    rows = [(r["group"], r["key"], r["value"]) for r in jsonld_specs(page)]
    for attr in json_after(next_flight(page), "productAttributeHighlight") or []:
        if isinstance(attr, dict):
            chosen = [v.get("value") for v in attr.get("value") or [] if isinstance(v, dict) and v.get("isSelected")]
            rows.append((None, attr.get("displayName"), chosen))
    return _rows(rows)


def phongvu_specs(page: str) -> list[dict]:
    return jsonld_specs(page)


FPT_ATTRIBUTE_API = "https://papi.fptshop.com.vn/gw/v1/public/bff-before-order/product/attribute"


def _fpt_value(attr: dict):
    """One FPT attribute value as text. Seen 08/12/2026: a string, a list of strings, a list or a
    single object {displayValue, value}, or a number with a separate `unit` ("12" + "tháng")."""
    value = attr.get("value")
    if value is None or value == "" or value == []:
        return None

    def one(v):
        if isinstance(v, dict):
            v = v.get("displayValue") if v.get("displayValue") not in (None, "") else v.get("value")
        return None if v is None else str(v).strip()

    if isinstance(value, list):
        parts = [p for p in (one(v) for v in value) if p]
        return ", ".join(parts) or None
    text = one(value)
    unit = (attr.get("unit") or "").strip()
    if text and unit and isinstance(value, (int, float)):
        text = f"{text} {unit}"
    return text or None


def fpt_attribute_specs(data) -> list[dict]:
    """Rows of the FPT attribute API answer: data.attributeItem[] = {groupName, attributes[]};
    an attribute without a value (the shop left it empty) gives no row."""
    groups = ((data or {}).get("data") or {}).get("attributeItem") or []
    rows = []
    for group in groups if isinstance(groups, list) else []:
        for attr in (group or {}).get("attributes") or []:
            if isinstance(attr, dict):
                rows.append((group.get("groupName"), attr.get("displayName"), _fpt_value(attr)))
    return _rows(rows)


def fpt_with_page(api_rows: list[dict], page: str) -> list[dict]:
    """The API's table, plus the page's headline rows whose key it does not have."""
    return _with_extras(api_rows, fpt_specs(page))


def fpt_sku(page: str) -> str | None:
    """The product's sku from the page's JSON-LD Product ("sku": "00911654"), or None."""
    for obj in jsonld_objects(page):
        if obj.get("@type") == "Product" and obj.get("sku"):
            return str(obj["sku"]).strip() or None
    return None


def fpt_attribute_url(product_url: str, sku: str | None) -> str:
    """The attribute API address for a product page: slug = the page path, plus "?sku=" when the page
    names one (without it the API answers for the default variant)."""
    from urllib.parse import quote, urlparse
    slug = urlparse(product_url).path.strip("/")
    if sku:
        slug = f"{slug}?sku={sku}"
    return f"{FPT_ATTRIBUTE_API}?slug={quote(slug, safe='')}"
