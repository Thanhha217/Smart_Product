from itemloaders.processors import TakeFirst, MapCompose, Join, Identity, Compose
from scrapy.loader import ItemLoader
import re

from scrapers.items import Product


def keep_only_numbers(text):
    result = re.sub(r"\D", "", str(text))
    return int(result) if result else -2

def warranty_months(text):
    """'Bảo hành 2 năm' -> 24, 'Bảo hành 12 tháng' -> 12, '24' -> 24 (already months), else None.
    keep_only_numbers alone turned '2 năm' into 2 months."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(text) if text > 0 else None
    s = str(text).lower()
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(năm|nam|year|tháng|thang|month)?", s)
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    unit = m.group(2) or "tháng"
    months = value * 12 if unit in ("năm", "nam", "year") else value
    return int(round(months)) if months > 0 else None


def filter_empty_strings(values):
    """Filter out empty strings from a list"""
    return [v for v in values if v.strip()]

def normalize_rating(rating, max_value):
    value = float(rating)
    if value > max_value:
        raise ValueError("The rating provided is incorrect")
    if value < 0:
        return value
    return value/max_value

# The loaders handle the initial cleaning and formatting of the scrapped data, which is then saved to a
# Product item and then sent to the corresponding Kafka topic with the Pipeline

class BaseProductLoader(ItemLoader):
    # we set the default class to product (don't change)
    default_item_class = Product

    # by default the output takes the first value, works for most values that aren't arrays
    default_output_processor = TakeFirst()

    # for the url we just strip it
    url_in = MapCompose(str.strip)

    # same for the platform (espetially since it's set manually)
    platform_in = MapCompose(str.strip)

    # you get the idea
    seller_in = MapCompose(str.strip)

    # We can't really get ratings here
    seller_rating_in = MapCompose(str.strip, float)

    name_in = MapCompose(str.strip)

    category_in = MapCompose(str.strip)

    file_urls_in = MapCompose(str.strip)
    file_urls_out = Identity()

    # for the prices we only keep the numbers, we remove things like the dong symbol or the dots
    original_price_in = MapCompose(keep_only_numbers)
    final_price_in = MapCompose(keep_only_numbers)

    # for each text in the description, we strip
    description_in = MapCompose(str.strip)
    # filter out empty strings, then join
    description_out = Compose(filter_empty_strings, Join(" "))

    # same for the short description
    short_description_in = MapCompose(str.strip)
    short_description_out = Compose(filter_empty_strings, Join(" "))

    product_rating_in = MapCompose(str.strip, lambda x: normalize_rating(x, max_value=5.0))

    review_count_in = MapCompose(keep_only_numbers)

    free_delivery_in = MapCompose(bool)

    days_for_return_in = MapCompose(keep_only_numbers)

    # months; text in years is converted, unknown stays empty (ETL stores -1)
    warranty_duration_in = MapCompose(warranty_months)