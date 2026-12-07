import re

from scrapers.base.accessory import is_accessory_name
from scrapers.base.loader import BaseProductLoader
from itemloaders.processors import MapCompose

_FPT_FILTERS = re.compile(r"/filters:[^/]*/")


def fpt_image_url(url: str) -> str:
    """Original image without the CDN's resize filter segment ("filters:format(webp):quality(75)/").
    The brackets in that segment cut the link when it is shown or shared; without it the CDN returns
    the original JPEG/PNG (checked 06/12/2026: 750x750 WebP vs ~100 KB JPEG, same picture)."""
    return _FPT_FILTERS.sub("/", url) if url else url


class FptShopLoader(BaseProductLoader):
    days_for_return_in = MapCompose(int)


def is_accessory(item: dict) -> bool:
    """The "smartwatch" listing also holds straps and chargers (productType "Phụ kiện ...")."""
    # also by name: "Dây đeo đo nhịp tim Garmin HRM-600" came through the smartwatch listing (07/12/2026)
    return ("phụ kiện" in str((item.get("productType") or {}).get("name", "")).lower()
            or is_accessory_name(item.get("displayName") or item.get("name")))


def fpt_api_fields(item: dict) -> dict:
    """Fields read from one item of the FPT category API (papi .../fulltext-search-service/category).

    final_price    currentPrice (price after the shop's discount), else price
    original_price originalPrice, else price
    product_rating averageScore on the API's own maxScore scale, as text for the loader (which divides
                   by 5); None when the API gives no score -- never a default value
    warranty_text  the "Bảo hành ..." key selling point, converted to months by the loader
    """
    def positive(value):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return None
        return int(value) if value > 0 else None

    price = positive(item.get("price"))
    score, max_score = item.get("averageScore"), item.get("maxScore") or 5
    rating = None
    try:
        if score is not None and float(score) > 0 and float(max_score) > 0:
            rating = round(float(score) / float(max_score) * 5.0, 3)
    except (TypeError, ValueError):
        rating = None

    warranty = next((p.get("title") for p in item.get("keySellingPoints") or []
                     if "bảo hành" in str(p.get("title", "")).lower()), None)
    image = (item.get("image") or {}).get("src")
    return {
        "name": item.get("displayName") or item.get("name"),
        "product_type": (item.get("productType") or {}).get("name"),
        "final_price": positive(item.get("currentPrice")) or price,
        "original_price": positive(item.get("originalPrice")) or price,
        "product_rating": rating,
        "warranty_text": warranty,
        "file_urls": [fpt_image_url(image)] if image else [],
    }
