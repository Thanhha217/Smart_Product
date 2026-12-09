"""Price words of a question (Vietnamese / English) -> around / max / min / range / order (price_intent.py)."""
import pytest

from assistant_llm import heuristic_plan
from price_intent import closeness, parse_price

M = 1_000_000

CASES = [
    # (question, kind, min, max, target, order)
    ("ta muốn mua laptop tầm 50 triệu", "around", None, None, 50 * M, None),
    ("điện thoại khoảng 10 triệu", "around", None, None, 10 * M, None),
    ("đồng hồ thông minh cỡ 5 triệu", "around", None, None, 5 * M, None),
    ("dien thoai tam 10 trieu", "around", None, None, 10 * M, None),
    ("điện thoại tầm 7tr", "around", None, None, 7 * M, None),
    ("laptop chừng 20 củ", "around", None, None, 20 * M, None),
    ("tầm 1,5 triệu tai nghe", "around", None, None, 1.5 * M, None),
    ("tai nghe 500k", "around", None, None, 500_000, None),
    ("laptop 50 triệu", "around", None, None, 50 * M, None),
    ("laptop 15.000.000đ", "around", None, None, 15 * M, None),
    ("I want a laptop around 50 million VND", "around", None, None, 50 * M, None),
    ("a phone for about 10 million dong", "around", None, None, 10 * M, None),
    ("tablet roughly 10m", "around", None, None, 10 * M, None),
    ("tai nghe dưới 2 triệu", "max", None, 2 * M, None, None),
    ("máy tính bảng không quá 8 triệu", "max", None, 8 * M, None, None),
    ("laptop 20 triệu trở xuống", "max", None, 20 * M, None, None),
    ("ngân sách 30 triệu", "max", None, 30 * M, None, None),
    ("headphones under 2 million", "max", None, 2 * M, None, None),
    ("phone up to 5 million VND", "max", None, 5 * M, None, None),
    ("máy tính bảng trên 20 triệu", "min", 20 * M, None, None, None),
    ("iphone 15 triệu trở lên", "min", 15 * M, None, None, None),
    ("smartwatch over 10 million VND", "min", 10 * M, None, None, None),
    ("laptop at least 30 million", "min", 30 * M, None, None, None),
    ("màn hình từ 5 đến 8 triệu", "range", 5 * M, 8 * M, None, None),
    ("điện thoại 15-20 triệu", "range", 15 * M, 20 * M, None, None),
    ("laptop 25–30tr", "range", 25 * M, 30 * M, None, None),
    ("monitor between 5 and 8 million VND", "range", 5 * M, 8 * M, None, None),
    ("from 10 to 15 million", "range", 10 * M, 15 * M, None, None),
    ("laptop cao cấp nhất", None, None, None, None, "price_desc"),
    ("the most expensive laptop", None, None, None, None, "price_desc"),
    ("tai nghe rẻ nhất", None, None, None, None, "price_asc"),
    ("cheapest phone under 5 million", "max", None, 5 * M, None, "price_asc"),
    ("laptop cao cấp dưới 30 triệu", "max", None, 30 * M, None, "price_desc"),
]


@pytest.mark.parametrize("question,kind,lo,hi,target,order", CASES)
def test_price_phrasings(question, kind, lo, hi, target, order):
    p = parse_price(question)
    assert (p.kind, p.min_vnd, p.max_vnd, p.target_vnd, p.order) == (kind, lo, hi, target, order)


@pytest.mark.parametrize("question", ["màn hình 4k", "màn hình 27 inch", "laptop 16GB RAM", "Galaxy A17 5G 8GB/128GB",
                                      "iphone 16 2024", "so sánh iPhone 16 và Samsung Galaxy S25", "laptop ít CO2"])
def test_numbers_that_are_not_prices(question):
    assert not parse_price(question).found()


def test_follow_up_price_wins_over_the_parent():
    p = parse_price("laptop tầm 20 triệu — rẻ hơn, dưới 15 triệu")
    assert (p.kind, p.max_vnd) == ("max", 15 * M)
    keep = parse_price("laptop tầm 20 triệu — cho học sinh")      # the follow-up names no price: the parent's holds
    assert (keep.kind, keep.target_vnd) == ("around", 20 * M)


def test_band_and_closeness_steps():
    p = parse_price("laptop tầm 50 triệu")
    assert p.band(0.20) == (40 * M, 60 * M)
    assert [closeness(x, 50 * M) for x in (50 * M, 52 * M, 47.4 * M, 44.99 * M, 60 * M)] == [0, 0, 1, 2, 4]


def test_rule_based_plan_reads_around_as_a_price_point_not_a_ceiling():
    plan = heuristic_plan("ta muốn mua laptop tầm 50 triệu")
    assert (plan.category_slug, plan.price_target_vnd, plan.budget_max_vnd, plan.min_price_vnd) == ("laptops", 50 * M, None, None)
    over = heuristic_plan("máy tính bảng trên 20 triệu")       # was read as "at most 20 million" before
    assert (over.min_price_vnd, over.budget_max_vnd) == (20 * M, None)
    assert heuristic_plan("laptop cao cấp nhất").price_order == "price_desc"
