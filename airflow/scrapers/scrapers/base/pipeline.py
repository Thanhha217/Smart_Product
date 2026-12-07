from kafka import KafkaProducer
import json


class KafkaPipeline:
    producer = None
    SERVER_ADDRESS = "kafka:9092"

    def open_spider(self, spider):
        self.producer = KafkaProducer(
            bootstrap_servers=self.SERVER_ADDRESS,
            value_serializer=lambda v: json.dumps(v).encode('utf-8')
        )

    def close_spider(self, spider):
        self.producer.flush()
        self.producer.close()

    def process_item(self, item, spider):
        topic = getattr(spider, 'kafka_topic', 'default_topic')
        self.producer.send(topic, dict(item))
        return item


class CategoryCapPipeline:
    """At most MAX_ITEMS_PER_CATEGORY distinct products per category for one spider run, so a
    bounded crawl is spread over the 6 categories instead of filling up on the first listing.
    0 (default) = no cap. The same product page reached twice (several search terms on CellphoneS)
    is sent once. When CATEGORY_COUNT categories are full the spider stops ("category_cap").

        scrapy crawl fpt_shop -s MAX_ITEMS_PER_CATEGORY=30
    """

    def __init__(self, cap=0, categories=6, crawler=None):
        self.cap = int(cap or 0)
        self.categories = int(categories or 6)
        self.crawler = crawler
        self.seen_urls = set()
        self.counts = {}
        self.closing = False

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.settings.getint("MAX_ITEMS_PER_CATEGORY", 0),
                   crawler.settings.getint("CATEGORY_COUNT", 6), crawler)

    @staticmethod
    def _key(value) -> str:
        if isinstance(value, (list, tuple)):
            value = value[0] if value else ""
        return " ".join(str(value or "").lower().split())

    def process_item(self, item, spider=None):
        from scrapy.exceptions import DropItem
        if self.cap <= 0:
            return item
        url = self._key(item.get("url"))
        if url and url in self.seen_urls:
            raise DropItem(f"same product page again: {url}")
        category = self._key(item.get("category"))
        if self.counts.get(category, 0) >= self.cap:
            raise DropItem(f"category '{category}' already has {self.cap} products")
        self.seen_urls.add(url)
        self.counts[category] = self.counts.get(category, 0) + 1
        full = sum(1 for n in self.counts.values() if n >= self.cap)
        if full >= self.categories and not self.closing and self.crawler is not None:
            self.closing = True
            self.crawler.engine.close_spider(spider or self.crawler.spider, "category_cap")
        return item

    def close_spider(self, spider=None):
        if self.cap > 0:
            print(f"category cap {self.cap}: {dict(sorted(self.counts.items()))}", flush=True)
