"""Assistant service (advisor requirement #4).

POST /assistant  {"message": "...", "lang": "vi"}

1. Claude turns the (typed or voice-transcribed) request into a search plan.
2. The existing search pipeline (db-search -> ranking system) returns candidates.
3. Our CO2 formula computes lifecycle CO2 and the CO2 / kWh / VND saved over
   6 and 12 months (or the horizons the user asked for) for every candidate.
4. Claude writes Vega-Lite chart code + the explanation from those numbers.
5. The server sanitises the chart code and injects the real data rows.
"""

from __future__ import annotations

import os
import traceback

import anthropic
import requests
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import data_client
import orders
import pages
from assistant_llm import compose, make_plan
from store import make_store
from chart_sanitizer import sanitize_spec
from green import assess_green, estimate_co2, estimate_savings, parse_specs

DB_SEARCH_URL = os.environ.get("DB_SEARCH_URL")
MAX_PRODUCTS = int(os.environ.get("ASSISTANT_MAX_PRODUCTS", "6"))

if not DB_SEARCH_URL:
    raise ValueError("DB_SEARCH_URL environment variable is not set")

orders.require_test_mode()
store = make_store()
app = FastAPI()


class AssistantRequest(BaseModel):
    message: str
    lang: str = "vi"


def _search(query: str, limit: int = 32) -> list[dict]:
    response = requests.post(f"{DB_SEARCH_URL}/query", params={"q": query, "limit": limit}, json={}, timeout=120)
    response.raise_for_status()
    return response.json().get("products", [])


def _row(item: dict, category: str, horizons: tuple[int, ...]) -> tuple[dict, list[str], str | None, str | None]:
    product = item["product"]
    specs = parse_specs(product.get("name"), product.get("co2e_explanation"))
    co2 = estimate_co2(category, specs, horizons)
    savings = estimate_savings(category, specs, horizons)
    green = assess_green(category, specs)

    row = {
        "product_id": str(product["id"]),
        "name": product["name"],
        "platform": item.get("platform_name"),
        "price_vnd": product.get("final_price"),
        "rating": round(product["product_rating"] * 5, 1) if product.get("product_rating") is not None else None,
        "review_count": product.get("review_count"),
        "annual_kwh": co2.annual_kwh,
        "kwh_source": co2.kwh_source,
        "lifecycle_co2_kg": co2.lifecycle_kg,
        "green_score": green.score,
        "is_green": green.is_green,
        "energy_label_stars": specs.energy_label_stars,
        "inverter": specs.inverter,
    }
    for h in co2.horizons:
        row[f"kwh_{h.months}m"] = h.kwh
        row[f"co2_{h.months}m_kg"] = h.total_kg
        row[f"cost_{h.months}m_vnd"] = h.cost_vnd
    for s in savings:
        row[f"co2_saved_{s.months}m_kg"] = s.co2_net_saved_kg
        row[f"kwh_saved_{s.months}m"] = s.kwh_saved
        row[f"money_saved_{s.months}m_vnd"] = s.money_saved_vnd
    return row, green.reasons_vi, product.get("product_url"), item.get("image_url")


@app.get("/")
def root():
    return {"message": "assistant up"}


@app.post("/assistant")
def assistant(req: AssistantRequest):
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Empty message")
    try:
        plan = make_plan(req.message)
        horizons = tuple(sorted(set(plan.horizons_months or [6, 12])))
        candidates = _search(plan.search_query)
        if plan.budget_max_vnd:
            candidates = [c for c in candidates if (c["product"].get("final_price") or 0) <= plan.budget_max_vnd]

        rows, extras = [], {}
        for item in candidates:
            row, green_reasons, url, image = _row(item, plan.category_slug, horizons)
            rows.append(row)
            extras[row["product_id"]] = {"green_reasons": green_reasons, "product_url": url, "image_url": image}
        # Keep the search ranking, but let clearly greener products move up within the shortlist.
        shortlist = list(enumerate(rows[: MAX_PRODUCTS * 2]))
        shortlist.sort(key=lambda pair: (not pair[1]["is_green"], pair[0]))
        rows = [row for _, row in shortlist][:MAX_PRODUCTS]
        if not rows:
            return {"plan": plan.model_dump(), "products": [], "charts": [], "table": None,
                    "explanation": "Không tìm thấy sản phẩm phù hợp." if req.lang == "vi" else "No matching product found."}

        composition = compose(req.message, plan, rows, req.lang)
        charts = []
        for chart in composition.charts:
            spec = sanitize_spec(chart.get("vega_lite_spec", ""), rows)
            if spec is not None:
                charts.append({"title": chart.get("title", ""), "spec": spec})

        columns = [c for c in composition.table_columns if c in rows[0]] or ["name", "price_vnd", "co2_saved_12m_kg"]
        return {
            "plan": plan.model_dump(),
            "products": [
                {**r, **extras[r["product_id"]], "reason": composition.product_reasons.get(r["product_id"], "")}
                for r in rows
            ],
            "charts": charts,
            "table": {"columns": columns, "rows": [[r.get(c) for c in columns] for r in rows]},
            "explanation": composition.explanation,
        }
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="Search service unavailable")
    except anthropic.APIError as error:
        traceback.print_exc()
        raise HTTPException(status_code=502, detail=f"LLM error: {error.__class__.__name__}")



