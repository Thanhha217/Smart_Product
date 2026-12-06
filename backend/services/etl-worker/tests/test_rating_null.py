"""A product the shop shows no rating for is stored as NULL, never as 0 stars (rule 1)."""
from data.process.data_parser import count_or_none, parse_product_data, rating_or_none

BASE = {"name": "Laptop HP 245 G10", "url": "https://www.thegioididong.com/laptop/hp-245-g10",
        "platform": "Thế Giới Di Động", "seller": "Thế Giới Di Động", "category": "Laptop",
        "final_price": 18990000, "original_price": 18990000, "scraped_at": 1.0}


def test_missing_rating_and_count_are_null():
    product = parse_product_data(dict(BASE))["product"]
    assert product.product_rating is None and product.review_count is None


def test_old_unknown_markers_become_null():
    assert rating_or_none(-1) is None and rating_or_none("-2") is None and rating_or_none(1.4) is None
    assert count_or_none(-2) is None and count_or_none("abc") is None


def test_real_rating_and_zero_count_are_kept():
    product = parse_product_data(dict(BASE, product_rating=0.98, review_count=8213))["product"]
    assert product.product_rating == 0.98 and product.review_count == 8213
    assert parse_product_data(dict(BASE, review_count=0))["product"].review_count == 0
