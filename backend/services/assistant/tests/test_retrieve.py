"""The page's candidates come from db-search's structured search (category, brand, budget) ranked by the
request; fakes stand in for db-search (no network, no model)."""
import pytest
from fastapi.testclient import TestClient

import data_client
import main
from assistant_llm import heuristic_plan
from fixtures import STATS, item

PHONES = [
    item(11, "Điện thoại Samsung Galaxy A17 5G 8GB/128GB", 7_200_000, 22.8, category="smartphone"),
    item(12, "Điện thoại Xiaomi Redmi Note 15 128GB", 5_490_000, 62.8, category="smartphone"),
    item(13, "Điện thoại iPhone 16 128GB", 24_990_000, 56.0, source="manufacturer", category="smartphone"),
    item(14, "Điện thoại Samsung Galaxy S25 5G 12GB/256GB", 19_180_000, 48.0, category="smartphone"),
    item(15, "Điện thoại Samsung Galaxy A17 5G 8GB/128GB", 7_500_000, 22.8, category="smartphone"),  # 2nd shop
]
LAPTOPS = [
    item(21, "Laptop Acer Aspire Lite 14", 17_990_000, 260.4),
    item(22, "Laptop Acer Gaming Nitro V", 25_990_000, 280.0),
    item(23, "Laptop Lenovo LOQ 15", 31_990_000, 300.0),
]
for i in PHONES + LAPTOPS:
    i["product"]["display_name"] = i["product"]["name"].replace("Điện thoại ", "").replace("Laptop ", "")
BY_ID = {str(i["product"]["id"]): i for i in PHONES + LAPTOPS}
SPECS = {"11": {"normalized": {"battery_mah": {"value": 5000}, "ram_gb": {"value": 8}}, "specs": []},
         "12": {"normalized": {"battery_mah": {"value": 6000}}, "specs": []},
         "13": {"normalized": {"ram_gb": {"value": 8}}, "specs": [{"key": "Dung lượng pin", "value": "22 giờ"}]}}
SLUG = {"smartphone": "smartphones", "laptop": "laptops"}


def search_card(i):
    p = i["product"]
    return {"product_id": str(p["id"]), "name": p["name"], "price_vnd": p["final_price"], "co2e_kg": p["co2e_kg"],
            "category": SLUG[p["co2e_category"]]}


def fake_understand(message):
    low = message.lower()
    out = {"category": None, "brand": None, "min_price": None, "max_price": None, "eco": "co2" in low, "terms": [],
           "unsupported": None}
    if "máy lạnh" in low:
        out["unsupported"] = "air_conditioners"
    elif "laptop" in low:
        out["category"] = "laptops"
    elif "điện thoại" in low or "phone" in low or "iphone" in low:
        out["category"] = "smartphones"
    if "20 triệu" in low or "20 million" in low:
        out["max_price"] = 20_000_000
    if "8 triệu" in low:
        out["max_price"] = 8_000_000
    return out


calls = []


def fake_browse(category=None, brand=None, min_price=None, max_price=None, q=None, sort="co2_asc", max_items=192):
    calls.append({"category": category, "max_price": max_price, "q": q})
    pool = [search_card(i) for i in PHONES + LAPTOPS]
    if q:
        words = q.lower().split()
        return [c for c in pool if all(w in c["name"].lower() for w in words)]
    return [c for c in pool if (not category or c["category"] == category)
            and (max_price is None or c["price_vnd"] <= max_price)]


@pytest.fixture(autouse=True)
def fake_backend(monkeypatch):
    calls.clear()
    monkeypatch.setattr(data_client, "understand", fake_understand)
    monkeypatch.setattr(data_client, "browse", fake_browse)
    monkeypatch.setattr(data_client, "products", lambda ids: [BY_ID[i] for i in ids])
    monkeypatch.setattr(data_client, "specs_many", lambda ids, workers=8: {i: SPECS[i] for i in ids if i in SPECS})
    monkeypatch.setattr(data_client, "search", lambda q, limit=32: pytest.fail("free-text search must not be used"))
    monkeypatch.setattr(data_client, "stats", lambda cat, pid=None: dict(STATS, category=cat))
    monkeypatch.setattr(data_client, "related", lambda pid, limit=6: {
        "product_id": pid, "items": [BY_ID["13"], BY_ID["12"]], "greener_alternative": BY_ID["13"]})
    import assistant_llm
    monkeypatch.setattr(assistant_llm, "plan_request", lambda msg: (heuristic_plan(msg), "rule-based"))

    def no_model(*a, **k):
        raise RuntimeError("no model in tests")
    monkeypatch.setattr(assistant_llm, "compose_page", no_model)
    yield


client = TestClient(main.app)


def ask(message, lang="vi", parent_id=None):
    r = client.post("/api/assistant", json={"message": message, "lang": lang, "parent_id": parent_id})
    assert r.status_code == 200
    return r.json()["page"]