# =====================================================================================
# B1 / B3 API (docs/demo/api-contract.md); the gateway forwards /api/* here unchanged.
# =====================================================================================

def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


class PageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    lang: str = "vi"
    parent_id: str | None = None


class OrderItem(BaseModel):
    product_id: str
    quantity: int = 1


class OrderRequest(BaseModel):
    items: list[OrderItem]
    created_by: str = "user"
    note: str | None = None
    carbon_offset: bool = False


class OffsetQuoteRequest(BaseModel):
    items: list[OrderItem]


@app.post("/api/assistant")
def create_page(req: PageRequest):
    if not req.message.strip():
        return _error(400, "empty_message", "Empty message")
    # the website offers English and Vietnamese only (French removed 08/12/2026): anything else -> English.
    # The page answers in the language the question is written in when that is clear (a Vietnamese
    # question asked from the English UI gets a Vietnamese page), else in the requested one.
    import intent
    lang = intent.detect_lang(req.message, req.lang if req.lang in ("en", "vi") else "en")
    try:
        page = pages.build_page(req.message.strip(), lang, store, req.parent_id)
    except requests.RequestException:
        traceback.print_exc()
        return _error(502, "search_unavailable", "Search service unavailable")
    return {"id": page["id"], "url": page["url"], "page": page}


@app.get("/api/assistant/{page_id}")
def get_page(page_id: str):
    page = store.get_page(page_id)
    if page is None:
        return _error(404, "page_not_found", "Page not found")
    return {"id": page["id"], "url": page["url"], "page": page}


@app.get("/api/products/{product_id}/co2")
def product_co2(product_id: str):
    if not product_id.isdigit():
        return _error(400, "invalid_id", "product_id must be numeric")
    try:
        item = data_client.product(product_id)
    except requests.RequestException:
        return _error(502, "db_search_unavailable", "db-search unavailable")
    if item is None:
        return _error(404, "product_not_found", "Product not found")
    return pages.product_co2(item)


@app.get("/api/compare")
def compare(ids: str = Query(..., description="2-4 comma-separated product ids"), lang: str = "en"):
    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if not 1 <= len(id_list) <= 4 or not all(i.isdigit() for i in id_list):
        return _error(400, "invalid_ids", "Give 1 to 4 numeric product ids")
    try:
        return pages.compare(id_list, lang if lang in ("en", "vi") else "en")
    except requests.RequestException:
        return _error(502, "db_search_unavailable", "db-search unavailable")


@app.get("/api/method")
def method():
    return pages.METHOD


def _card_or_none(pid: str):
    item = data_client.product(pid)
    return data_client.card(item) if item else None


def _median(category):
    stats = data_client.stats(category)
    return stats.get("median_kg") if stats else None


@app.post("/api/orders/test")
def create_test_order(req: OrderRequest):
    try:
        return orders.create_order(store, [i.model_dump() for i in req.items], req.created_by,
                                   _card_or_none, _median, req.note, with_carbon_offset=req.carbon_offset)
    except orders.OrderError as e:
        return _error(e.status, e.code, e.message)
    except requests.RequestException:
        return _error(502, "db_search_unavailable", "db-search unavailable")


