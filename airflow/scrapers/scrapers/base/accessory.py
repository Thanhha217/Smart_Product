"""Out-of-scope items that a device listing or keyword search also returns (staging crawl 07/12/2026):
accessories ("Dán màn hình laptop Kasr", "RAM Laptop Transcend", "Dây đeo đo nhịp tim Garmin") and
other product types ("Máy đọc sách" in the TGDĐ tablet listing). Name prefixes follow db-search's
ACCESSORY_RE, without accents.
"""
import re
import unicodedata

ACCESSORY_NAME = re.compile(
    r"^(dan man hinh|mieng dan|op lung|bao da|cap |sac |cu sac|adapter|hub |tui |balo|ba lo|phu kien|"
    r"day deo|day dong ho|but |ban phim|chuot|de tan nhiet|lot chuot|gia treo|gia do|chan de|kinh cuong luc|"
    r"bo chuyen|dock|bao ve|tham chuot|pin du phong|the nho|usb |ram |o cung|ssd |linh kien|quat tan nhiet|"
    r"gia de|webcam|tay cam|micro |nut tai nghe|hop sac|case )")

# shop category labels outside the 6 in-scope categories, seen inside in-scope listings
OUT_OF_SCOPE_CATEGORY = re.compile(r"^(may doc sach|phu kien)")


def fold(text) -> str:
    """Lower case, no accents, single spaces ("Dán  Màn hình" -> "dan man hinh")."""
    text = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def is_accessory_name(name) -> bool:
    return bool(ACCESSORY_NAME.match(fold(name) + " "))


def is_out_of_scope_category(label) -> bool:
    return bool(OUT_OF_SCOPE_CATEGORY.match(fold(label)))
