"""What the shopper said about price, read deterministically from the words (Vietnamese and English).

    parse_price("ta muốn mua laptop tầm 50 triệu")  -> kind="around", target=50_000_000, band ±20 %
    parse_price("tai nghe dưới 2 triệu")            -> kind="max",    max=2_000_000
    parse_price("máy tính bảng trên 20 triệu")      -> kind="min",    min=20_000_000
    parse_price("màn hình từ 5 đến 8 triệu")        -> kind="range",  min=5_000_000, max=8_000_000
    parse_price("điện thoại 15-20 triệu")           -> kind="range"
    parse_price("laptop cao cấp nhất")              -> order="price_desc" (no bound)
    parse_price("tai nghe rẻ nhất")                 -> order="price_asc"

Rules (documented in docs/PROJECT_NOTES.md, "Giá trong câu hỏi"):
* "tầm / khoảng / cỡ / chừng / xấp xỉ / quanh / around / about / approximately / roughly / ~ X", and a bare
  amount ("laptop 50 triệu") name a price point X: the search band is X ± 20 %, widened to ± 35 % and then
  ± 50 % only when the narrower band holds no matching product (AROUND_STEPS); the page says which band
  was used and how many products it holds. With nothing within ± 50 % the closest prices are shown and
  the page says so.
* "dưới / tối đa / không quá / không vượt quá / under / below / less than / at most / up to / max X",
  "X trở xuống / X đổ lại / X or less", "ngân sách / budget X" -> maximum X.
* "trên / từ / ít nhất / tối thiểu / hơn / over / above / more than / at least / from / min X",
  "X trở lên / X or more / X+" -> minimum X.
* "từ X đến Y", "X - Y", "X–Y triệu", "between X and Y", "from X to Y" -> range [X, Y].
* "rẻ nhất / giá thấp nhất / cheapest / lowest price" -> price ascending;
  "đắt nhất / cao cấp nhất / cao cấp / xịn nhất / most expensive / priciest / high-end / premium /
  flagship" -> price descending (combined with any bound above).
Units: triệu / tr / củ / million / mil / m (x 1 000 000), k / nghìn / ngàn (x 1 000), or a full VND amount
("50.000.000đ", "50000000 VND"). A number without a money unit (16GB, 27 inch) is never a price.
When a follow-up is joined to its parent ("parent — follow-up"), the last part that names a price wins.
Pure Python: tests/test_price_intent.py.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

AROUND_STEPS = (0.20, 0.35, 0.50)   # band half-widths tried in order for "around X"
CLOSENESS_STEP = 0.05               # ranking bucket: |price - X| in steps of 5 % of X (then CO2, see pages.retrieve)


@dataclass
class PriceIntent:
    kind: str | None = None          # around | max | min | range | None
    min_vnd: float | None = None
    max_vnd: float | None = None
    target_vnd: float | None = None
    order: str | None = None         # price_asc | price_desc | None
    phrase: str = ""                 # the words that were read

    def found(self) -> bool:
        return bool(self.kind or self.order)

    def band(self, step: float) -> tuple[float, float]:
        assert self.target_vnd
        return self.target_vnd * (1 - step), self.target_vnd * (1 + step)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "min_vnd": self.min_vnd, "max_vnd": self.max_vnd, "target_vnd": self.target_vnd,
                "order": self.order}


def _fold(text: str) -> str:
    t = (text or "").lower().replace("cỡ", " khoang ")      # "cỡ" (about) folds to "co", like "có" (have)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("đ", "d")
    t = t.replace("–", "-").replace("—", " — ")
    return f" {re.sub(r'[ \t]+', ' ', t)} "


_UNIT_WORDS = r"trieu|tr|cu|millions?|mil|m|k|nghin|ngan"
_NUM = r"(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)"
# an amount: a number with a money unit, or a full VND figure (>= 100000, optional dong / vnd / d)
_AMOUNT = rf"{_NUM}\s*({_UNIT_WORDS}|vnd|dong|d)?(?![a-z0-9])"


def _money(number: str, unit: str | None) -> float | None:
    unit = (unit or "").strip()
    grouped = re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", number)
    if unit in ("", "vnd", "dong", "d"):
        value = float(re.sub(r"[.,]", "", number)) if grouped else float(number.replace(",", "."))
        return value if value >= 100_000 else None          # "16", "27": not a price
    value = float(number.replace(",", "."))
    if unit in ("k", "nghin", "ngan"):
        return value * 1_000 if value >= 10 else None       # "4K", "2K" monitors: a resolution, not a price
    return value * 1_000_000


_MAX_WORDS = (r"duoi|toi da|khong qua|khong vuot qua|khong hon|nho hon|it hon|thap hon|re hon|under|below|less than|"
              r"at most|up to|no more than|not more than|max(?:imum)?|within|ngan sach|budget(?: of)?|<=?")
_MIN_WORDS = r"tren|tu|it nhat|toi thieu|hon|cao hon|over|above|more than|at least|from|min(?:imum)?|>=?"
_AROUND_WORDS = (r"tam|khoang|chung|xap xi|quanh|gan|loanh quanh|around|about|approximately|approx\.?|roughly|"
                 r"near|close to|~")
_PRICE_WORD = r"(?:gia\s+|price\s+|tien\s+)?"
_RANGE = re.compile(rf"(?:\b(?:tu|from|between|trong khoang|khoang|tam)\s+)?(?<![a-z0-9.,]){_NUM}\s*({_UNIT_WORDS})?\s*"
                    rf"(?:-|den|toi|to|and|va)\s*{_AMOUNT}")
_MAX_SUFFIX = re.compile(rf"{_AMOUNT}\s*(?:tro xuong|do lai|or less|or below|max\b|toi da)")
_MIN_SUFFIX = re.compile(rf"{_AMOUNT}\s*(?:tro len|or more|or above|\+|plus\b)")
_CHEAPEST = re.compile(r"\b(re nhat|gia re nhat|gia thap nhat|cheapest|lowest price|least expensive)\b")
_PRICIEST = re.compile(r"\b(dat nhat|dat tien nhat|cao cap nhat|xin nhat|dinh nhat|tot nhat bat ke gia|most expensive|"
                       r"priciest|highest price|high[- ]end|top[- ]end|premium|flagship|cao cap|sang trong|luxury)\b")


def _parse_part(text: str) -> PriceIntent:
    out = PriceIntent()
    if _CHEAPEST.search(text):
        out.order = "price_asc"
    elif _PRICIEST.search(text):
        out.order = "price_desc"

    m = _RANGE.search(text)
    if m and (m.group(2) or m.group(4)):
        unit = m.group(4) or m.group(2)
        lo, hi = _money(m.group(1), m.group(2) or unit), _money(m.group(3), unit)
        if lo and hi and lo < hi:
            out.kind, out.min_vnd, out.max_vnd, out.phrase = "range", lo, hi, m.group(0).strip()
            return out

    for pattern, kind in ((_MAX_SUFFIX, "max"), (_MIN_SUFFIX, "min")):
        m = pattern.search(text)
        if m and (value := _money(m.group(1), m.group(2))):
            out.kind, out.phrase = kind, m.group(0).strip()
            out.max_vnd, out.min_vnd = (value, None) if kind == "max" else (None, value)
            return out

    for words, kind in ((_AROUND_WORDS, "around"), (_MAX_WORDS, "max"), (_MIN_WORDS, "min")):
        m = re.search(rf"(?<![a-z0-9])(?:{words})\s*{_PRICE_WORD}{_AMOUNT}", text)
        if m and (value := _money(m.group(1), m.group(2))):
            out.kind, out.phrase = kind, m.group(0).strip()
            if kind == "around":
                out.target_vnd = value
            elif kind == "max":
                out.max_vnd = value
            else:
                out.min_vnd = value
            return out

    # a bare amount with a money unit ("laptop 50 triệu", "điện thoại 7tr") names a price point
    for m in re.finditer(rf"(?<![a-z0-9.,]){_AMOUNT}", text):
        if value := _money(m.group(1), m.group(2)):
            out.kind, out.target_vnd, out.phrase = "around", value, m.group(0).strip()
            break
    return out


def parse_price(message: str | None) -> PriceIntent:
    """The price intent of a question; for "parent — follow-up" the last part that names a price wins."""
    parts = [p for p in _fold(message or "").split(" — ") if p.strip()]
    best = PriceIntent()
    for part in parts:
        found = _parse_part(f" {part} ")
        if found.kind:
            order = found.order or best.order
            best = found
            best.order = order
        elif found.order:
            best.order = found.order
    return best


def closeness(price: float, target: float) -> int:
    """Ranking bucket for "around X": 0 within ±5 % of X, 1 within ±10 %, ..."""
    return int(abs(price - target) / (CLOSENESS_STEP * target))
