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
    item = fpt.FptShopSpider().parse_product(response, api_item=API_ITEM, category="Laptop")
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
