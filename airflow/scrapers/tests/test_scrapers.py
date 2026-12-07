"""Crawler checks (T5) that run offline: the 6-category scope, robots.txt / crawl-delay handling,
FPT price fields from the category API, warranty in months, nothing hard-coded.

    cd airflow/scrapers && python -m pytest -q tests      (needs scrapy; no network)
"""
import json
import os
import sys
from pathlib import Path

import pytest
from scrapy.http import HtmlResponse, Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CATEGORY_EMBEDDINGS", "off")
ETL = ROOT.parents[1] / "backend" / "services" / "etl-worker"

from scrapers import settings  # noqa: E402
from scrapers.base import mwg_listing, politeness  # noqa: E402
from scrapers.base.loader import warranty_months  # noqa: E402
from scrapers.sites.cellphoneS import spider as cellphones  # noqa: E402
from scrapers.sites.dienmayxanh import listing as dmx  # noqa: E402
from scrapers.sites.fpt_shop import spider as fpt  # noqa: E402
from scrapers.sites.fpt_shop.loader import fpt_api_fields, is_accessory  # noqa: E402
from scrapers.sites.phongvu.spider import PhongVuSpider  # noqa: E402
from scrapers.sites.tgdd import listing as tgdd  # noqa: E402
from scrapers.sites.tgdd.spider import TGDDSpider  # noqa: E402

IN_SCOPE = {"laptops", "monitors", "tablets", "smartphones", "smartwatches", "headphones"}


# ---- scope: exactly the 6 categories, as the ETL will file them ---------------------------------

def _etl_slug(label):
    sys.path.insert(0, str(ETL))
    from taxonomy.matcher import match_category
    return match_category(label).slug


@pytest.mark.parametrize("site,labels", [
    ("fpt", list(fpt.CATEGORY_SLUGS.values())),
    ("cellphones", list(cellphones.CATEGORY_SEARCH_QUERIES)),
    ("tgdd", list(tgdd.CATEGORIES.values())),
    ("dienmayxanh", list(dmx.CATEGORIES.values())),
    ("phongvu", list(PhongVuSpider.CATEGORY_URLS)),
])
def test_every_spider_crawls_exactly_the_six_categories(site, labels):
    slugs = [_etl_slug(label) for label in labels]
    assert sorted(slugs) == sorted(IN_SCOPE), f"{site}: {dict(zip(labels, slugs))}"


def test_fpt_headphones_use_the_slug_the_api_accepts():
    assert "phu-kien/tai-nghe" in fpt.CATEGORY_SLUGS and "tai-nghe" not in fpt.CATEGORY_SLUGS


# ---- politeness ---------------------------------------------------------------------------------

ROBOTS = "User-agent: *\nCrawl-delay: 5\nDisallow: /gio-hang/\n"


@pytest.fixture(autouse=True)
def _fresh_robots_cache():
    politeness._PARSERS.clear()
    yield
    politeness._PARSERS.clear()


def test_settings_obey_robots_txt():
    assert settings.ROBOTSTXT_OBEY is True


def test_robots_rules_and_crawl_delay_are_read():
    fetch = lambda url: ROBOTS  # noqa: E731
    assert politeness.allowed("https://shop.vn/laptop/abc", "Mozilla/5.0", fetch=fetch)
    assert not politeness.allowed("https://shop.vn/gio-hang/1", "Mozilla/5.0", fetch=fetch)
    assert politeness.crawl_delay("https://shop.vn/", "Mozilla/5.0", fetch=fetch) == 5.0


def test_missing_robots_txt_allows_and_keeps_the_default_delay():
    def fetch(url):
        raise OSError("404")
    assert politeness.allowed("https://api.shop.vn/x", "Mozilla/5.0", fetch=fetch)
    assert politeness.crawl_delay("https://api.shop.vn/x", "Mozilla/5.0", default=1.0, fetch=fetch) == 1.0


def test_robots_text_is_extracted_from_the_flaresolverr_page():
    html = "<html><body><pre>User-agent: *\nDisallow: /cart/\n</pre></body></html>"
    assert politeness.robots_text_from_html(html).strip() == "User-agent: *\nDisallow: /cart/"


def test_transient_errors_are_retried_then_raised():
    calls, sleeps = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise OSError("SSL: UNEXPECTED_EOF_WHILE_READING")
        return "ok"
    assert politeness.with_retries(flaky, sleep=sleeps.append) == "ok" and sleeps == [2.0, 4.0]
    with pytest.raises(OSError):
        politeness.with_retries(lambda: (_ for _ in ()).throw(OSError("down")), sleep=lambda s: None)


