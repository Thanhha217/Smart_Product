"""API tests with db-search and the model replaced by fakes (no network, no key)."""
import pytest
from fastapi.testclient import TestClient

import data_client
import main
import pages
from assistant_llm import heuristic_plan
from fixtures import BY_ID, LAPTOPS, STATS


@pytest.fixture(autouse=True)
def fake_backend(monkeypatch):
    import requests

    def no_structured_search(message):
        # these tests cover the free-text path (db-search /search unreachable); test_retrieve.py covers the other
        raise requests.ConnectionError("no /search in these tests")
    monkeypatch.setattr(data_client, "understand", no_structured_search)
    monkeypatch.setattr(data_client, "search", lambda q, limit=32: list(LAPTOPS))
    monkeypatch.setattr(data_client, "product", lambda pid: BY_ID.get(str(pid)))
    monkeypatch.setattr(data_client, "stats", lambda cat, pid=None: dict(STATS) if cat == "laptop" else None)
    monkeypatch.setattr(data_client, "related", lambda pid, limit=6: {
        "product_id": pid, "category": "laptop", "items": [BY_ID["3"], BY_ID["1"]], "greener_alternative": BY_ID["3"]})
    import assistant_llm
    monkeypatch.setattr(assistant_llm, "plan_request", lambda msg: (heuristic_plan(msg), "rule-based"))

    def no_model(*a, **k):
        raise RuntimeError("no model in tests")
    monkeypatch.setattr(assistant_llm, "compose_page", no_model)
    yield


client = TestClient(main.app)


def test_rule_based_page_when_model_unavailable():
    r = client.post("/api/assistant", json={"message": "laptop dưới 20 triệu ít CO2", "lang": "vi"})
    assert r.status_code == 200
    body = r.json()
    page = body["page"]
    assert body["url"] == f"/assistant/{body['id']}"
    assert "llm_unavailable" in page["warnings"]
    assert page["meta"]["model"] == "rule-based"
    # budget 20 M removes the 35 M gaming laptop; greenest first -> MacBook (135 kg)
    assert "5" not in page["products"] or page["sections"][0]["product_ids"][0] != "5"
    rec = next(s for s in page["sections"] if s["type"] == "recommendations")
    assert rec["product_ids"][0] == "2"
    assert "135" in page["summary"]
    types = [s["type"] for s in page["sections"]]
    assert types[0] == "recommendations" and types[-1] == "sources"
    assert {"formula", "lifecycle", "chart", "category_stats", "savings"} <= set(types)
    # same number as the product row (YC-5)
    assert page["products"]["2"]["co2e_kg"] == LAPTOPS[1]["product"]["co2e_kg"]
    again = client.get(f"/api/assistant/{body['id']}")
    assert again.status_code == 200 and again.json()["page"]["summary"] == page["summary"]


def test_model_layout_numbers_are_checked(monkeypatch):
    import assistant_llm

    def fake_compose(message, lang, candidates, stats, savings, placeholders, request=None):
        assert "p1.co2e_kg" in placeholders
        return {"summary": "Nên chọn {{p1.name}} vì chỉ {{p1.co2e_kg}} kg. Nó rẻ hơn 2 triệu.",
                "focus_ref": "p1", "recommended_refs": ["p1", "p3", "p99"],
                "section_order": ["recommendations", "chart", "why_low_co2", "sources"], "charts": ["lifecycle_stack"],
                "why_bullets": ["Ít hơn {{stats.median_kg}} kg trung vị.", "Tiết kiệm 99 kg."],
                "reasons": [{"ref": "p1", "reason": "Số của hãng."}]}
    monkeypatch.setattr(assistant_llm, "compose_page", fake_compose)
    page = client.post("/api/assistant", json={"message": "laptop ít CO2"}).json()["page"]
    assert page["summary"].startswith("Nên chọn MacBook Air") and "2 triệu" not in page["summary"]
    assert page["meta"]["number_check_failures"] == 2
    assert "number_check_failed" in page["warnings"]
    rec = page["sections"][0]
    assert all(pid in page["products"] for pid in rec["product_ids"])
    chart = next(s for s in page["sections"] if s["type"] == "chart")
    assert chart["chart"] == "lifecycle_stack"