def recommended(page):
    return next((s for s in page["sections"] if s["type"] == "recommendations"), {}).get("product_ids", [])


def test_products_stay_in_the_asked_category_and_budget():
    page = ask("điện thoại ít CO2 dưới 8 triệu")
    assert calls[0] == {"category": "smartphones", "max_price": 8_000_000, "q": None}
    assert recommended(page) == ["11", "12"]          # same model from a second shop shown once
    assert all(p["category"] == "smartphone" for p in page["products"].values() if p["product_id"] in recommended(page))
    assert page["plan"]["category_slug"] == "smartphones" and page["plan"]["retrieval"] == "structured"
    # the related strip keeps the budget too (iPhone 16 at 24.99 M is left out)
    related = next((s for s in page["sections"] if s["type"] == "related"), None)
    assert related is None or all(c["price_vnd"] <= 8_000_000 for c in related["items"])


def test_battery_need_uses_the_spec_table_and_says_so():
    page = ask("điện thoại pin trâu dưới 8 triệu")
    assert recommended(page)[0] == "12"                # 6000 mAh before 5000 mAh
    reasons = next(s for s in page["sections"] if s["type"] == "recommendations")["reasons"]
    assert "6.000 mAh" in reasons["12"] and "5.000 mAh" in reasons["11"]
    assert page["plan"]["needs"] == ["battery"]
    assert page["meta"]["number_check_failures"] == 0


def test_nothing_within_budget_shows_the_cheapest_matches_and_says_so():
    page = ask("laptop gaming dưới 20 triệu")
    assert recommended(page) == ["22", "23"]            # gaming only, cheapest first, both over budget
    assert page["plan"]["relaxed"] == ["budget"] and "over_budget_alternatives" in page["warnings"]
    assert page["summary"].startswith("Không có laptop nào khớp yêu cầu với giá đến 20.000.000 đ")


def test_unsupported_category_gets_no_product():
    page = ask("máy lạnh 1 HP tiết kiệm điện")
    assert page["products"] == {} and page["plan"]["unsupported"] == "air_conditioners"
    assert "unsupported_category" in page["warnings"]
    assert "máy lạnh" in page["summary"] and "tai nghe" in page["summary"]


def test_compare_looks_up_each_named_product():
    page = ask("so sánh iPhone 16 và Samsung Galaxy S25 về CO2")
    assert recommended(page) == ["14", "13"] and page["plan"]["retrieval"] == "compare"   # 48 kg before 56 kg
    assert page["summary"].startswith("Gợi ý Điện thoại Samsung Galaxy S25")
    missing = ask("so sánh MacBook Air M3 và iPhone 16 về CO2")
    assert recommended(missing) == ["13"] and missing["plan"]["compare_missing"] == ["macbook air m3"]
    assert "compare_product_not_found" in missing["warnings"] and "“macbook air m3”" in missing["summary"]


def test_english_question_gets_an_english_page_with_short_names():
    page = ask("Which phone has the best battery under 8 million?".replace("8 million", "20 million"), lang="vi")
    assert page["lang"] == "en"
    assert page["summary"].startswith("We suggest Xiaomi Redmi Note 15 128GB")   # display name, no "Điện thoại"


def test_cheaper_follow_up_stays_below_the_previous_choice():
    first = ask("điện thoại ít CO2")
    assert recommended(first) == ["11", "14", "13"]
    cheaper = ask("rẻ hơn nữa", parent_id=first["id"])
    assert recommended(cheaper) == ["12"]               # below 7.2 M, the cheapest product of the first page
    assert cheaper["plan"]["needs"] == ["cheaper"]
    gaming = ask("laptop gaming ít CO2")
    none = ask("rẻ hơn nữa", parent_id=gaming["id"])  # no gaming laptop below 25.99 M: said, not swapped
    assert none["products"] == {} and none["summary"].startswith("Không tìm thấy laptop nào khớp")


def test_model_gets_spec_placeholders(monkeypatch):
    import assistant_llm
    seen = {}

    def fake_compose(message, lang, candidates, stats, savings, placeholders, request=None):
        seen.update(placeholders=placeholders, candidates=candidates)
        return {"summary": "{{p1.name}} có pin {{p1.battery_mah}} mAh.", "focus_ref": "p1", "recommended_refs": ["p1"],
                "section_order": ["recommendations", "sources"], "charts": [], "why_bullets": [], "reasons": []}
    monkeypatch.setattr(assistant_llm, "compose_page", fake_compose)
    page = ask("điện thoại pin trâu dưới 8 triệu")
    assert seen["placeholders"]["p1.battery_mah"] == "6.000"
    assert seen["candidates"][0]["specs"] == {"battery_mah": 6000.0}
    assert page["summary"] == "Điện thoại Xiaomi Redmi Note 15 128GB có pin 6.000 mAh."
