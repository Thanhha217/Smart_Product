import asyncio
from datetime import datetime, timezone

import scrapy

from scrapers.base.specs import mwg_specs
from scrapers.base.ratings import MWG_DESCRIPTION_XPATH, jsonld_description, jsonld_rating
from scrapers.base.spider import BaseProductSpider
from scrapers.sites.dienmayxanh.loader import DienmayxanhLoader
from scrapers.sites.dienmayxanh.listing import get_listing_items


class DienmayxanhSpider(BaseProductSpider):
    name = "dienmayxanh"
    kafka_topic = "dienmayxanh_topic"

    custom_settings = {
        "ITEM_PIPELINES": {"scrapers.base.pipeline.CategoryCapPipeline": 200, "scrapers.base.pipeline.KafkaPipeline": 300},
        "DOWNLOAD_DELAY": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 4,
        "AUTOTHROTTLE_ENABLED": False,
    }

    async def start(self):
        self.logger.info("[spider] start() called")
        listing_items = await asyncio.to_thread(get_listing_items)
        self.logger.info(f"[spider] get_listing_items returned {len(listing_items)} items")
        for item in listing_items:
            yield scrapy.Request(
                item["url"],
                callback=self.parse_product,
                cb_kwargs={"listing_data": item},
            )

    def parse(self, _response):
        pass

    def parse_product(self, response, listing_data: dict):
        loader = DienmayxanhLoader(response=response)

        loader.add_value("url", response.url)
        loader.add_value("platform", "Điện Máy Xanh")
        loader.add_value("seller", "Điện Máy Xanh")
        loader.add_value("seller_rating", "-1")

        loader.add_value("name", listing_data.get("name"))
        loader.add_value("category", listing_data.get("category"))
        loader.add_value("final_price", listing_data.get("final_price"))
        loader.add_value("file_urls", listing_data.get("file_urls", []))

        temp_price = response.css(".box-price__old::text").get(default="")
        if temp_price:
            loader.add_value("original_price", temp_price)
        else:
            loader.add_value("original_price", listing_data.get("final_price"))

        # article of the "Thông tin sản phẩm" tab (absent on some DMX pages -> left empty);
        # one-line JSON-LD summary as short description
        description = [t for t in response.xpath(MWG_DESCRIPTION_XPATH).getall() if t.strip()]
        short_desc = jsonld_description(response.text)
        if description:
            loader.add_value("description", description)
        if short_desc:
            loader.add_value("short_description", short_desc)

        # same data as TGDD: JSON-LD aggregateRating, ratingValue over ratingCount star ratings
        rating = jsonld_rating(response.text, count_key="ratingCount")
        if rating["rating"] is not None:
            loader.add_value("product_rating", str(rating["rating"]))
        loader.add_value("review_count", str(rating["count"]))

        # Actually free for most expensive products but no way to know without setting an adress
        loader.add_value("free_delivery", False)

        # Fixed by the platform
        loader.add_value("days_for_return", 30)

        product_tags = response.css("#policy .policy__list > li ::text").getall()
        

        warranty_duration = "0"
        for i in range(len(product_tags)):
            if "chính hãng" in product_tags[i].strip().lower():
                warranty_duration = product_tags[i].strip().lower()

        loader.add_value("warranty_duration", warranty_duration)

        loader.add_value("scraped_at", datetime.now(timezone.utc).timestamp())

        item = loader.load_item()
        item["specs"] = mwg_specs(response.text)
        return item