def test_follow_up_uses_parent():
    first = client.post("/api/assistant", json={"message": "laptop ít CO2"}).json()
    r = client.post("/api/assistant", json={"message": "còn loại rẻ hơn không?", "parent_id": first["id"]})
    assert r.status_code == 200 and r.json()["page"]["parent_id"] == first["id"]


def test_page_not_found_and_bad_input():
    assert client.get("/api/assistant/nope").status_code == 404
    assert client.get("/api/assistant/nope").json()["error"]["code"] == "page_not_found"
    assert client.post("/api/assistant", json={"message": ""}).status_code == 422


def test_product_co2_formula_and_lifecycle():
    r = client.get("/api/products/3/co2")
    assert r.status_code == 200
    body = r.json()
    assert body["formula"]["method"] == "category_model"
    assert body["formula"]["steps"][-1]["value_kg"] == pytest.approx(255 * (15.6 / 14) ** 0.53, abs=0.1)
    # the split comes from the median of the manufacturer reports of the category (12/2026)
    assert body["lifecycle"]["basis"] == "category_reports" and body["lifecycle"]["reports_n"] >= 5
    assert client.get("/api/products/999/co2").status_code == 404
    assert client.get("/api/products/abc/co2").status_code == 400


def test_compare_best_cells():
    body = client.get("/api/compare", params={"ids": "1,2,3"}).json()
    assert body["best"]["co2e_kg"] == "2" and body["best"]["price_vnd"] == "3"
    assert "MacBook" in body["conclusion"]
    assert client.get("/api/compare", params={"ids": "1,2,3,4,5"}).status_code == 400


def test_test_order_flow_requires_web_confirmation():
    r = client.post("/api/orders/test", json={"items": [{"product_id": "2", "quantity": 1}], "created_by": "mcp"})
    assert r.status_code == 200
    order = r.json()
    assert order["mode"] == "test" and order["status"] == "awaiting_confirmation"
    assert order["saved_co2e_kg"] == 165.0
    oid = order["id"]
    denied = client.post(f"/api/orders/test/{oid}/confirm")
    assert denied.status_code == 403
    ok = client.post(f"/api/orders/test/{oid}/confirm", headers={"X-Confirm-Source": "web-ui"})
    assert ok.status_code == 200 and ok.json()["status"] == "confirmed_test"
    assert [e["action"] for e in ok.json()["events"]] == ["created", "awaiting_confirmation", "confirmed_test"]
    assert client.post(f"/api/orders/test/{oid}/cancel").status_code == 409


def test_offset_quote_and_order_without_price_source(monkeypatch):
    """No sourced credit price in the test env: no money amount, totals unchanged, kg still recordable."""
    monkeypatch.delenv("CARBON_OFFSET_PRICE_USD_PER_T", raising=False)
    q = client.post("/api/orders/test/offset-quote", json={"items": [{"product_id": "2", "quantity": 1}]})
    body = q.json()
    assert q.status_code == 200 and body["price_reason"] == "no_price_source" and body["simulated"] is True
    assert body["available"] and body["amount_vnd"] is None
    o = client.post("/api/orders/test", json={"items": [{"product_id": "2"}], "carbon_offset": True}).json()
    assert o["carbon_offset"]["included"] and not o["carbon_offset"]["priced"]
    assert o["grand_total_vnd"] == o["total_vnd"]
    assert client.post("/api/orders/test/offset-quote", json={"items": []}).status_code == 400