def test_mwg_listing_skips_a_page_robots_txt_forbids(monkeypatch):
    monkeypatch.setattr(politeness, "allowed", lambda url, ua, fetch=None: False)
    monkeypatch.setattr(mwg_listing.urllib.request, "urlopen",
                        lambda *a, **k: pytest.fail("must not call the site"))
    assert mwg_listing._fetch_page("https://www.thegioididong.com", 44, 1) == ("", 0)


def test_tgdd_respects_its_crawl_delay_of_5_seconds():
    assert TGDDSpider.custom_settings["DOWNLOAD_DELAY"] >= 5
    assert TGDDSpider.custom_settings["CONCURRENT_REQUESTS_PER_DOMAIN"] == 1


# ---- field parsing ------------------------------------------------------------------------------

@pytest.mark.parametrize("text,months", [
    ("Bảo hành 2 năm", 24), ("bảo hành chính hãng 12 tháng", 12), ("24", 24), (18, 18),
    ("Bảo hành 1,5 năm", 18), ("0", None), ("Hàng chính hãng", None), (None, None),
])
def test_warranty_is_stored_in_months(text, months):
    assert warranty_months(text) == months


API_ITEM = {
    "name": "Lenovo IdeaPad Slim 3", "displayName": "Lenovo IdeaPad Slim 3 16IWC11",
    "price": 24990000, "originalPrice": 24990000, "currentPrice": 18690000,
    "averageScore": 4.8, "maxScore": 5, "productType": {"name": "Laptop"},
    "keySellingPoints": [{"title": "Chuẩn Copilot+ PC"}, {"title": "Bảo hành 2 năm"}],
    "image": {"src": "https://cdn2.fptshop.com.vn/x.png"},
}


def test_fpt_api_gives_sale_price_list_price_rating_and_warranty():
    f = fpt_api_fields(API_ITEM)
    assert (f["final_price"], f["original_price"]) == (18690000, 24990000)
    assert f["product_rating"] == 4.8 and f["warranty_text"] == "Bảo hành 2 năm"


def test_fpt_missing_values_stay_empty_instead_of_defaults():
    f = fpt_api_fields({"price": 0, "averageScore": 0})
    assert f["final_price"] is None and f["original_price"] is None and f["product_rating"] is None
    assert f["warranty_text"] is None and f["file_urls"] == []


def test_fpt_watch_listing_drops_accessories():
    assert is_accessory({"productType": {"name": "Phụ kiện tiện ích"}})
    assert not is_accessory({"productType": {"name": "Đồng hồ thông minh"}})


def test_fpt_product_item_takes_price_and_category_from_the_api_not_the_page():
    url = "https://fptshop.com.vn/may-tinh-xach-tay/lenovo-ideapad-slim-3"
    html = "<html><body><h1>Lenovo IdeaPad Slim 3 16IWC11</h1><div id='MoTaSanPham'><p>Mô tả</p></div></body></html>"
    response = HtmlResponse(url=url, body=html.encode(), encoding="utf-8", request=Request(url))
    request = fpt.FptShopSpider().parse_product(response, api_item=API_ITEM, category="Laptop")
    item = request.cb_kwargs["item"]          # the item waits for the attribute API answer
    assert item["final_price"] == 18690000 and item["original_price"] == 24990000
    assert item["category"] == "Laptop" and item["warranty_duration"] == 24
    assert abs(item["product_rating"] - 0.96) < 1e-9
    assert item["file_urls"] == ["https://cdn2.fptshop.com.vn/x.png"]


@pytest.mark.parametrize("link,category", [
    ("/dien-thoai-di-dong-honor-600-5g-8-256gb--s260600961", "smartphone"),
    ("/dien-thoai-samsung-galaxy-a17-5g-8gb-128gb--s251002040", "smartphone"),
    ("/may-tinh-bang-xiaomi-pad-7-8gb-128gb--s250419082?selectPromotionId=1", "tablet"),
    ("https://phongvu.vn/tai-nghe-asus-rog-cetra-ii-core--s210503059", "earphone"),
    ("/nhan-9fit-smart-ring-size-10--s250115703", None),
    ("/ban-phim-logitech-k120--s1202937", None),
    ("/giay-nhiet-k57x38--s1", None),
])
def test_phongvu_category_comes_from_the_product_url(link, category):
    from scrapers.sites.phongvu.spider import category_from_url
    assert category_from_url(link) == category


