"""Dienmayxanh listing via the hidden FilterProductBox API (no browser)."""
from scrapers.base.mwg_listing import get_listing_items as _get_listing_items

BASE_URL = "https://www.dienmayxanh.com"

# MWG category id -> default category name (fallback when a card lacks data-cate).
# Dienmayxanh shares the same FilterProductBox category ids as thegioididong.
CATEGORIES = {
    42: "Điện thoại",
    44: "Laptop",
    54: "Tai nghe",
    5697: "Màn hình máy tính",
    522: "Máy tính bảng",
    7077: "Đồng hồ thông minh",
}  # only the 6 in-scope categories; home appliances wait for T8 (docs/TASKS.md)


def get_listing_items() -> list[dict]:
    items: list[dict] = []
    for category_id, default_category in CATEGORIES.items():
        items.extend(_get_listing_items(BASE_URL, category_id, default_category))
    return items