def test_confirmed_offset_order_lands_in_the_registry():
    before = client.get("/api/carbon-registry").json()["entries"]
    o = client.post("/api/orders/test", json={"items": [{"product_id": "2"}], "carbon_offset": True}).json()
    assert "carbon_registry" not in o                                  # nothing recorded before confirmation
    ok = client.post(f"/api/orders/test/{o['id']}/confirm", headers={"X-Confirm-Source": "web-ui"}).json()
    reg = ok["carbon_registry"]
    assert reg["kind"] == "simulated" and reg["co2e_kg"] == o["carbon_offset"]["covered_co2e_kg"]
    listing = client.get("/api/carbon-registry").json()
    assert listing["entries"] == before + 1 and listing["verify"]["ok"] and listing["items"][0]["serial"] == reg["serial"]
    one = client.get(f"/api/carbon-registry/{reg['serial']}").json()
    assert one["order_id"] == o["id"] and one["verify"]["ok"] and one["hash"] == reg["hash"]
    assert client.get("/api/carbon-registry/SIM-VN-999999").status_code == 404


def test_cancelled_or_plain_orders_are_not_recorded():
    before = client.get("/api/carbon-registry").json()["entries"]
    a = client.post("/api/orders/test", json={"items": [{"product_id": "2"}], "carbon_offset": True}).json()
    client.post(f"/api/orders/test/{a['id']}/cancel")
    b = client.post("/api/orders/test", json={"items": [{"product_id": "2"}]}).json()
    client.post(f"/api/orders/test/{b['id']}/confirm", headers={"X-Confirm-Source": "web-ui"})
    assert client.get("/api/carbon-registry").json()["entries"] == before


def test_offset_quote_with_sourced_numbers(monkeypatch):
    for k, v in {"CARBON_OFFSET_PRICE_USD_PER_T": "10", "CARBON_OFFSET_PRICE_SOURCE": "https://example.org/p",
                 "CARBON_OFFSET_PRICE_ACCESSED": "2026-12-13", "CARBON_OFFSET_FX_VND_PER_USD": "25000",
                 "CARBON_OFFSET_FX_SOURCE": "https://example.org/fx", "CARBON_OFFSET_FX_DATE": "2026-12-13"}.items():
        monkeypatch.setenv(k, v)
    order = client.post("/api/orders/test", json={"items": [{"product_id": "2"}], "carbon_offset": True}).json()
    off = order["carbon_offset"]
    assert off["included"] and off["amount_vnd"] == round(order["total_co2e_kg"] / 1000 * 10 * 25000)
    assert order["grand_total_vnd"] == order["total_vnd"] + off["amount_vnd"]


def test_order_validation():
    assert client.post("/api/orders/test", json={"items": [], "created_by": "user"}).status_code == 400
    assert client.post("/api/orders/test", json={"items": [{"product_id": "999"}]}).status_code == 404
    assert client.post("/api/orders/test", json={"items": [{"product_id": "2", "quantity": 50}]}).status_code == 400
    assert client.post("/api/orders/test", json={"items": [{"product_id": "2"}], "created_by": "hacker"}).status_code == 400


def test_checkout_mode_must_be_test(monkeypatch):
    import orders
    monkeypatch.setattr(orders, "CHECKOUT_MODE", "live")
    with pytest.raises(RuntimeError):
        orders.require_test_mode()


def test_method_summary():
    body = client.get("/api/method").json()
    assert body["chain"][0]["method"] == "manufacturer" and body["url"] == "/method"


def test_order_co2_total_only_adds_whole_life_figures(monkeypatch):
    import orders
    from store import MemoryStore
    cards = {"1": {"name": "A", "price_vnd": 100, "co2e_kg": 50.0, "category": "laptop", "co2e_source": "manufacturer"},
             "2": {"name": "B", "price_vnd": 100, "co2e_kg": 2.0, "category": "laptop", "co2e_source": "eeio_price"},
             "3": {"name": "C", "price_vnd": 100, "co2e_kg": None, "category": "laptop", "co2e_source": None}}
    o = orders.create_order(MemoryStore(), [{"product_id": k, "quantity": 1} for k in cards], "user",
                            lambda pid: cards.get(pid), lambda cat: 80.0)
    assert o["total_co2e_kg"] == 50.0 and o["co2_other_scope_items"] == 1 and o["co2_missing_items"] == 1
    assert o["saved_co2e_kg"] == 30.0