def test_phongvu_stops_paging_when_a_page_brings_no_new_product():
    spider = PhongVuSpider()
    spider._seen_links = {}
    html = b'<a href="/dien-thoai-samsung-galaxy-a17--s1">x</a><a href="/ban-phim-k120--s2">y</a>'
    page = HtmlResponse(url="https://phongvu.vn/c/x", body=html, encoding="utf-8",
                        request=Request("https://phongvu.vn/c/x", meta={"category": "smartphone", "page": 1}))
    first = list(spider.parse(page))
    product_requests = [r for r in first if json.loads(r.body)["url"].endswith("--s1")]
    assert len(product_requests) == 1 and not any("ban-phim" in r.body.decode() for r in first)
    assert list(spider.parse(page)) == []                      # same products again -> stop


def test_no_spider_sends_a_hard_coded_warranty():
    for path in (ROOT / "scrapers" / "sites").rglob("spider.py"):
        assert 'add_value("warranty_duration", "12")' not in path.read_text(encoding="utf-8"), path


# --- ratings, review counts, descriptions (trimmed real pages saved 06/12/2026 in tests/fixtures) ---
from scrapers.base import ratings  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def page(name, url):
    body = (FIXTURES / name).read_bytes()
    return HtmlResponse(url=url, body=body, encoding="utf-8", request=Request(url))


def test_cellphones_rating_and_review_count_come_from_jsonld():
    assert ratings.jsonld_rating((FIXTURES / "cellphones_ip16.html").read_text(encoding="utf-8")) == {"rating": 4.9, "count": 370}


def test_product_without_reviews_has_no_rating_instead_of_zero_stars():
    assert ratings.jsonld_rating((FIXTURES / "cellphones_g4.html").read_text(encoding="utf-8")) == {"rating": None, "count": 0}
    assert ratings.jsonld_rating("<html></html>") == {"rating": None, "count": 0}


def test_tgdd_count_is_the_number_of_star_ratings():
    html = (FIXTURES / "tgdd_hp.html").read_text(encoding="utf-8")
    assert ratings.jsonld_rating(html, count_key="ratingCount") == {"rating": 4.9, "count": 8213}


def test_fpt_rating_comes_from_the_page_data_not_the_fake_jsonld():
    p1 = ratings.fpt_rating((FIXTURES / "fpt_p1.html").read_text(encoding="utf-8"))
    assert p1["rating"] == 5.0 and p1["count"] == 195
    p2_html = (FIXTURES / "fpt_p2.html").read_text(encoding="utf-8")
    assert ratings.jsonld_rating(p2_html)["count"] == 89            # what the hard-coded JSON-LD claims
    assert ratings.fpt_rating(p2_html) == {"rating": None, "count": 0, "distribution": ratings.fpt_rating(p2_html)["distribution"]}
    assert ratings.fpt_rating("<html></html>") is None


def test_fpt_rating_is_the_exact_mean_of_the_star_distribution():
    html = ('self.__next_f.push([1,"{\\"comment\\":{\\"score\\":5,\\"rating\\":20,\\"comment\\":3,\\"ratingItems\\":'
            '[{\\"score\\":5,\\"totalRating\\":19},{\\"score\\":4,\\"totalRating\\":1}]}}"])')
    assert ratings.fpt_rating(html)["rating"] == 4.95 and ratings.fpt_rating(html)["count"] == 20


def _pv(total, reviews, avg=5):
    return {"props": {"pageProps": {"serverProduct": {"rating": {
        "totalReviews": total, "averageRating": avg, "reviews": reviews}}}}}


def test_phongvu_drops_reviews_written_by_its_own_staff():
    staff = {"userContact": "intern.seo@phongvu-office.vn", "review": {"rating": 5}}
    buyer = {"userContact": "an@gmail.com", "review": {"rating": 3}}
    assert ratings.phongvu_rating(_pv(2, [staff, staff])) == {"rating": None, "count": 0}
    assert ratings.phongvu_rating(_pv(2, [staff, buyer])) == {"rating": 3.0, "count": 1}
    assert ratings.phongvu_rating(_pv(0, [])) == {"rating": None, "count": 0}
    assert ratings.phongvu_rating(_pv(40, [staff], avg=4.5)) == {"rating": 4.5, "count": 40}   # partial page
    assert ratings.phongvu_rating({}) is None


