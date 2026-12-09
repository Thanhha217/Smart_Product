"""Price requests on the page: "tầm X" is a band around X (closest first, CO2 second), widened step by step and
said on the page; max / min / range keep their bounds; "cao cấp nhất" orders by price. Fakes stand in for
db-search (no network, no model)."""
import pytest
from fastapi.testclient import TestClient

import data_client
import main
from assistant_llm import heuristic_plan
from fixtures import STATS, item

M = 1_000_000
LAPTOPS = [
    item(31, "Laptop Acer Aspire Lite 14", 11_990_000, 200.0),
    item(32, "Laptop HP 15", 15_790_000, 210.0),
    item(33, "Laptop Asus Vivobook 14", 23_690_000, 220.0),
    item(34, "Laptop Acer Nitro ProPanel", 44_990_000, 300.0),
    item(35, "Laptop Dell XPS 14", 49_990_000, 260.0),
    item(36, "Laptop MacBook Pro 14 M5", 52_990_000, 180.0, source="manufacturer"),
    item(37, "Laptop Lenovo Legion 7", 59_990_000, 320.0),
    item(38, "Laptop Asus ROG Zephyrus", 114_690_000, 400.0),
]
PHONES = [item(41, "Điện thoại Galaxy S25 Ultra", 31_990_000, 60.0, category="smartphone"),
          item(42, "Điện thoại iPhone 17 Pro Max", 46_490_000, 70.0, category="smartphone"),
          item(43, "Điện thoại Redmi 15", 4_790_000, 40.0, category="smartphone")]
ALL = LAPTOPS + PHONES
BY_ID = {str(i["product"]["id"]): i for i in ALL}
SLUG = {"laptop": "laptops", "smartphone": "smartphones"}
calls = []


def card(i):
    p = i["product"]
    return {"product_id": str(p["id"]), "name": p["name"], "price_vnd": p["final_price"], "co2e_kg": p["co2e_kg"],
            "category": SLUG[p["co2e_category"]]}


def fake_understand(message):
    low = message.lower()
    cat = "laptops" if "laptop" in low else "smartphones" if ("điện thoại" in low or "phone" in low) else None
    return {"category": cat, "brand": None, "min_price": None, "max_price": None, "eco": False, "terms": [],
            "unsupported": None}


def fake_browse(category=None, brand=None, min_price=None, max_price=None, q=None, sort="co2_asc", max_items=192):
    calls.append((category, min_price, max_price))
    pool = sorted((card(i) for i in ALL), key=lambda c: c["co2e_kg"])
    return [c for c in pool if (not category or c["category"] == category)
            and (min_price is None or c["price_vnd"] >= min_price) and (max_price is None or c["price_vnd"] <= max_price)]


