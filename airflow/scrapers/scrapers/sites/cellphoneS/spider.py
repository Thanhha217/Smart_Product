import re
import json
from datetime import datetime, timezone

import scrapy

from scrapers.base.specs import cellphones_specs
from scrapers.base.ratings import CELLPHONES_DESCRIPTION_CSS, jsonld_description, jsonld_objects, jsonld_rating
from scrapers.base.accessory import fold, is_accessory_name
from scrapers.base.spider import BaseProductSpider
from scrapers.sites.cellphoneS.loader import CellphoneSLoader


BASE_URL = "https://cellphones.com.vn"
SEARCH_API_URL = "https://api.cellphones.com.vn/graphql-search/v2/graphql/query"

API_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Origin": "https://cellphones.com.vn",
    "Referer": "https://cellphones.com.vn/",
    "X-Client-Type": "web",
}

HTML_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "Accept": "text/html",
    "Referer": "https://cellphones.com.vn/",
}

CATEGORY_SEARCH_QUERIES = {
    "smartphone": "dien thoai",
    "laptop": "laptop",
    "earphone": "tai nghe",
    "computer_monitor": "man hinh may tinh",
    "tablet": "may tinh bang",
    "smartwatch": "dong ho thong minh",
}  # only the 6 in-scope categories (docs/TASKS.md)

CATEGORY_URI_MAP = {
    "mobile": "smartphone",
    "laptop": "laptop",
    "tai-nghe": "earphone",
    "tai-nghe-bluetooth": "earphone",
    "tai-nghe-co-day": "earphone",
    "man-hinh": "computer_monitor",
    "tablet": "tablet",
    "ipad": "tablet",
    "dong-ho-thong-minh": "smartwatch",
    "dong-ho-thong-minh-nghe-goi": "smartwatch",
    "dong-ho-thong-minh-chong-nuoc": "smartwatch",
    "dong-ho-the-thao": "smartwatch",
    "loa": "speaker",
    "loa-bluetooth": "speaker",
    "chuot": "mouse",
    "chuot-khong-day": "mouse",
    "pin-du-phong": "power_bank",
}

SEARCH_QUERY = """
query advanced_search {
  advanced_search(
    user_query: { terms: "%s", province: 15 }
    page: %d
  ) {
    products {
      product_id name product_condition sku url_path price
      special_price stock_available_id thumbnail
      promotion_information
      category_objects { path category_id level name uri }
      display_price display_root_price
    }
    meta { total page }
  }
}
"""


USED_NAME = re.compile(r"\b(cũ|đã kích hoạt|hàng trưng bày|đổi bảo hành|like new|refurbished)\b", re.IGNORECASE)


def is_used(product: dict) -> bool:
    """Not a new unit: the search API's product_condition ("Mới" / "Cũ"), or the name when it is missing."""
    condition = str(product.get("product_condition") or "").strip().lower()
    if condition:
        return condition != "mới"
    return bool(USED_NAME.search(str(product.get("name") or "")))


# "Dán màn hình laptop Kasr" sits in Phụ kiện > Dán màn hình > Laptop: its category list contains "laptop".
def is_accessory(product: dict) -> bool:
    """An accessory, not a device: filed under a "phu-kien..." category, or named like one."""
    if any(str(cat.get("uri") or "").startswith("phu-kien") for cat in product.get("category_objects") or []):
        return True
    return is_accessory_name(product.get("name"))


def breadcrumb_is_accessory(html: str) -> bool:
    """The product page's own breadcrumb (JSON-LD BreadcrumbList) starts with "Phụ kiện"."""
    for obj in jsonld_objects(html):
        if obj.get("@type") == "BreadcrumbList":
            names = [fold((el.get("item") or {}).get("name") or el.get("name")) for el in obj.get("itemListElement") or []]
            return len(names) > 1 and names[1].startswith("phu kien")
    return False


IMAGE_BASE = "https://cdn.cellphones.com.vn/media/catalog/product/"
IMAGES_PER_PRODUCT = 2


def cellphones_image_url(value) -> str | None:
    """A working product image URL from a thumbnail path, a resized CDN URL or the page's og:image.
    Resized URLs (".../plain/https://cellphones.com.vn/media/catalog/product/...") are unwrapped to the
    original; og:image's "/media//t/e/x.png" (404) is repaired to "/media/catalog/product/t/e/x.png".
    Anything that is not a catalog product picture (logos, placeholders) gives None."""
    value = str(value or "").strip()
    if not value:
        return None
    if not value.startswith("http"):
        return IMAGE_BASE + value.lstrip("/")
    if "/plain/" in value:
        value = value.split("/plain/", 1)[1]
    value = value.replace("/media//", "/media/catalog/product/")
    if "/media/catalog/product/" not in value:
        return None
    return IMAGE_BASE + value.split("/media/catalog/product/", 1)[1]


def product_image_urls(candidates, limit: int = IMAGES_PER_PRODUCT) -> list[str]:
    """First `limit` distinct product images, in order."""
    out: list[str] = []
    for value in candidates:
        url = cellphones_image_url(value)
        if url and url not in out:
            out.append(url)
    return out[:limit]


