"""Numbers read from the shops' own spec rows (product_spec, T7), and the rows sorted into the parts
of the machine for the "Inside the machine" box.

Every number here is parsed from one row's text; the row it came from is returned with it
(`from_key`, `from_value`), so the UI can show the shop's words next to the number. Nothing is
guessed: a field with no matching row, or a row whose text has no number in the expected unit,
stays absent. Only two pieces of arithmetic are done, both on numbers written in the row:
"2 x 16 GB" -> 32 GB, and unit changes (g -> kg, MB/TB -> GB).

Key names were taken from the shop pages checked for T7 (docs/research/t7-specs.md): TGDĐ/ĐMX
("Khối lượng máy", "Kích thước, khối lượng", "Sản xuất tại", "Thời gian ra mắt"), CellphoneS
("Trọng lượng", "Dung lượng RAM", "Bộ nhớ trong"), Phong Vũ ("Ram", "Lưu trữ", "Khối lượng",
"Màn hình"), FPT ("Kích thước mặt đồng hồ").
Pure Python: tests/test_spec_normalize.py.
"""
from __future__ import annotations

import re
import unicodedata

_NUM = r"(\d+(?:[.,]\d+)?)"


def fold(text) -> str:
    """lower case, no accents, đ -> d, single spaces."""
    text = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return " ".join(text.split())


def key_of(key) -> str:
    """A folded spec key without the trailing colon TGDĐ phone pages put on it ("Màn hình rộng:")."""
    return fold(key).rstrip(" :")


def number(text: str) -> float:
    """'1,36' and '1.36' -> 1.36 (the shops write both)."""
    return float(text.replace(",", "."))


def _clean(x: float) -> float | int:
    x = round(x, 4)
    return int(x) if x == int(x) else x


# --------------------------------------------------------------------------- one field per parser
# Each parser takes the folded value and returns a number (or text) or None.

def _weight_kg(v: str, combined: bool) -> float | None:
    # in a combined cell only the figure after "nặng" or "khối lượng" is the weight:
    # "Dài 324 mm - ... - Nặng 1.36 kg" (TGDĐ laptop), "Khối lượng 200g - Dày 7.59 mm - ..." (TGDĐ/ĐMX
    # phones, staging crawl 07/12/2026)
    m = re.search(rf"(?:nang|khoi luong)\s*(?:khoang\s*)?{_NUM}\s*(kg|g)\b", v) if combined else \
        re.search(rf"{_NUM}\s*(kg|g|gram)\b", v)
    if not m:
        return None
    x = number(m.group(1))
    return x / 1000 if m.group(2) in ("g", "gram") else x


def _inch(v: str, combined: bool) -> float | None:
    # not a bare "in": "laptop 2 in 1" is not a 2-inch screen
    m = re.search(rf"{_NUM}\s*(?:-?\s*inch(?:es)?\b|\"|”|'')", v)
    return number(m.group(1)) if m else None


def _gb(v: str, combined: bool) -> float | None:
    m = re.search(rf"(\d+)\s*[x×]\s*{_NUM}\s*(tb|gb|mb)\b", v)     # "1 x 8GB", "2 × 16 GB"
    if m:
        count, size, unit = int(m.group(1)), number(m.group(2)), m.group(3)
    else:
        m = re.search(rf"{_NUM}\s*(tb|gb|mb)\b", v)
        if not m:
            return None
        count, size, unit = 1, number(m.group(1)), m.group(2)
    return count * size * {"tb": 1024, "gb": 1, "mb": 1 / 1024}[unit]


def _mah(v: str, combined: bool) -> float | None:
    # a capacity is a whole number: "5.000 mAh" is five thousand
    m = re.search(r"(\d{1,3}(?:[.,]\d{3})+|\d+)\s*mah\b", v)
    return float(re.sub(r"[.,]", "", m.group(1))) if m else None


def _wh(v: str, combined: bool) -> float | None:
    m = re.search(rf"{_NUM}\s*wh\b", v)
    return number(m.group(1)) if m else None