def test_tgdd_item_has_rating_count_and_the_product_article_only():
    url = "https://www.thegioididong.com/laptop/hp-15-fc0085au-a6vv8pa"
    item = TGDDSpider().parse_product(page("tgdd_hp.html", url), listing_data={"name": "HP 15", "category": "Laptop",
                                                                              "final_price": "10990000"})
    assert abs(item["product_rating"] - 0.98) < 1e-9 and item["review_count"] == 8213
    text = " ".join(item["description"]) if isinstance(item["description"], list) else item["description"]
    assert text.strip() and "bảo hành" not in text.lower()[:40]
    assert item.get("short_description")


def test_dmx_page_without_article_leaves_description_empty():
    url = "https://www.dienmayxanh.com/tai-nghe/thunder"
    item = __import__("scrapers.sites.dienmayxanh.spider", fromlist=["x"]).DienmayxanhSpider().parse_product(
        page("dmx_thunder.html", url), listing_data={"name": "Tai nghe", "category": "Tai nghe", "final_price": "390000"})
    assert not item.get("description")


def test_cellphones_item_without_reviews_sends_no_rating():
    url = "https://cellphones.com.vn/g4.html"
    api = {"url_path": "g4.html", "name": "Tai nghe G4", "display_price": 1.69e6, "display_root_price": 2e6}
    item = cellphones.CellphoneSSpider().parse_product(page("cellphones_g4.html", url), api, "earphone")
    assert "product_rating" not in item and item["review_count"] == 0
    full = cellphones.CellphoneSSpider().parse_product(page("cellphones_ip16.html", url), api, "smartphone")
    assert abs(full["product_rating"] - 0.98) < 1e-9 and full["review_count"] == 370 and full["description"]


@pytest.mark.parametrize("product,used", [
    ({"name": "iPhone 15 128GB", "product_condition": "Mới"}, False),
    ({"name": "iPhone 15 128GB", "product_condition": "Cũ"}, True),
    ({"name": "iPhone 13 128GB cũ đẹp"}, True),
    ({"name": "Samsung Galaxy S24 - Đã kích hoạt"}, True),
    ({"name": "iPad Air M2 cũ trầy xước"}, True),
    ({"name": "Tai nghe Sony WH-1000XM5"}, False),
])
def test_cellphones_used_units_are_detected(product, used):
    assert cellphones.is_used(product) is used


def test_cellphones_search_page_skips_used_units():
    products = [
        {"name": "iPhone 15", "product_condition": "Mới", "url_path": "a.html", "category_objects": [{"uri": "mobile"}]},
        {"name": "iPhone 15 cũ", "product_condition": "Cũ", "url_path": "b.html", "category_objects": [{"uri": "mobile"}]},
    ]
    body = json.dumps({"data": {"advanced_search": {"products": products, "meta": {"total": 2}}}}).encode()
    response = HtmlResponse(url=cellphones.SEARCH_API_URL, body=body, encoding="utf-8", request=Request(cellphones.SEARCH_API_URL))
    urls = [r.url for r in cellphones.CellphoneSSpider().parse(response, 1, "smartphone", "dien thoai")]
    assert urls == ["https://cellphones.com.vn/a.html"]


def test_cellphones_description_is_the_article_without_its_heading():
    url = "https://cellphones.com.vn/iphone-16-pro-max.html"
    api = {"url_path": "iphone-16-pro-max.html", "name": "iPhone 16 Pro Max", "display_price": 3e7, "display_root_price": 3e7}
    item = cellphones.CellphoneSSpider().parse_product(page("cellphones_ip16.html", url), api, "smartphone")
    assert "A18 Pro" in item["description"] and "Đặc điểm nổi bật" not in item["description"]


# --- image links (06/12/2026: FPT links carried a bracketed resize filter, CellphoneS og:image was a 404) ---
from scrapers.sites.fpt_shop.loader import fpt_image_url  # noqa: E402

FPT_IMG = ("https://cdn2.fptshop.com.vn/unsafe/750x0/filters:format(webp):quality(75)/"
           "tai_nghe_anker_k20i_den_3_c7041e1aed.jpg")


