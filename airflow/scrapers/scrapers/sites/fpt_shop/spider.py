from datetime import datetime, timezone
import json

from scrapy import Request

from scrapers.base.specs import fpt_attribute_specs, fpt_attribute_url, fpt_sku, fpt_specs, fpt_with_page
from scrapers.base.ratings import fpt_rating
from scrapers.base.spider import BaseProductSpider
from scrapers.sites.fpt_shop.loader import FptShopLoader, fpt_api_fields, fpt_image_url, is_accessory
from functools import partial


MAX_PRODUCTS_PER_REQUEST = 50
IMAGES_PER_PRODUCT = 2

# Headers the browser sends to FPT's attribute API (seen on the GPU machine, 08/12/2026)
ATTRIBUTE_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "order-channel": "1",
    "Referer": "https://fptshop.com.vn/",
    "Accept-Language": "vi-VN",
}

# Only the 6 in-scope categories (docs/TASKS.md): API slug -> category label sent to the ETL.
# Verified 06/12/2026 (totalCount: phones 139, laptops 389, tablets 94, monitors 188,
# smartwatch 413, headphones 308). The label comes from the slug, not from the API's productType,
# which says "Android" for phones AND tablets.
CATEGORY_SLUGS = {
    "dien-thoai": "Điện thoại",
    "may-tinh-xach-tay": "Laptop",
    "may-tinh-bang": "Máy tính bảng",
    "man-hinh": "Màn hình máy tính",
    "smartwatch": "Đồng hồ thông minh",
    "phu-kien/tai-nghe": "Tai nghe",   # "tai-nghe" alone returns HTTP 400
}

class FptShopSpider(BaseProductSpider):
    name = "fpt_shop"
    kafka_topic = "fpt_topic"

    custom_settings = {
        "ITEM_PIPELINES": {"scrapers.base.pipeline.CategoryCapPipeline": 200, "scrapers.base.pipeline.KafkaPipeline": 300},
        "DOWNLOAD_DELAY": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 4,
        "AUTOTHROTTLE_ENABLED": False,
    }

    # The list of starting url the spider will scrape from
    start_urls = [
        "https://fptshop.com.vn/",
    ]

    # We can use the hidden api to fetch all the products from a category
    def fetch_category_products(self, category, skipCount, response):
        api_url = "https://papi.fptshop.com.vn/gw/v1/public/fulltext-search-service/category"

        json_content = {
            "skipCount": skipCount,
            "maxResultCount": MAX_PRODUCTS_PER_REQUEST,
            "sortMethod": "noi-bat",
            "slug": category, #"dien-thoai", #category name
            "categoryType": "category",
            "location": {}
        }

        return Request(
            url=api_url, 
            method='POST',
            body=json.dumps(json_content),
            headers={'Content-Type': 'application/json'},
            callback=partial(self.parse_category, category, skipCount) #self.parse_category
        )


    def parse(self, response):
        # Kick off pagination for every category we want to crawl.
        for slug in CATEGORY_SLUGS:
            yield self.fetch_category_products(slug, 0, response)


    def parse_category(self, category, skipCount, response):
        data = json.loads(response.text)
        products = data.get('items', [])

        for product in products:
            if is_accessory(product):
                continue   # straps, chargers listed under "smartwatch"
            slug = product.get("slug")
            product_url = f"https://fptshop.com.vn/{slug}"
            yield Request(url=product_url, callback=self.parse_product,
                          cb_kwargs={"api_item": product, "category": CATEGORY_SLUGS.get(category, "")})
        
        if len(products) != 0:
            yield self.fetch_category_products(category, skipCount+MAX_PRODUCTS_PER_REQUEST, response)
        


    def parse_product(self, response, api_item=None, category=""):
        # Price, rating, warranty and product type come from the category API item: the product
        # page's price block changed and the old CSS selector returned nothing (06/12/2026).
        api = fpt_api_fields(api_item or {})
        loader = FptShopLoader(response=response)

        loader.add_value("url", response.url)
        loader.add_value("platform", "FPT Shop")
        loader.add_value("seller", "FPT Shop")
        loader.add_value("seller_rating", "-1")

        loader.add_css("name", "h1::text")
        if api["name"]:
            loader.add_value("name", api["name"])

        # category of the listing we came from; the breadcrumb says "Phụ kiện" for headphones
        if category:
            loader.add_value("category", category)
        loader.add_css("category", "#ThongTinSanPham > section:first-child > nav:first-child > ol:first-child > li:nth-of-type(2) span::text")

        image_urls = response.css(
            '#ThongTinSanPham > section:nth-of-type(2) > div:first-child > div:first-child > div:first-child > div:first-child > div:first-child > .swiper-slide .\\!\\[width\\:50\\%\\] img::attr(src)'
        ).getall()[:IMAGES_PER_PRODUCT]
        loader.add_value("file_urls", [fpt_image_url(u) for u in image_urls] or api["file_urls"])

        if api["final_price"]:
            loader.add_value("final_price", str(api["final_price"]))
        if api["original_price"]:
            loader.add_value("original_price", str(api["original_price"]))
        # rating + count from the page's flight data (`comment` object). FPT's JSON-LD aggregateRating
        # is hard-coded (4.9, and 89 reviews for a product with none) and is never read. The category
        # API's averageScore has no count: fallback only when the page block is missing.
        page_rating = fpt_rating(response.text)
        if page_rating is not None:
            if page_rating["rating"] is not None:
                loader.add_value("product_rating", str(page_rating["rating"]))
            loader.add_value("review_count", str(page_rating["count"]))
        elif api["product_rating"] is not None:
            loader.add_value("product_rating", str(api["product_rating"]))
        if api["warranty_text"]:
            loader.add_value("warranty_duration", api["warranty_text"])

        # we get the description array (the text of every child of #MoTaSanPham)
        loader.add_css("description", "#MoTaSanPham ::text")

        # a shorter version of the description, gets the bold text
        loader.add_css("short_description", "#MoTaSanPham strong::text")


        # Fixed, not really flexible but it's litteraly the same for every product on this website
        loader.add_value("days_for_return", 30)

        product_tags = response.css("#ThongTinSanPham > section:nth-of-type(2) > div:first-child > div:first-child > div:nth-of-type(3) > div:nth-of-type(2) span::text").getall()
        
        free_delivery = False
        for tag in product_tags:
            if "miễn phí" in tag.lower():
                free_delivery = True
            if "bảo hành" in tag.lower() and not api["warranty_text"]:
                loader.add_value("warranty_duration", tag)

        loader.add_value("free_delivery", free_delivery)

        # we get the scraping time
        loader.add_value("scraped_at", datetime.now(timezone.utc).timestamp())

        item = loader.load_item()
        # the page has only the headline specs; the full table comes from the attribute API, one more
        # request per product. If that request fails the item goes out with the page rows.
        item["specs"] = fpt_specs(response.text)
        return Request(fpt_attribute_url(response.url, fpt_sku(response.text)), headers=ATTRIBUTE_HEADERS,
                       callback=self.parse_attributes, errback=self.attributes_failed,
                       cb_kwargs={"item": item, "page": response.text}, dont_filter=True)

    def parse_attributes(self, response, item, page):
        try:
            rows = fpt_attribute_specs(json.loads(response.text))
        except ValueError:
            rows = []
        if rows:
            item["specs"] = fpt_with_page(rows, page)
        return item

    def attributes_failed(self, failure):
        self.logger.warning("FPT attribute API failed (%s): keeping the page's headline specs", failure.value)
        return failure.request.cb_kwargs["item"]