@app.get("/api/carbon-registry")
def carbon_registry_list(limit: int = 50):
    """Simulated registry: summary + chain check over every entry, newest entries first."""
    import carbon_registry
    entries = store.registry_entries()
    return {**carbon_registry.summary(entries), "items": list(reversed(entries))[:max(1, min(limit, 200))]}


@app.get("/api/carbon-registry/{serial}")
def carbon_registry_entry(serial: str):
    import carbon_registry
    entries = store.registry_entries()
    found = next((e for e in entries if e["serial"] == serial), None)
    if found is None:
        return _error(404, "registry_entry_not_found", "No such entry")
    # the entry is valid only if the whole chain up to it checks out
    check = carbon_registry.verify(entries[:found["seq"]])
    return {**found, "verify": check}


class ExchangeOrderRequest(BaseModel):
    side: str
    amount_kg: float
    price_vnd_per_kg: float


class RetireRequest(BaseModel):
    amount_kg: float
    order_id: str | None = None


def _exchange(fn):
    import sim_exchange
    try:
        return fn(sim_exchange)
    except sim_exchange.ExchangeError as e:
        return _error(e.status, e.code, e.message)


def _trader(secret: str | None, session: str | None, phone: str | None = None):
    """Signed-in account (X-Sim-Session) first, then the test-mode phone wallet (X-Sim-Phone), else
    this browser's anonymous wallet (X-Sim-Trader).  A session header that is no longer valid, or a
    phone header that is not a Vietnamese mobile number, is an error, not a silent switch to another wallet."""
    import sim_auth
    import sim_exchange
    if session:
        acct = sim_auth.account_for(store, session)
        if acct is None:
            raise sim_exchange.ExchangeError("session_expired", "Sign in again", 401)
        return sim_exchange.WalletId(acct["id"])
    if phone:
        try:
            return sim_exchange.WalletId(sim_auth.phone_wallet(store, phone)[0])
        except sim_auth.AuthError as e:
            raise sim_exchange.ExchangeError(e.code, e.message, e.status)
    return secret


class PhoneRequest(BaseModel):
    phone: str = Field(max_length=20)


class VerifyRequest(BaseModel):
    phone: str = Field(max_length=20)
    code: str = Field(max_length=10)


def _auth(fn):
    import sim_auth
    try:
        return fn(sim_auth)
    except sim_auth.AuthError as e:
        return JSONResponse(status_code=e.status, content={"error": {"code": e.code, "message": e.message, **e.extra}})


@app.post("/api/sim-auth/request-code")
def sim_auth_request(req: PhoneRequest):
    """Test mode: no SMS is sent; the code comes back in the answer and is shown on the screen."""
    return _auth(lambda a: a.request_code(store, req.phone))


@app.post("/api/sim-auth/verify")
def sim_auth_verify(req: VerifyRequest):
    return _auth(lambda a: a.verify_code(store, req.phone, req.code))


@app.get("/api/sim-auth/me")
def sim_auth_me(x_sim_session: str | None = Header(default=None)):
    import sim_auth
    acct = sim_auth.account_for(store, x_sim_session)
    if acct is None:
        return _error(401, "not_signed_in", "Not signed in")
    return {"account": acct, "mode": sim_auth.MODE}


@app.post("/api/sim-auth/logout")
def sim_auth_logout(x_sim_session: str | None = Header(default=None)):
    import sim_auth
    sim_auth.sign_out(store, x_sim_session)
    return {"ok": True}


@app.post("/api/sim-wallet/lookup")
def sim_wallet_lookup(req: PhoneRequest):
    """TEST MODE e-wallet: the simulated carbon units held by a phone number (no code, no sign-in).
    The number is not stored; the answer carries only the masked number."""
    import sim_auth
    import sim_exchange
    try:
        wid, masked = sim_auth.phone_wallet(store, req.phone)
    except sim_auth.AuthError as e:
        return _error(e.status, e.code, e.message)
    w = sim_exchange.wallet(store, sim_exchange.WalletId(wid))
    return {**w, "phone_masked": masked, "mode": sim_auth.MODE}


@app.get("/api/sim-exchange/market")
def sim_exchange_market(interval: str = "1h"):
    return _exchange(lambda x: x.market(store, interval))


@app.get("/api/sim-exchange/book")
def sim_exchange_book():
    return _exchange(lambda x: x.book(store))