def test_fpt_image_link_has_no_resize_filter_or_brackets():
    clean = fpt_image_url(FPT_IMG)
    assert clean == "https://cdn2.fptshop.com.vn/unsafe/750x0/tai_nghe_anker_k20i_den_3_c7041e1aed.jpg"
    assert "(" not in clean and fpt_image_url(clean) == clean
    assert fpt_api_fields({"image": {"src": FPT_IMG}})["file_urls"] == [clean]


@pytest.mark.parametrize("value,url", [
    ("/t/e/text_d_i_1__4_72.png", "https://cdn.cellphones.com.vn/media/catalog/product/t/e/text_d_i_1__4_72.png"),
    ("https://cdn2.cellphones.com.vn/x/media//t/e/text_d_i_1__4_72.png",          # the page's broken og:image
     "https://cdn.cellphones.com.vn/media/catalog/product/t/e/text_d_i_1__4_72.png"),
    ("https://cdn2.cellphones.com.vn/insecure/rs:fill:0:358/q:100/plain/https://cellphones.com.vn/media/catalog/"
     "product/l/a/laptop_asus_zenbook_14_-_1.png",
     "https://cdn.cellphones.com.vn/media/catalog/product/l/a/laptop_asus_zenbook_14_-_1.png"),
    ("https://cdn2.cellphones.com.vn/x/media/wysiwyg/placehoder.png", None),
    ("", None),
])
def test_cellphones_image_links_point_to_the_catalog_picture(value, url):
    assert cellphones.cellphones_image_url(value) == url


def test_cellphones_item_takes_api_thumbnail_then_gallery_not_the_broken_og_image():
    url = "https://cellphones.com.vn/laptop-asus-zenbook-14.html"
    gallery = "https://cdn2.cellphones.com.vn/insecure/rs:fill:0:358/q:100/plain/https://cellphones.com.vn/media/catalog/product/l/a/z_-_1.png"
    html = ('<html><head><meta property="og:image" content="https://cdn2.cellphones.com.vn/x/media//t/e/z.png"/></head>'
            '<body><div class="swiper swiper-product-gallery"><img src="https://cdn2.cellphones.com.vn/x/media/wysiwyg/placehoder.png"/>'
            f'<img src="{gallery}"/><img src="{gallery}"/></div></body></html>')
    response = HtmlResponse(url=url, body=html.encode(), encoding="utf-8", request=Request(url))
    api = {"url_path": "laptop-asus-zenbook-14.html", "name": "Zenbook 14", "display_price": 3e7,
           "display_root_price": 3e7, "thumbnail": "/t/e/z.png"}
    item = cellphones.CellphoneSSpider().parse_product(response, api, "laptop")
    assert item["file_urls"] == ["https://cdn.cellphones.com.vn/media/catalog/product/t/e/z.png",
                                 "https://cdn.cellphones.com.vn/media/catalog/product/l/a/z_-_1.png"]


# ---- bounded crawl spread over the 6 categories (MAX_ITEMS_PER_CATEGORY) ----

from scrapy.exceptions import DropItem  # noqa: E402

from scrapers.base.pipeline import CategoryCapPipeline  # noqa: E402
from scrapers.sites.dienmayxanh.spider import DienmayxanhSpider  # noqa: E402


class _Engine:
    def __init__(self):
        self.closed = []

    def close_spider(self, spider, reason):
        self.closed.append(reason)


class _Crawler:
    def __init__(self):
        self.engine, self.spider = _Engine(), object()


def _item(url, category):
    return {"url": url, "category": category, "name": url}


def test_category_cap_keeps_at_most_n_products_per_category():
    cap = CategoryCapPipeline(cap=2, categories=6)
    kept = []
    for i in range(5):
        for category in ("Laptop", "Điện thoại"):
            try:
                kept.append(cap.process_item(_item(f"https://shop/{category}/{i}", category)))
            except DropItem:
                pass
    assert len(kept) == 4 and cap.counts == {"laptop": 2, "điện thoại": 2}


def test_category_cap_sends_the_same_page_once():
    cap = CategoryCapPipeline(cap=5)
    cap.process_item(_item("https://cellphones.com.vn/a.html", "Điện thoại"))
    with pytest.raises(DropItem):
        cap.process_item(_item("https://cellphones.com.vn/a.html", "Điện thoại"))
    assert cap.counts == {"điện thoại": 1}


