from datetime import datetime, timezone

from data.schemes.product import Product
from data.schemes.platform import Platform
from data.schemes.seller import Seller
from data.schemes.return_policy import ReturnPolicy
from data.schemes.category import Category
from data.schemes.image import Image
from data.schemes.product_spec import ProductSpec
from taxonomy.matcher import match_category
from data.process.display_name import display_name

def rating_or_none(value):
    """0-1 rating from the crawler; missing or the old -1 / -2 "unknown" markers -> None (NULL)."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if 0 <= value <= 1 else None


def count_or_none(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def price_or_none(value):
    """VND price from the crawler. The spiders send strings ("1690000", "0"); 0, negative, empty or
    unreadable means the shop shows no price -> None. Before, the string "0" was compared with 0.0,
    never matched, and the product was stored with price 0 (staging run 07/12/2026)."""
    try:
        value = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def parse_specs(data: dict) -> list[ProductSpec]:
    """Spec rows sent by the crawler ([{group, key, value}]); product_id is set by the loader."""
    scraped = data.get("scraped_at")
    try:
        when = datetime.fromtimestamp(float(scraped), tz=timezone.utc) if scraped else datetime.now(timezone.utc)
    except (TypeError, ValueError, OSError):
        when = datetime.now(timezone.utc)
    rows = []
    for spec in data.get("specs") or []:
        if not isinstance(spec, dict):
            continue
        key, value = str(spec.get("key") or "").strip(), str(spec.get("value") or "").strip()
        if key and value:
            group = str(spec.get("group") or "").strip() or None
            rows.append(ProductSpec(group_name=group, spec_key=key[:200], spec_value=value[:500],
                                    source_url=data.get("url", ""), scraped_at=when))
    return rows


def parse_product_data(data: dict):
    """Rows for one crawled product, or None when the shop shows no price at all (not stored)."""
    original_price = price_or_none(data.get("original_price"))
    final_price = price_or_none(data.get("final_price"))

    if original_price is None and final_price is None:
        print(f"Skipped (no price on the shop page): {data.get('url', '')}", flush=True)
        return None

    # one of the two missing: the shop shows a single price
    original_price = original_price or final_price
    final_price = final_price or original_price

    platform = Platform(name=data.get("platform", ""))
    
    seller = Seller(
        name=data.get("seller", ""),
        seller_rating=data.get("seller_rating", -1.0)
    )

    return_policy = ReturnPolicy( 
        days_for_return=data.get("days_for_return", -1),
        free_delivery=data.get("free_delivery", False),
        warranty_duration=data.get("warranty_duration", -1)
    )

    # Sources label categories however they like ("Điện thoại", "smartphone",
    # "dien-thoai"); resolve them onto the one standard taxonomy so the same
    # product type from different sites shares a category row.
    raw_category = data.get("category", "") or ""
    match = match_category(raw_category)

    category = Category(
        slug=match.slug,
        name=match.name_en,
        name_vi=match.name_vi,
        department=match.department,
    )

    product = Product(
        name=data.get("name", ""),
        display_name=display_name(data.get("name", "")),
        product_url=data.get("url", ""),
        original_price=original_price,
        final_price=final_price,
        description=data.get("short_description", ""),
        product_rating=rating_or_none(data.get("product_rating")),
        review_count=count_or_none(data.get("review_count")),
        scraped_at=data.get("scraped_at", 0.0),
        raw_category=raw_category,
    )

    images = []
    for image_url in data.get("file_urls", []):
        if not image_url:
            continue
        cleaned_url = str(image_url).strip()
        if not cleaned_url:
            continue
        image = Image(image_url=cleaned_url)
        images.append(image)

    return {
        "specs": parse_specs(data),
        "platform": platform,
        "seller": seller,
        "return_policy": return_policy,
        "category": category,
        "product": product,
        "images": images
    }