def _year(v: str, combined: bool) -> int | None:
    m = re.search(r"\b(20\d{2})\b", v)
    return int(m.group(1)) if m else None


def _origin(v: str, combined: bool) -> str | None:
    return None if v in ("", "khong", "dang cap nhat", "hang khong cong bo") else "text"


# field -> (parser, keys that hold it on their own, keys of combined cells that may also hold it)
# Keys are matched on the folded key, whole key (^...$). Several own-key patterns are tried in order.
FIELDS = {
    # ĐMX monitors give two weights; the product as sold has its stand, so that one is read first
    # (staging crawl 07/12/2026: "Khối lượng có chân đế", "Khối lượng (không chân đế)")
    "weight_kg": (_weight_kg, (r"khoi luong co chan de",
                               # "Trọng lượng sản phẩm": FPT's attribute API (08/12/2026)
                               r"khoi luong( may)?|trong luong( san pham)?|can nang|nang",
                               r"khoi luong \(?khong chan de\)?"),
                  r"kich thuoc,? khoi luong|kich thuoc( - khoi luong)?"),
    # "Màn hình rộng" is the TGDĐ phone row (staging crawl 07/12/2026)
    "screen_inch": (_inch, r"kich thuoc man hinh|man hinh|man hinh rong|kich thuoc mat dong ho", None),
    "ram_gb": (_gb, r"(dung luong )?ram", None),
    "storage_gb": (_gb, r"o cung|luu tru|bo nho trong|dung luong (luu tru|bo nho)|bo nho|dung luong \(rom\)", None),
    "battery_mah": (_mah, r"pin|dung luong pin|thong tin pin", None),
    "battery_wh": (_wh, r"pin|dung luong pin|thong tin pin", None),
    "release_year": (_year, r"thoi (diem|gian) ra mat|nam ra mat", None),
    # where it was MADE. "Hãng sản xuất" (CellphoneS) is the brand, not a place: not matched.
    "origin": (_origin, r"san xuat tai|xuat xu|noi san xuat", None),
}
_FIELD_RE = {f: ([re.compile(rf"^(?:{o})$") for o in (own if isinstance(own, tuple) else (own,))],
                 re.compile(rf"^(?:{comb})$") if comb else None)
             for f, (_, own, comb) in FIELDS.items()}


def normalize(rows: list[dict]) -> dict:
    """{field: {"value", "from_key", "from_value"}} for each field a row gives a value for.
    A row whose key names the field wins over a combined cell; the first such row wins."""
    out: dict = {}
    for field, (parse, _, _) in FIELDS.items():
        own_res, comb_re = _FIELD_RE[field]
        for combined, pattern in [(False, o) for o in own_res] + [(True, comb_re)]:
            if pattern is None or field in out:
                continue
            for row in rows:
                key, value = key_of(row.get("key")), str(row.get("value") or "")
                if not pattern.match(key):
                    continue
                folded = fold(value)
                # ĐMX writes the weight on its own row as "Nặng 50.3g": still a direct row
                got = parse(folded, combined)
                if got is None:
                    continue
                got = value.strip() if got == "text" else _clean(got)
                out[field] = {"value": got, "from_key": row.get("key"), "from_value": value}
                break
    return out