def test_category_cap_stops_the_spider_when_every_category_is_full():
    crawler = _Crawler()
    cap = CategoryCapPipeline(cap=1, categories=2, crawler=crawler)
    cap.process_item(_item("u1", "Laptop"))
    assert crawler.engine.closed == []
    cap.process_item(_item("u2", "Tai nghe"))
    assert crawler.engine.closed == ["category_cap"]


def test_no_cap_by_default():
    cap = CategoryCapPipeline()
    for _ in range(3):
        cap.process_item(_item("same", "Laptop"))   # nothing dropped, nothing counted
    assert cap.counts == {}


@pytest.mark.parametrize("spider_cls", [cellphones.CellphoneSSpider, fpt.FptShopSpider, PhongVuSpider, TGDDSpider, DienmayxanhSpider])
def test_every_spider_runs_the_cap_before_kafka(spider_cls):
    pipes = spider_cls.custom_settings["ITEM_PIPELINES"]
    assert pipes["scrapers.base.pipeline.CategoryCapPipeline"] < pipes["scrapers.base.pipeline.KafkaPipeline"]


# ---- CellphoneS: accessories found by a device keyword (staging crawl 07/12/2026) ----

@pytest.mark.parametrize("product, accessory", [
    ({"name": "Dán màn hình laptop Kasr", "category_objects": [{"uri": "laptop"}]}, True),
    ({"name": "Kasr 14 inch", "category_objects": [{"uri": "phu-kien"}, {"uri": "laptop"}]}, True),
    ({"name": "Ốp lưng iPhone 16 Pro Max", "category_objects": [{"uri": "mobile"}]}, True),
    ({"name": "Dây đeo Apple Watch 45mm", "category_objects": [{"uri": "dong-ho-thong-minh"}]}, True),
    ({"name": "Laptop ASUS Vivobook 15", "category_objects": [{"uri": "laptop"}]}, False),
    ({"name": "Tai nghe không dây JBL Tune Beam 2", "category_objects": [{"uri": "tai-nghe"}]}, False),
    ({"name": "Đồng hồ thông minh Masstel Smart Hero 16i", "category_objects": [{"uri": "dong-ho-thong-minh"}]}, False),
])
def test_cellphones_accessory_filter(product, accessory):
    assert cellphones.is_accessory(product) is accessory


def test_cellphones_accessory_page_is_dropped():
    html = (FIXTURES / "cellphones_accessory_breadcrumb.html").read_text(encoding="utf-8")
    assert cellphones.breadcrumb_is_accessory(html) is True
    assert cellphones.CellphoneSSpider().parse_product(
        HtmlResponse(url="https://cellphones.com.vn/dan-man-hinh-laptop-kasr.html", body=html.encode(), encoding="utf-8"),
        api_product={"name": "Dán màn hình laptop Kasr", "url_path": "dan-man-hinh-laptop-kasr.html"},
        std_category="laptop") is None


def test_cellphones_device_page_is_kept():
    html = (FIXTURES / "cellphones_ip16.html").read_text(encoding="utf-8")
    assert cellphones.breadcrumb_is_accessory(html) is False


def test_fpt_accessory_by_name():
    assert is_accessory({"displayName": "Dây đeo đo nhịp tim Garmin HRM-600 Size XS-S", "productType": {"name": "Đồng hồ"}})
    assert not is_accessory({"displayName": "Đồng hồ thông minh Garmin Forerunner 265", "productType": {"name": "Đồng hồ"}})


def test_mwg_listing_drops_e_readers_and_accessories():
    fragment = """
      <a class="main-contain" href="/may-tinh-bang/samsung-galaxy-tab-s10-fe" data-name="Samsung Galaxy Tab S10 FE" data-cate="Máy tính bảng" data-price="9990000"></a>
      <a class="main-contain" href="/may-doc-sach/kindle-2024" data-name="Máy đọc sách New Kindle 2024 6 inch 16 GB" data-cate="Máy đọc sách" data-price="2990000"></a>
      <a class="main-contain" href="/op-lung/op-ipad" data-name="Ốp lưng iPad Air" data-cate="Máy tính bảng" data-price="290000"></a>"""
    items = mwg_listing._parse_fragment(fragment, "https://www.thegioididong.com", "Máy tính bảng")
    assert [i["name"] for i in items] == ["Samsung Galaxy Tab S10 FE"]