class CellphoneSSpider(BaseProductSpider):
    name = "cellphone_s"
    kafka_topic = "cellphone_s_topic"

    custom_settings = {
        "ITEM_PIPELINES": {"scrapers.base.pipeline.CategoryCapPipeline": 200, "scrapers.base.pipeline.KafkaPipeline": 300},
        "DOWNLOAD_DELAY": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 4,
        "AUTOTHROTTLE_ENABLED": False,
    }

    async def start(self):
        for std_category, search_terms in CATEGORY_SEARCH_QUERIES.items():
            yield scrapy.Request(
                url=SEARCH_API_URL,
                method="POST",
                body=json.dumps({
                    "query": SEARCH_QUERY % (search_terms, 1),
                    "variables": {},
                }),
                headers=API_HEADERS,
                callback=self.parse,
                cb_kwargs={
                    "page": 1,
                    "std_category": std_category,
                    "search_terms": search_terms,
                },
            )

    def parse(self, response, page, std_category, search_terms):
        payload = response.json()
        search_data = payload["data"]["advanced_search"]
        products = search_data.get("products") or []
        meta = search_data.get("meta") or {}
        total = meta.get("total", 0)
        page_size = len(products) if products else 20
        total_pages = (total + page_size - 1) // page_size

        for product in products:
            if self._get_category(product) != std_category:
                continue
            if is_used(product):
                continue   # used / activated / display units (06/12/2026: 32 of 60 search results)
            if is_accessory(product):
                continue   # screen protectors, cases, straps found by the device keyword

            yield scrapy.Request(
                url=f"{BASE_URL}/{product['url_path']}",
                headers=HTML_HEADERS,
                callback=self.parse_product,
                cb_kwargs={
                    "api_product": product,
                    "std_category": std_category,
                },
            )

        if page < total_pages:
            yield scrapy.Request(
                url=SEARCH_API_URL,
                method="POST",
                body=json.dumps({
                    "query": SEARCH_QUERY % (search_terms, page + 1),
                    "variables": {},
                }),
                headers=API_HEADERS,
                callback=self.parse,
                cb_kwargs={
                    "page": page + 1,
                    "std_category": std_category,
                    "search_terms": search_terms,
                },
            )

    def parse_product(self, response, api_product, std_category):
        if breadcrumb_is_accessory(response.text):
            self.logger.info("accessory skipped: %s", response.url)
            return None
        loader = CellphoneSLoader(response=response)

        loader.add_value("url", f"{BASE_URL}/{api_product['url_path']}")
        loader.add_value("platform", "CellPhones")
        loader.add_value("seller", "CellPhones")
        loader.add_value("seller_rating", "-1")
        loader.add_value("name", api_product["name"])
        loader.add_value("category", std_category)

        # thumbnail of the search API first (the listing picture), then the product gallery.
        # The page's og:image is broken: it drops "catalog/product/" from the path (404, 06/12/2026).
        candidates = [api_product.get("thumbnail")]
        candidates += response.css(".swiper-product-gallery img::attr(src)").getall()
        candidates.append(response.xpath("//meta[@property='og:image']/@content").get())
        image_urls = product_image_urls(candidates)
        if image_urls:
            loader.add_value("file_urls", image_urls)

        # API returns prices as floats in scientific notation (e.g. 1.69e+06),
        # so we cast to int BEFORE str() to avoid a trailing ".0" that the
        # loader's keep_only_numbers would strip and turn into a 10x value.
        loader.add_value("final_price", str(int(api_product.get("display_price") or 0)))
        loader.add_value("original_price", str(int(api_product.get("display_root_price") or 0)))

        promo_html = api_product.get("promotion_information") or ""
        promo_text = " ".join(
            t.strip()
            for t in scrapy.Selector(text=promo_html).xpath("//text()").getall()
            if t.strip()
        ).lower()
        loader.add_value(
            "free_delivery",
            "miễn phí" in promo_text or "free ship" in promo_text,
        )

        loader.add_value("days_for_return", "30")
        # warranty: not on the search API and not parsed from the page yet -> left empty (ETL stores -1);
        # the hard-coded "12" it used to send was not read from any source.

        # the page is a Next.js app since 2026: article in .cps-content-introduction, rating in the
        # JSON-LD Product aggregateRating (missing when the product has no review -> rating left empty)
        loader.add_css("description", CELLPHONES_DESCRIPTION_CSS)
        short = jsonld_description(response.text)
        if short:
            loader.add_value("short_description", short)

        rating = jsonld_rating(response.text, count_key="reviewCount")
        if rating["rating"] is not None:
            loader.add_value("product_rating", str(rating["rating"]))
        loader.add_value("review_count", str(rating["count"]))

        loader.add_value("scraped_at", datetime.now(timezone.utc).timestamp())

        item = loader.load_item()

        # Fill schema defaults for fields that may be missing when the product
        # page has no rating, reviews, or description (e.g. brand-new products).
        item.setdefault("description", "")
        item.setdefault("short_description", "")
        item["specs"] = cellphones_specs(response.text)

        return item

    @staticmethod
    def _get_category(product):
        for cat in product.get("category_objects") or []:
            uri = cat.get("uri", "")
            if uri in CATEGORY_URI_MAP:
                return CATEGORY_URI_MAP[uri]
        return ""
