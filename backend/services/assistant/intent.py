"""What the shopper asked for, beyond category / brand / budget, and how to rank the candidates by it.

db-search already reads category, brand, budget and the low-CO2 intent from a sentence
(search_query.parse_query, returned as `understood` by GET /search). This module adds what that
parser leaves out and what the assistant needs to pick products, all from explicit words only:

* the language the question is written in (the page answers in it),
* needs that the shop's spec table (product_spec, T7) or the product name can check:
  gaming, long battery, water resistance (running / swimming), colour-accurate screen (design),
  minimum RAM / storage, screen size, "cheaper" / "cheapest",
* the two or more product names of a comparison question.

`rank` filters and orders search cards with those needs. A hard need (gaming, RAM, storage,
screen size) drops every product that does not show it, including products whose spec is
unknown: the page only claims what the data shows. A soft need (battery, water resistance,
design) only moves matching products up. Nothing here invents a value: every number compared
comes from the spec rows or the name.
Pure Python: tests/test_intent.py.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# db-search taxonomy slug -> product.co2e_category (the six crawled categories, 07/12/2026)
CATEGORY_TO_CO2 = {"laptops": "laptop", "monitors": "computer_monitor", "smartphones": "smartphone",
                   "tablets": "tablet", "smartwatches": "smartwatch", "headphones": "headphone"}
CATEGORY_LABEL = {
    "laptops": ("laptop", "laptops"), "monitors": ("màn hình", "monitors"), "smartphones": ("điện thoại", "phones"),
    "tablets": ("máy tính bảng", "tablets"), "smartwatches": ("đồng hồ thông minh", "smartwatches"),
    "headphones": ("tai nghe", "headphones"),
}
UNSUPPORTED_LABEL = {
    "air_conditioners": ("máy lạnh / điều hòa", "air conditioners"), "refrigerators": ("tủ lạnh", "refrigerators"),
    "washing_machines": ("máy giặt", "washing machines"), "televisions": ("tivi", "televisions"),
    "rice_cookers": ("nồi cơm điện", "rice cookers"), "fans": ("quạt", "fans"),
}

# names that mean "built for games" (same list as db-search fitness.py, plus Lenovo LOQ)
GAMING_RE = re.compile(
    r"\b(gaming|game|rtx\s*\d{3,4}|gtx\s*\d{3,4}|rog\b|tuf\b|nitro\b|predator\b|legion\b|loq\b|"
    r"katana\b|cyborg\b|victus\b|omen\b|alienware\b|raider\b|strix\b|helios\b|scar\b|odyssey\b|ultragear\b)", re.I)
_VI_CHARS = re.compile(r"[ăâđêôơưàáạảãầấậẩẫằắặẳẵèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.I)
# common Vietnamese words typed without accents
_VI_WORDS = re.compile(r"\b(dien thoai|may tinh|man hinh|tai nghe|dong ho|duoi|trieu|nao|nhat|cho toi|giup|so sanh|"
                       r"re hon|pin trau|it co2|xanh|hoc sinh|van phong|choi game)\b")
_EN_WORDS = re.compile(r"\b(the|for|under|which|what|with|best|find|compare|and|is|how|why|cheap|cheaper|cheapest|"
                       r"lowest|good|long|battery|running|swimming|students?|office|editing|design)\b")


def fold(text: str | None) -> str:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("đ", "d")
    return re.sub(r"\s+", " ", t).strip()


def detect_lang(message: str, requested: str = "en") -> str:
    """The language of the question when it is clear (vi: accented letters or common unaccented
    Vietnamese words; en: English words and no Vietnamese), else the requested one."""
    if _VI_CHARS.search(message or ""):
        return "vi"
    low = fold(message)
    vi, en = len(_VI_WORDS.findall(low)), len(_EN_WORDS.findall(low))
    if vi > en:
        return "vi"
    if en and not vi:
        return "en"
    return requested if requested in ("en", "vi") else "en"


@dataclass
class Needs:
    gaming: bool = False
    battery: bool = False
    water: bool = False
    design: bool = False
    cheaper: bool = False      # "rẻ hơn" / "cheaper": below the previous page's choice
    cheapest: bool = False     # "rẻ nhất" / "cheapest": order by price
    ram_gb: float | None = None
    storage_gb: float | None = None
    screen_inch: float | None = None
    compare: list[str] = field(default_factory=list)

    def hard(self) -> bool:
        return bool(self.gaming or self.ram_gb or self.storage_gb or self.screen_inch)

    def labels(self) -> list[str]:
        out = [k for k in ("gaming", "battery", "water", "design", "cheaper", "cheapest") if getattr(self, k)]
        out += [f"{k}={getattr(self, k):g}" for k in ("ram_gb", "storage_gb", "screen_inch") if getattr(self, k)]
        return out


_GB = r"(\d{1,4})\s*(gb|tb)"


def parse_needs(message: str) -> Needs:
    low = fold(message)
    n = Needs()
    n.gaming = bool(re.search(r"\b(gaming|choi game|game thu|gamer|game)\b", low))
    n.battery = bool(re.search(r"\b(pin (trau|lau|khoe|tot|ben|cao)|battery|long battery|battery life)\b", low))
    n.water = bool(re.search(r"\b(chong nuoc|khang nuoc|chay bo|boi|di boi|the thao|waterproof|water resistant|"
                             r"running|run|swimming|swim|sport|sports|gym|workout)\b", low))
    n.design = bool(re.search(r"\b(do hoa|thiet ke|design|designer|photo editing|chinh anh|edit anh|"
                              r"color accurate|mau chuan)\b", low))
    n.cheapest = bool(re.search(r"\b(re nhat|gia thap nhat|cheapest|lowest price)\b", low))
    n.cheaper = not n.cheapest and bool(re.search(r"\b(re hon|cheaper|less expensive|gia thap hon)\b", low))
    m = re.search(rf"(?:ram\s*{_GB}|{_GB}\s*ram)", low)
    if m:
        value, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        n.ram_gb = float(value) * (1024 if unit == "tb" else 1)
    for m in re.finditer(_GB, low):
        value = float(m.group(1)) * (1024 if m.group(2) == "tb" else 1)
        if value != n.ram_gb and (m.group(2) == "tb" or value >= 64):
            n.storage_gb = value
            break
    m = re.search(r"\b(\d{1,2}(?:[.,]\d)?)\s*(?:inch|in\b|\"|”|'')", low)
    if m:
        n.screen_inch = float(m.group(1).replace(",", "."))
    n.compare = compare_names(message)
    return n


_COMPARE_HEAD = re.compile(r"^\s*(so sanh|compare|comparison of|đối chiếu)\s+", re.I)
_COMPARE_TAIL = re.compile(r"\s+(ve|about|in|by|on)\s+(co2|co₂|phat thai|emissions?|carbon).*$|\s*\?+\s*$", re.I)
_COMPARE_SPLIT = re.compile(r"\s+(?:va|and|vs\.?|versus|voi|hay|or)\s+|\s*,\s*", re.I)


def compare_names(message: str) -> list[str]:
    """['iphone 16', 'samsung galaxy s25'] for "so sánh iPhone 16 và Samsung Galaxy S25 về CO2"; [] otherwise."""
    low = fold(message)
    if not (_COMPARE_HEAD.search(low) or re.search(r"\s(vs\.?|versus)\s", low)):
        return []
    body = _COMPARE_TAIL.sub("", _COMPARE_HEAD.sub("", low))
    body = re.sub(r"^(the\s+)?(co2|co₂|carbon|emissions?)\s+(of|cua)\s+", "", body)
    parts = [p.strip(" .") for p in _COMPARE_SPLIT.split(body) if p and p.strip(" .")]
    return parts if len(parts) >= 2 else []


# ------------------------------------------------------------------ checks on one product

_NAME_INCH = re.compile(r"\b(\d{2}(?:[.,]\d)?)\s*(?:inch|\"|”|'')", re.I)
_WATER_KEY = re.compile(r"nuoc|water|chong bui|ip\b|khang|bơi|boi")
_WATER_VALUE = re.compile(r"\bipx?\s?[4-8]|\b\d{1,2}\s?atm\b|chong nuoc|khang nuoc|water ?resist|waterproof|"
                          r"chong mo hoi|sweat|boi|swim")
_NO = re.compile(r"^(khong|no|none|khong co)\b")
_DESIGN_RE = re.compile(r"srgb|dci-?p3|adobe ?rgb|delta ?e|δe|proart|do hoa|designer|calman|pantone")


def spec_value(specs: dict | None, key: str) -> float | None:
    item = ((specs or {}).get("normalized") or {}).get(key)
    value = item.get("value") if isinstance(item, dict) else None
    return float(value) if isinstance(value, (int, float)) else None


def _rows_text(specs: dict | None) -> list[tuple[str, str]]:
    return [(fold(r.get("key")), fold(r.get("value"))) for r in (specs or {}).get("specs") or []]


def water_resistant(name: str | None, specs: dict | None) -> bool:
    if _WATER_VALUE.search(fold(name)):
        return True
    for key, value in _rows_text(specs):
        if _NO.match(value):
            continue
        if _WATER_VALUE.search(value) or (_WATER_KEY.search(key) and value.startswith(("co", "yes"))):
            return True
    return False


def colour_accurate(name: str | None, specs: dict | None) -> bool:
    return bool(_DESIGN_RE.search(fold(name)) or any(_DESIGN_RE.search(v) for _, v in _rows_text(specs)))


def screen_of(name: str | None, specs: dict | None) -> float | None:
    value = spec_value(specs, "screen_inch")
    if value is not None:
        return value
    m = _NAME_INCH.search(name or "")
    return float(m.group(1).replace(",", ".")) if m else None


def battery_of(category: str | None, specs: dict | None) -> float | None:
    """mAh for phones / tablets / watches / headphones, Wh for laptops; None when the shop gives neither."""
    return spec_value(specs, "battery_wh" if category == "laptops" else "battery_mah")


def spec_needed(needs: Needs) -> bool:
    return bool(needs.battery or needs.water or needs.design or needs.ram_gb or needs.storage_gb or needs.screen_inch)


# ------------------------------------------------------------------ ranking

SOFT_TOP = 12   # a soft need picks the best K by that need; CO2 then orders them when the shopper asked for it


_COLOURS = (r"(?:den|trang|xanh duong|xanh la|xanh navy|xanh|vang dong|vang nhat|vang|tim|bac|xam|hong|do|cam|be|nau|"
            r"kem|ghi|titan|navy|black|white|blue|green|gold|silver|gray|grey|pink|purple|red|midnight|starlight)")
_COLOUR_GROUP = re.compile(rf"\(\s*{_COLOURS}(?:\s+{_COLOURS})*\s*\)")
# a bracket without digits that names a colour, or Samsung's "(Awesome Lavender)" colour names
_COLOUR_WORDY = re.compile(rf"\((?=[^)0-9]*\b(?:{_COLOURS[3:-1]}|awesome|lavender|mint|olive|graphite|violet|yellow|"
                           rf"orange|coral|cream)\b)[^)0-9]*\)")
_COLOUR_TAIL = re.compile(rf"\s-\s*{_COLOURS}(?:\s+{_COLOURS})*\s*(?:\([^)]*\))?\s*$")
_SKU_GROUP = re.compile(r"\((?=[^)]*\d)[a-z0-9]+-[a-z0-9\-]{5,}\)")     # (SM-A176BZBJXXV)
# a shop part number after the model name: "Yoga Slim 7 14IPH11 - 83QM002FVN (Ultra 7...)", "ANV16-72-71T9 - NH.QUNSV.001 (...)"
_PART_NO = re.compile(r"\s-\s(?=[a-z0-9.\-]*\d)(?=[a-z0-9.\-]*[a-z])[a-z0-9.\-]{6,}(?=\s*\(|\s*$)")
_PREFIX = re.compile(r"^(dien thoai di dong|dien thoai|may tinh bang|laptop|man hinh|tai nghe|dong ho thong minh)\s+")


def same_model_key(name: str | None) -> str:
    """One key for the listings of one model: the same name sold by two shops, or colour variants
    ("Honor 600s 5G 128GB - Đen" / "- Tím", "(Xanh) (SM-A176BZBJXXV)", "- 83QM002FVN (...)" / "- 83QM002EVN (...)").
    Configurations (the bracket after the part number) stay apart."""
    key = _PREFIX.sub("", fold(name))
    key = _SKU_GROUP.sub(" ", _COLOUR_WORDY.sub(" ", _COLOUR_GROUP.sub(" ", key)))
    key = _COLOUR_TAIL.sub("", key)
    key = _PART_NO.sub(" ", key)        # the same configuration under two part numbers (colour / shop SKU)
    return re.sub(r"[^a-z0-9]+", " ", key).strip()


def _same_name(card: dict) -> str:
    return same_model_key(card.get("name"))


def rank(cards: list[dict], specs: dict[str, dict], needs: Needs, eco: bool,
         price_cap: float | None = None) -> tuple[list[dict], dict]:
    """Filter + order search cards (db-search /search items). Returns (cards, info).

    Base order: lowest CO2 first (missing CO2 last), then price. Products without a price are
    never recommended. Duplicate names (the same model sold by two shops) keep the first one.
    """
    info: dict = {"considered": len(cards), "unknown": {}, "no_spec_data": []}
    pool = [c for c in cards if c.get("price_vnd")]
    if price_cap is not None:
        pool = [c for c in pool if c["price_vnd"] < price_cap]

    def keep(c: dict) -> bool:
        s = specs.get(c["product_id"])
        if needs.gaming and not GAMING_RE.search(c.get("name") or ""):
            return False
        for need, value in (("ram_gb", needs.ram_gb), ("storage_gb", needs.storage_gb)):
            if value:
                got = spec_value(s, need)
                if got is None:
                    info["unknown"][need] = info["unknown"].get(need, 0) + 1
                    return False
                if got < value:
                    return False
        if needs.screen_inch:
            got = screen_of(c.get("name"), s)
            if got is None:
                info["unknown"]["screen_inch"] = info["unknown"].get("screen_inch", 0) + 1
                return False
            if abs(got - needs.screen_inch) > 0.6:
                return False
        return True

    pool = [c for c in pool if keep(c)]
    seen, unique = set(), []
    for c in sorted(pool, key=lambda c: (c.get("co2e_kg") is None, c.get("co2e_kg") or 0, c["price_vnd"])):
        key = _same_name(c)
        if key not in seen:
            seen.add(key)
            unique.append(c)
    pool = unique
    if needs.cheapest:
        pool.sort(key=lambda c: c["price_vnd"])
    soft: list[tuple[str, callable]] = []
    if needs.battery:
        values = {c["product_id"]: battery_of(c.get("category"), specs.get(c["product_id"])) for c in pool}
        if any(v is not None for v in values.values()):
            # longest battery first; products whose shop gives no capacity go after them
            pool.sort(key=lambda c: (values[c["product_id"]] is None, -(values[c["product_id"]] or 0)))
            soft.append(("battery", lambda c: values[c["product_id"]] is not None))
        else:
            info["no_spec_data"].append("battery")
    for name, test in (("water", lambda c: water_resistant(c.get("name"), specs.get(c["product_id"]))),
                       ("design", lambda c: colour_accurate(c.get("name"), specs.get(c["product_id"])))):
        if getattr(needs, name):
            hits = [c for c in pool if test(c)]
            if hits:
                pool = hits + [c for c in pool if c not in hits]
                soft.append((name, test))
            else:
                info["no_spec_data"].append(name)
    if soft:
        top = pool[:SOFT_TOP]
        matched = [c for c in top if all(t(c) for _, t in soft)] or top
        if eco:
            matched.sort(key=lambda c: (c.get("co2e_kg") is None, c.get("co2e_kg") or 0))
        pool = matched + [c for c in pool if c not in matched]
    info["matched"] = len(pool)
    return pool, info