@pytest.mark.parametrize("name, accessory", [
    ("RAM Laptop Transcend DDR5 4800MHz 32GB", True), ("Dán  Màn hình laptop Kasr", True),
    ("Laptop HP 250R G10", False), ("Ramsung Phone", False), ("Tai nghe Sony WH-1000XM6", False),
])
def test_shared_accessory_names(name, accessory):
    from scrapers.base.accessory import is_accessory_name
    assert is_accessory_name(name) is accessory


# ---- T7: technical specifications read from the page (scrapers/base/specs.py) ----

from scrapers.base import specs as spec_reader  # noqa: E402


def _spec_map(rows):
    return {r["key"]: r["value"] for r in rows}


def test_tgdd_specs_keep_the_shop_groups_and_add_the_weight():
    rows = spec_reader.mwg_specs((FIXTURES / "specs_tgdd_laptop.html").read_text(encoding="utf-8"))
    by_key = _spec_map(rows)
    assert by_key["Công nghệ CPU"] == "AMD Ryzen 5 - 7530U" and by_key["RAM"] == "8 GB"
    assert by_key["Khối lượng máy"] == "Nặng 1.36 kg"            # from JSON-LD: the table folds it into "Kích thước"
    assert {r["group"] for r in rows} >= {"Bộ xử lý", "Màn hình", "Kích thước - Khối lượng - Pin"}
    assert len(rows) == len({(r["group"], r["key"].lower()) for r in rows})   # no repeats


def test_dmx_watch_specs_have_the_country_of_manufacture():
    by_key = _spec_map(spec_reader.mwg_specs((FIXTURES / "specs_dmx_watch.html").read_text(encoding="utf-8")))
    assert by_key["Sản xuất tại"] == "Trung Quốc" and by_key["Khối lượng"] == "Nặng 50.3g"


def test_cellphones_specs_by_group():
    rows = spec_reader.cellphones_specs((FIXTURES / "specs_cellphones_tablet.html").read_text(encoding="utf-8"))
    assert _spec_map(rows)["Trọng lượng"] == "295 g"
    assert len({r["group"] for r in rows if r["group"]}) >= 5


def test_fpt_specs_are_the_headline_values_only():
    by_key = _spec_map(spec_reader.fpt_specs((FIXTURES / "specs_fpt_watch.html").read_text(encoding="utf-8")))
    assert by_key["Kích thước mặt đồng hồ"] == "44 mm" and by_key["Công nghệ màn hình"] == "AMOLED"
    assert "Thời lượng pin" not in by_key                       # nothing selected on the page -> no row


def test_phongvu_specs_from_jsonld():
    by_key = _spec_map(spec_reader.phongvu_specs((FIXTURES / "specs_phongvu_laptop.html").read_text(encoding="utf-8")))
    assert by_key["Khối lượng"] == "1.39 kg" and by_key["Part-number"] == "83RQ00D6VN"


def test_spec_values_are_plain_text():
    assert spec_reader.clean("1 x HDMI 1.4b<br> 1 x D-Sub &amp; VGA ") == "1 x HDMI 1.4b; 1 x D-Sub & VGA"
    assert spec_reader.clean(["AMOLED", "", None]) == "AMOLED"
    assert spec_reader._rows([(None, "RAM", ""), (None, "", "8 GB"), ("G", "RAM", "8 GB"), ("G", "ram", "16 GB")]) == \
        [{"group": "G", "key": "RAM", "value": "8 GB"}]


def test_page_without_specs_gives_an_empty_list():
    assert spec_reader.mwg_specs("<html></html>") == [] and spec_reader.fpt_specs("") == []


def test_spiders_send_specs_with_the_item():
    html = (FIXTURES / "specs_tgdd_laptop.html").read_text(encoding="utf-8")
    response = HtmlResponse(url="https://www.thegioididong.com/laptop/hp-245-g10-r5-b8pf9at", body=html.encode(), encoding="utf-8")
    item = TGDDSpider().parse_product(response, listing_data={"name": "HP 245 G10", "final_price": "10990000", "category": "Laptop"})
    assert _spec_map(item["specs"])["RAM"] == "8 GB"


import types  # noqa: E402

# --- FPT full spec table from the attribute API (T7). fpt_attribute_watch.json is the API's real answer
# for https://fptshop.com.vn/smartwatch/amazfit-cheetah-square (sku 00911654), fetched 08/12/2026.
FPT_WATCH_PAGE = "https://fptshop.com.vn/smartwatch/amazfit-cheetah-square"