@app.get("/api/sim-exchange/wallet")
def sim_exchange_wallet(x_sim_trader: str | None = Header(default=None), x_sim_session: str | None = Header(default=None),
        x_sim_phone: str | None = Header(default=None)):
    return _exchange(lambda x: x.wallet(store, _trader(x_sim_trader, x_sim_session, x_sim_phone)))


@app.post("/api/sim-exchange/orders")
def sim_exchange_place(req: ExchangeOrderRequest, x_sim_trader: str | None = Header(default=None),
                       x_sim_session: str | None = Header(default=None),
        x_sim_phone: str | None = Header(default=None)):
    return _exchange(lambda x: x.place_order(store, _trader(x_sim_trader, x_sim_session, x_sim_phone), req.side, req.amount_kg, req.price_vnd_per_kg))


@app.post("/api/sim-exchange/orders/{xorder_id}/cancel")
def sim_exchange_cancel(xorder_id: str, x_sim_trader: str | None = Header(default=None),
                        x_sim_session: str | None = Header(default=None),
        x_sim_phone: str | None = Header(default=None)):
    return _exchange(lambda x: x.cancel_order(store, _trader(x_sim_trader, x_sim_session, x_sim_phone), xorder_id))


@app.post("/api/sim-exchange/retire")
def sim_exchange_retire(req: RetireRequest, x_sim_trader: str | None = Header(default=None),
                        x_sim_session: str | None = Header(default=None),
        x_sim_phone: str | None = Header(default=None)):
    return _exchange(lambda x: x.retire(store, _trader(x_sim_trader, x_sim_session, x_sim_phone), req.amount_kg, req.order_id))


@app.post("/api/orders/test/offset-quote")
def quote_carbon_offset(req: OffsetQuoteRequest):
    """What the simulated carbon offset would add to these items (nothing is saved or charged)."""
    try:
        summary = orders.summarize([i.model_dump() for i in req.items], _card_or_none, _median)
        return orders.offset_for(summary)
    except orders.OrderError as e:
        return _error(e.status, e.code, e.message)
    except requests.RequestException:
        return _error(502, "db_search_unavailable", "db-search unavailable")


@app.get("/api/orders/test/{order_id}")
def get_test_order(order_id: str):
    try:
        return orders.get_order(store, order_id)
    except orders.OrderError as e:
        return _error(e.status, e.code, e.message)


@app.post("/api/orders/test/{order_id}/confirm")
def confirm_test_order(order_id: str, x_confirm_source: str | None = Header(default=None),
                       x_sim_trader: str | None = Header(default=None), x_sim_session: str | None = Header(default=None),
        x_sim_phone: str | None = Header(default=None)):
    import sim_exchange
    try:
        return orders.confirm_order(store, order_id, x_confirm_source, _trader(x_sim_trader, x_sim_session, x_sim_phone))
    except sim_exchange.ExchangeError as e:
        return _error(e.status, e.code, e.message)
    except orders.OrderError as e:
        return _error(e.status, e.code, e.message)


@app.post("/api/orders/test/{order_id}/cancel")
def cancel_test_order(order_id: str):
    try:
        return orders.cancel_order(store, order_id)
    except orders.OrderError as e:
        return _error(e.status, e.code, e.message)


class ExplainRequest(BaseModel):
    product_id: str
    topic: str = "co2e_total"
    question: str | None = Field(default=None, max_length=300)
    lang: str = "vi"
    scenario: dict | None = None


@app.post("/api/explain")
def explain_endpoint(req: ExplainRequest):
    """'Chọn đâu hỏi đó': explain one clicked part of a product's CO2 (docs/demo/api-explain.md)."""
    import explain_api

    if not req.product_id.isdigit():
        return _error(400, "invalid_id", "product_id must be numeric")
    try:
        item = data_client.product(req.product_id)
        if item is None:
            return _error(404, "product_not_found", "Product not found")
        co2 = pages.product_co2(item)
        category = co2["product"].get("category")
        stats = data_client.stats(category, req.product_id) if category else None
        try:
            related = data_client.related(req.product_id, 6)
        except requests.RequestException:
            related = None
    except requests.RequestException:
        return _error(502, "db_search_unavailable", "db-search unavailable")
    return explain_api.explain(co2, stats, related, req.topic, req.question, req.lang, req.scenario)


@app.get("/api/llm")
def llm_info():
    """Which LLM answers (for the system status page)."""
    import llm_provider
    return {"model": llm_provider.model_label()}