# --------------------------------------------------------------------------- parts of the machine
# Rows are sorted by their key (the shop's own label), first matching part wins. The shop's group
# name is used as a second hint when the key alone says nothing ("Công nghệ" under "Màn hình").
PARTS = [
    ("info", r"thuong hieu|ten|part-number|series model|model|ma san pham|bao hanh|thoi gian bao hanh.*|mau sac|nhu cau|hang san xuat"),
    ("memory", r"ram|loai ram|dung luong ram|toc do bus ram|ho tro ram toi da|o cung|luu tru|bo nho.*|khe .*the nho.*"
               # TGDĐ phones (staging crawl 07/12/2026)
               r"|dung luong luu tru|dung luong con lai.*|the nho"),
    # before "screen": "Card màn hình" is the graphics card
    ("chip", r".*cpu.*|chipset|chip.*|npu|hieu nang .*|so nhan.*|so luong|toc do cpu|gpu|card .*|.*do hoa.*"
             r"|thiet ke card"),
    ("screen", r".*man hinh.*|do phan giai|tam nen|tan so quet|do phu mau|do sang|kich thuoc mat.*|mat kinh.*"
               r"|cong nghe hien thi|ty le khung hinh|thoi gian phan hoi|goc nhin|hdr"),
    ("camera", r"camera.*|quay video.*|tinh nang camera|den flash|webcam"),
    ("sound", r"am thanh|cong nghe am thanh|loa(?!i\b).*|micro.*|chong on.*|driver|tan so dap ung|tro khang|do nhay"),
    ("connectivity", r"cong (?!nghe).*|ket noi.*|wi-?fi|bluetooth|gps|dinh vi|nfc|ho tro mang|the sim|sim|jack.*|usb.*|hdmi"
                     r"|tuong thich|ung dung.*|khoang cach ket noi"),
    ("battery_body", r".*pin.*|thoi gian (su dung|sac).*|cong nghe sac|sac.*|kich thuoc.*|khoi luong.*"
                     r"|trong luong|can nang|dai|rong|ngang|day|duong kinh|chat lieu.*|vo .*|thiet ke|do rong day"
                     r"|chu vi .*|kha nang thay day|tan nhiet|cong suat.*"),
    ("made", r"san xuat tai|xuat xu|noi san xuat|thoi (diem|gian) ra mat|nam ra mat"),
]
_PART_RE = [(part, re.compile(rf"^(?:{pattern})$")) for part, pattern in PARTS]
_GROUP_HINT = [("screen", "man hinh"), ("chip", "xu ly"), ("chip", "cau hinh"), ("memory", "bo nho"),
               ("camera", "camera"), ("sound", "am thanh"), ("connectivity", "ket noi"), ("battery_body", "pin"),
               ("battery_body", "thiet ke"), ("battery_body", "kich thuoc")]
PART_ORDER = ["screen", "chip", "memory", "camera", "sound", "connectivity", "battery_body", "made", "other", "info"]


def part_of(key, group=None) -> str:
    k = key_of(key)
    g = fold(group)
    # a row that names the camera is the camera's ("Độ phân giải camera sau")
    if "camera" in k:
        return "camera"
    # a camera-only group owns its rows: "Độ phân giải" under "Camera sau" is the camera's. TGDĐ phones
    # use one mixed group "Camera & Màn hình" (staging crawl 07/12/2026): there the key decides, so
    # "Màn hình rộng:" and "Độ phân giải màn hình" stay with the screen.
    if "camera" in g and "man hinh" not in g:
        return "camera"
    for part, pattern in _PART_RE:
        if pattern.match(k):
            return part
    for part, word in _GROUP_HINT:
        if word in g:
            return part
    return "other"


def _flat(value) -> str:
    return fold(str(value or "").replace("|", ", "))


def display_rows(rows: list[dict]) -> list[dict]:
    """The rows worth showing: a TGDĐ/ĐMX page lists the same facts twice (the grouped table and
    the JSON-LD extras, e.g. "Khối lượng = Nặng 50.3g" inside "Kích thước, khối lượng = ... - Nặng
    50.3g"). An ungrouped row whose text is already inside a grouped row is left out of the view;
    it stays in the raw list."""
    grouped = [_flat(r.get("value")) for r in rows if r.get("group")]
    if not grouped:
        return list(rows)
    out = []
    for r in rows:
        flat = _flat(r.get("value"))
        if not r.get("group") and flat and any(flat in g for g in grouped):
            continue
        out.append(r)
    return out


def parts(rows: list[dict]) -> list[dict]:
    """[{"part", "rows": [{group, key, value}]}] in PART_ORDER, empty parts left out."""
    buckets: dict[str, list] = {p: [] for p in PART_ORDER}
    for r in display_rows(rows):
        buckets[part_of(r.get("key"), r.get("group"))].append(
            {"group": r.get("group"), "key": r.get("key"), "value": r.get("value")})
    return [{"part": p, "rows": buckets[p]} for p in PART_ORDER if buckets[p]]