def _fpt_attr():
    import json as _json
    return _json.loads((FIXTURES / "fpt_attribute_watch.json").read_text(encoding="utf-8"))


def test_fpt_attribute_rows_take_every_value_shape():
    rows = spec_reader.fpt_attribute_specs(_fpt_attr())
    by_key = {r["key"]: r for r in rows}
    assert by_key["Trọng lượng sản phẩm"]["value"] == "37 g"                    # [{displayValue, value}]
    assert by_key["Kích thước màn hình"]["value"] == "1.75 inch"                # {displayValue, value}
    assert by_key["Xuất xứ"]["value"] == "Trung Quốc"                           # ["..."]
    assert by_key["Hệ điều hành tương thích"]["value"] == "Android, iOS"        # list joined
    assert by_key["Thời gian bảo hành theo chính sách hãng"]["value"] == "12 tháng"   # number + unit
    assert by_key["Công nghệ màn hình"] == {"group": "Màn hình", "key": "Công nghệ màn hình", "value": "AMOLED"}
    assert by_key["Trọng lượng sản phẩm"]["group"] == "Thiết kế & Trọng lượng"


def test_fpt_attribute_rows_skip_empty_values():
    keys = {r["key"] for r in spec_reader.fpt_attribute_specs(_fpt_attr())}
    for empty in ("CPU", "Dung lượng (ROM)", "Dung lượng pin", "Hướng dẫn bảo quản", "Wifi"):
        assert empty not in keys
    assert len(keys) == 20          # 39 attributes in the answer, 19 of them without a value
    assert spec_reader.fpt_attribute_specs({}) == [] and spec_reader.fpt_attribute_specs(None) == []


def test_fpt_attribute_url_uses_the_page_path_and_its_sku():
    page = (FIXTURES / "specs_fpt_watch.html").read_text(encoding="utf-8")
    assert spec_reader.fpt_sku(page) == "00911654"
    assert spec_reader.fpt_attribute_url(FPT_WATCH_PAGE, "00911654") == (
        "https://papi.fptshop.com.vn/gw/v1/public/bff-before-order/product/attribute"
        "?slug=smartwatch%2Famazfit-cheetah-square%3Fsku%3D00911654")
    # no sku on the page: the API answers for the default variant
    assert spec_reader.fpt_attribute_url(FPT_WATCH_PAGE, None).endswith("?slug=smartwatch%2Famazfit-cheetah-square")
    assert spec_reader.fpt_sku("<html></html>") is None


def _watch_request():
    page = (FIXTURES / "specs_fpt_watch.html").read_text(encoding="utf-8")
    response = HtmlResponse(url=FPT_WATCH_PAGE, body=page.encode(), encoding="utf-8", request=Request(FPT_WATCH_PAGE))
    return fpt.FptShopSpider().parse_product(response, api_item=API_ITEM, category="Đồng hồ thông minh")


def test_fpt_product_asks_the_attribute_api_with_the_browser_headers():
    request = _watch_request()
    assert request.url.startswith(spec_reader.FPT_ATTRIBUTE_API) and "sku%3D00911654" in request.url
    assert request.headers.get("order-channel") == b"1"
    assert request.headers.get("Referer") == b"https://fptshop.com.vn/"


def test_fpt_item_gets_the_full_table_plus_the_page_headline_rows():
    request = _watch_request()
    body = (FIXTURES / "fpt_attribute_watch.json").read_bytes()
    from scrapy.http import TextResponse
    answer = TextResponse(url=request.url, body=body, encoding="utf-8", request=request)
    item = request.callback(answer, **request.cb_kwargs)
    keys = [r["key"] for r in item["specs"]]
    assert "Trọng lượng sản phẩm" in keys and "Xuất xứ" in keys
    assert len(keys) > 20                                   # API table + page rows it does not name
    assert "Kích thước mặt đồng hồ" in keys                 # a headline row only the page has


def test_fpt_item_keeps_the_page_rows_when_the_api_fails():
    request = _watch_request()
    page_rows = list(request.cb_kwargs["item"]["specs"])
    failure = types.SimpleNamespace(request=request, value="HTTP 503")
    item = request.errback(failure)
    assert item["specs"] == page_rows and len(page_rows) >= 2
    from scrapy.http import TextResponse
    item = request.callback(TextResponse(url=request.url, body=b"not json", encoding="utf-8", request=request),
                            **request.cb_kwargs)
    assert item["specs"] == page_rows