def test_order_rejects_products_without_price():
    import orders
    from store import MemoryStore
    import pytest as _pytest
    with _pytest.raises(orders.OrderError) as err:
        orders.create_order(MemoryStore(), [{"product_id": "9", "quantity": 1}], "mcp",
                            lambda pid: {"name": "X", "price_vnd": None, "co2e_kg": 1.0}, lambda cat: None)
    assert err.value.code == "missing_price" and err.value.status == 409


def test_compare_row_keeps_a_missing_rating_empty():
    """A product the shop shows no rating for stays empty, not 0 stars (rule 1)."""
    rated, _, _, _ = main._row(LAPTOPS[0], "laptops", (6, 12))
    unrated_item = {**LAPTOPS[0], "product": {**LAPTOPS[0]["product"], "product_rating": None, "review_count": 0}}
    unrated, _, _, _ = main._row(unrated_item, "laptops", (6, 12))
    assert rated["rating"] == 4.5 and unrated["rating"] is None


def test_sim_exchange_through_the_api():
    seller, buyer = "api-seller-0001", "api-buyer-00001"
    o = client.post("/api/orders/test", json={"items": [{"product_id": "2"}], "carbon_offset": True}).json()
    ok = client.post(f"/api/orders/test/{o['id']}/confirm",
                     headers={"X-Confirm-Source": "web-ui", "X-Sim-Trader": seller}).json()
    assert ok["carbon_registry"]["type"] == "issue"
    kg = o["carbon_offset"]["covered_co2e_kg"]
    assert client.get("/api/sim-exchange/wallet", headers={"X-Sim-Trader": seller}).json()["balance_kg"] == kg
    assert client.get("/api/sim-exchange/wallet").status_code == 400
    sell = client.post("/api/sim-exchange/orders", json={"side": "sell", "amount_kg": 1, "price_vnd_per_kg": 700},
                       headers={"X-Sim-Trader": seller})
    assert sell.status_code == 200 and sell.json()["order"]["status"] == "open"
    buy = client.post("/api/sim-exchange/orders", json={"side": "buy", "amount_kg": 1, "price_vnd_per_kg": 800},
                      headers={"X-Sim-Trader": buyer}).json()
    assert buy["trades"][0]["price_vnd_per_kg"] == 700
    assert client.post("/api/sim-exchange/retire", json={"amount_kg": 1, "order_id": "x"},
                       headers={"X-Sim-Trader": buyer}).status_code == 200
    assert client.post("/api/sim-exchange/retire", json={"amount_kg": 1},
                       headers={"X-Sim-Trader": buyer}).status_code == 409
    book = client.get("/api/sim-exchange/book").json()
    assert book["simulated"] and book["last_price_vnd_per_kg"] == 700
    assert seller not in str(client.get("/api/carbon-registry?limit=200").json())


def test_phone_wallet_receives_offset_units_and_shows_them_without_sign_in():
    o = client.post("/api/orders/test", json={"items": [{"product_id": "2"}], "carbon_offset": True}).json()
    ok = client.post(f"/api/orders/test/{o['id']}/confirm",
                     headers={"X-Confirm-Source": "web-ui", "X-Sim-Trader": "browser-0000001", "X-Sim-Phone": "0901 234 567"}).json()
    kg = o["carbon_offset"]["covered_co2e_kg"]
    assert ok["carbon_registry"]["type"] == "issue"
    w = client.post("/api/sim-wallet/lookup", json={"phone": "+84901234567"}).json()
    assert w["balance_kg"] == kg and w["phone_masked"] == "0901***567" and w["mode"] == "test" and w["simulated"]
    assert "901234567" not in str(w).replace("0901***567", "")
    assert client.get("/api/sim-exchange/wallet", headers={"X-Sim-Trader": "browser-0000001"}).json()["balance_kg"] == 0
    assert client.post("/api/sim-wallet/lookup", json={"phone": "0911111111"}).json()["balance_kg"] == 0
    bad = client.post("/api/sim-wallet/lookup", json={"phone": "123"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_phone"
    assert client.get("/api/sim-exchange/wallet", headers={"X-Sim-Phone": "abc"}).status_code == 400
