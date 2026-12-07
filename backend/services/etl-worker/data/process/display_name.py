"""Short display name for a crawled product, computed when it is loaded.

The shops put the product type and its form factor in front of the brand and append the colour:
  "Tai nghe Gaming không dây choàng đầu Logitech ASTRO A20X 939-002248 (Đen)"
  -> "Logitech ASTRO A20X 939-002248"

Only words the shop added around the model are removed; nothing is invented. The full shop name
stays in product.name (search, CO2 reference matching and the category checks read that one).
"""
import re
import unicodedata

# Product-type words a name may start with (longest first so "màn hình máy tính" wins over "màn hình").
_HEADS = (
    "máy tính xách tay", "máy tính bảng", "màn hình máy tính", "màn hình", "điện thoại di động", "điện thoại",
    "đồng hồ thông minh", "đồng hồ", "tai nghe", "laptop", "smartwatch", "tablet", "monitor",
)
# Form-factor / connection words the shops put between the type and the brand.
_DESCRIPTORS = (
    "dẫn khí truyền âm", "truyền xương", "true wireless", "không dây", "có dây", "bluetooth", "chụp tai",
    "choàng đầu", "nhét tai", "kẹp tai", "open-ear", "open ear", "ows", "tws", "gaming", "thể thao",
    "type-c", "type c", "ep", "di động", "thông minh",
)
_COLOURS = {
    "đen", "trắng", "xám", "bạc", "vàng", "hồng", "xanh", "dương", "lá", "ngọc", "rêu", "navy", "đỏ", "tím",
    "cam", "nâu", "be", "kem", "đồng", "titan", "black", "white", "gray", "grey", "silver", "blue", "pink",
    "gold", "green", "red", "purple", "starlight", "midnight", "space", "rose",
}
_PAREN = re.compile(r"\s*\(([^()]*)\)")
_TRAILING_DASH = re.compile(r"\s+[-–]\s+([^-–]+)$")
_SHOP_NOTE = re.compile(r"\s*(\||-)?\s*chính hãng( vn/a| apple việt nam)?\s*$", re.IGNORECASE)


def _is_colour(text: str) -> bool:
    words = [w for w in re.split(r"[\s/,]+", text.lower()) if w]
    return bool(words) and all(w in _COLOURS for w in words)


def _strip_prefix(s: str, words) -> str | None:
    low = s.lower()
    for w in words:
        if low.startswith(w + " "):
            return s[len(w):].lstrip()
    return None


def display_name(name: str) -> str:
    full = re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(name or ""))).strip()
    s = full
    rest = _strip_prefix(s, _HEADS)
    if rest is not None:
        s = rest
        while (rest := _strip_prefix(s, _DESCRIPTORS)) is not None:
            s = rest
    # colour in brackets anywhere ("(Đen)", "(Space Gray)"), or after a final dash ("- Đen")
    s = _PAREN.sub(lambda m: "" if _is_colour(m.group(1)) else m.group(0), s)
    m = _TRAILING_DASH.search(s)
    if m and _is_colour(m.group(1)):
        s = s[:m.start()]
    s = _SHOP_NOTE.sub("", s).strip(" -–|,")
    # nothing but descriptors (or a one-word name): keep the shop's name
    return s if len(s) >= 2 and s.lower() not in _DESCRIPTORS else full