@pytest.fixture(autouse=True)
def fake_backend(monkeypatch):
    calls.clear()
    monkeypatch.setattr(data_client, "understand", fake_understand)
    monkeypatch.setattr(data_client, "browse", fake_browse)
    monkeypatch.setattr(data_client, "products", lambda ids: [BY_ID[i] for i in ids if i in BY_ID])
    monkeypatch.setattr(data_client, "specs_many", lambda ids, workers=8: {})
    monkeypatch.setattr(data_client, "search", lambda q, limit=32: pytest.fail("free-text search must not be used"))
    monkeypatch.setattr(data_client, "stats", lambda cat, pid=None: dict(STATS, category=cat))
    monkeypatch.setattr(data_client, "related", lambda pid, limit=6: {"product_id": pid, "items": list(LAPTOPS),
                                                                       "greener_alternative": None})
    import assistant_llm
    monkeypatch.setattr(assistant_llm, "plan_request", lambda msg: (heuristic_plan(msg), "rule-based"))
    monkeypatch.setattr(assistant_llm, "compose_page", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no model")))


client = TestClient(main.app)


def ask(message, lang="vi", parent_id=None):
    r = client.post("/api/assistant", json={"message": message, "lang": lang, "parent_id": parent_id})
    assert r.status_code == 200
    return r.json()["page"]


def recommended(page):
    return next((s for s in page["sections"] if s["type"] == "recommendations"), {}).get("product_ids", [])


def test_around_fifty_million_is_a_band_closest_first_and_says_how_many():
    page = ask("ta muốn mua laptop tầm 50 triệu")
    assert calls[0] == ("laptops", 40 * M, 60 * M)
    # closeness steps of 5 % of 50 M (2.5 M): 49.99 M step 0, 52.99 M step 1, 44.99 M step 2 (59.99 M step 3, 4th)
    assert recommended(page) == ["35", "36", "34"]
    plan = page["plan"]
    assert plan["price_kind"] == "around" and plan["price_target_vnd"] == 50 * M
    assert plan["price_band"] == {"min_vnd": 40 * M, "max_vnd": 60 * M, "pct": 20, "widened": False, "count": 4}
    assert page["summary"].startswith("Có 4 laptop khớp yêu cầu với giá trong khoảng 40.000.000 đ – 60.000.000 đ "
                                      "(±20 % quanh 50.000.000 đ).")
    related = next((s for s in page["sections"] if s["type"] == "related"), None)
    assert related is None or all(c["price_vnd"] <= 60 * M for c in related["items"])


def test_around_in_english_gives_the_same_products():
    page = ask("I want a laptop around 50 million VND", lang="en")
    assert recommended(page) == ["35", "36", "34"]
    assert page["summary"].startswith("4 laptops matching the request cost 40,000,000 VND – 60,000,000 VND (±20% around")


def test_around_widens_the_band_and_says_so():
    page = ask("laptop tầm 30 triệu")       # nothing in 24-36 M; ±35 % = 19.5-40.5 M holds 23.69 M
    assert [c[1:] for c in calls[:2]] == [(24 * M, 36 * M), (19.5 * M, 40.5 * M)]
    assert recommended(page) == ["33"]
    assert page["plan"]["price_band"]["pct"] == 35 and page["plan"]["price_band"]["widened"] is True
    assert "đã nới khoảng giá thành ±35 %" in page["summary"]


def test_around_with_nothing_within_fifty_percent_shows_the_closest_and_says_so():
    page = ask("điện thoại tầm 100 triệu")
    assert recommended(page) == ["42", "41", "43"]          # 46.49 M, 31.99 M, 4.79 M: closest to 100 M first
    assert page["plan"]["relaxed"] == ["price"] and "outside_price_range" in page["warnings"]
    assert page["summary"].startswith("Không có điện thoại nào khớp yêu cầu với giá trong khoảng ±50 % quanh 100.000.000 đ")


def test_minimum_price_is_a_floor():
    page = ask("laptop trên 50 triệu")
    assert calls[0] == ("laptops", 50 * M, None)
    assert set(recommended(page)) <= {"36", "37", "38"} and recommended(page)[0] == "36"   # lowest CO2 above the floor


def test_range_with_nothing_inside_shows_the_closest_and_says_so():
    page = ask("laptop từ 70 đến 90 triệu")
    assert recommended(page)[:3] == ["37", "36", "35"]      # 10 M, 17 M, 20 M below the range; 114.69 M is 24.69 M above
    assert page["plan"]["relaxed"] == ["price"]
    assert "giá từ 70.000.000 đ đến 90.000.000 đ" in page["summary"]


def test_most_expensive_orders_by_price():
    page = ask("laptop cao cấp nhất")
    assert recommended(page) == ["38", "37", "36"]
    assert page["plan"]["price_order"] == "price_desc"
    assert page["summary"].startswith("Xếp theo giá, cao nhất trước.")


def test_same_step_is_ordered_by_co2():
    LAPTOPS.append(item(39, "Laptop Dell XPS 13 Plus", 50_490_000, 150.0))
    BY_ID["39"] = LAPTOPS[-1]
    ALL.append(LAPTOPS[-1])
    try:
        page = ask("laptop khoảng 50 triệu")
        assert recommended(page)[:2] == ["39", "35"]        # both within ±5 % of 50 M: 150 kg before 260 kg
    finally:
        LAPTOPS.pop(), ALL.pop(), BY_ID.pop("39")


def test_maximum_keeps_the_old_behaviour():
    page = ask("laptop dưới 20 triệu")
    assert calls[0] == ("laptops", None, 20 * M)
    assert recommended(page) == ["31", "32"] and page["plan"]["budget_max_vnd"] == 20 * M
    assert not page["plan"]["relaxed"]


def test_a_price_order_is_kept_even_when_the_model_reorders(monkeypatch):
    # gpt-4o on staging, 09/12/2026: "laptop cao cấp nhất" -> the model put the 2nd most expensive first
    import assistant_llm
    monkeypatch.setattr(assistant_llm, "compose_page", lambda *a, **k: {
        "summary": "Nên chọn {{p2.name}}.", "focus_ref": "p2", "recommended_refs": ["p2", "p3", "p1"],
        "section_order": ["recommendations"], "charts": [], "why_bullets": [], "reasons": []})
    page = ask("laptop cao cấp nhất")
    assert recommended(page) == ["38", "37", "36"]
