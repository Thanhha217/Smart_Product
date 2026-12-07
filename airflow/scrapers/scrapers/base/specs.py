"""Technical specifications from a product page (T7), as a list of {"group", "key", "value"}.

Every value is read from structured data the shop puts in the page; nothing is typed in or guessed.
Sources (checked on GPU staging samples, 07/12/2026: one page per shop and category):

  TGDĐ / ĐMX   Next.js data "specificationTemplate": groups ("Bộ xử lý", "Kích thước - Khối lượng - Pin")
               with label + valueList; fallback JSON-LD Product.additionalProperty (same labels, no group)
  CellphoneS   Next.js data "specification.full_by_group" (group label + key/label/value); fallback
               "specification.basic", then JSON-LD
  Phong Vũ     JSON-LD Product.additionalProperty (CPU, RAM, Khối lượng, ...; no group)
  FPT Shop     JSON-LD Product.additionalProperty + "productAttributeHighlight" (selected values). The full
               FPT table is loaded later by the browser from an API that is not in the page: FPT products
               only get these headline specs (gap recorded in docs/research/t7-specs.md).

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
