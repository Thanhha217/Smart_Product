"""Simulated exchange: supply only from confirmed offset orders, price-time matching, chain kept."""
import pytest

import carbon_registry
import orders
import sim_exchange as x
from store import MemoryStore

A, B, C = "secret-aaaaaaaa", "secret-bbbbbbbb", "secret-cccccccc"
CARD = {"name": "Laptop", "price_vnd": 1000, "co2e_kg": 100.0, "category": "laptop", "co2e_source": "manufacturer"}


def _funded(store, secret, kg_each=100.0, n=1):
    """Fund a wallet the only way the exchange allows: confirm a test order with the offset."""
    for _ in range(n):
        o = orders.create_order(store, [{"product_id": "1", "quantity": 1}], "user",
                                lambda pid: {**CARD, "co2e_kg": kg_each}, lambda c: None, with_carbon_offset=True)
        orders.confirm_order(store, o["id"], "web-ui", secret)


def test_confirming_an_offset_order_issues_units_to_the_confirming_wallet():
    s = MemoryStore()
    _funded(s, A, 96.84)
    w = x.wallet(s, A)
    assert w["balance_kg"] == 96.84 and w["available_kg"] == 96.84
    e = s.registry_entries()[-1]
    assert e["type"] == "issue" and e["to"] == x.wallet_id(A) and A not in str(e)      # secret never stored
    assert x.wallet(s, B)["balance_kg"] == 0


def test_no_units_without_an_offset_order():
    s = MemoryStore()
    with pytest.raises(x.ExchangeError) as err:
        x.place_order(s, A, "sell", 1, 1000)
    assert err.value.code == "insufficient_units"


def test_matching_price_then_time_at_resting_price():
    s = MemoryStore()
    _funded(s, A, 100.0)
    _funded(s, B, 100.0)
    x.place_order(s, A, "sell", 30, 900)
    x.place_order(s, B, "sell", 30, 800)              # cheaper: fills first
    r = x.place_order(s, C, "buy", 50, 1000)
    assert [(t["from"], t["co2e_kg"], t["price_vnd_per_kg"]) for t in r["trades"]] == [
        (x.wallet_id(B), 30.0, 800), (x.wallet_id(A), 20.0, 900)]
    assert r["order"]["status"] == "filled"
    assert x.wallet(s, C)["balance_kg"] == 50.0
    assert x.wallet(s, A)["balance_kg"] == 80.0 and x.wallet(s, A)["reserved_kg"] == 10.0
    assert x.book(s)["asks"] == [{"price_vnd_per_kg": 900, "amount_kg": 10.0, "cum_kg": 10.0}]
    assert x.book(s)["last_price_vnd_per_kg"] == 900
    assert carbon_registry.verify(s.registry_entries())["ok"]


def test_no_match_when_prices_do_not_cross_and_no_self_trade():
    s = MemoryStore()
    _funded(s, A)
    x.place_order(s, A, "sell", 10, 1000)
    assert x.place_order(s, B, "buy", 10, 999)["trades"] == []
    assert x.place_order(s, A, "buy", 10, 2000)["trades"] == []   # own sell order is skipped
    book = x.book(s)
    assert book["asks"][0]["price_vnd_per_kg"] == 1000 and book["bids"][0]["price_vnd_per_kg"] == 2000


def test_units_for_sale_are_reserved_and_released_on_cancel():
    s = MemoryStore()
    _funded(s, A, 10.0)
    o = x.place_order(s, A, "sell", 10, 500)["order"]
    with pytest.raises(x.ExchangeError):
        x.retire(s, A, 1)
    with pytest.raises(x.ExchangeError) as err:
        x.cancel_order(s, B, o["id"])
    assert err.value.status == 403
    x.cancel_order(s, A, o["id"])
    assert x.wallet(s, A)["available_kg"] == 10.0
    with pytest.raises(x.ExchangeError):
        x.cancel_order(s, A, o["id"])


def test_retire_removes_units_and_is_chained():
    s = MemoryStore()
    _funded(s, A, 50.0)
    e = x.retire(s, A, 20, for_order="order-1")
    assert e["type"] == "retire" and e["for_order"] == "order-1"
    assert x.wallet(s, A)["balance_kg"] == 30.0
    with pytest.raises(x.ExchangeError):
        x.retire(s, A, 30.001)
    summ = carbon_registry.summary(s.registry_entries())
    assert summ["issued_co2e_kg"] == 50.0 and summ["retired_co2e_kg"] == 20.0 and summ["verify"]["ok"]


def test_input_checks():
    s = MemoryStore()
    for bad in ("", None, "short", "has space inside!"):
        with pytest.raises(x.ExchangeError):
            x.wallet(s, bad)
    _funded(s, A)
    for side, amount, price in (("hold", 1, 1), ("buy", 0, 1), ("buy", -1, 1), ("buy", 1, 0), ("buy", 1, 12.5),
                                ("buy", 200_000, 1), ("buy", "abc", 1), ("buy", 1, "x")):
        with pytest.raises(x.ExchangeError):
            x.place_order(s, A, side, amount, price)


def test_grams_do_not_drift():
    s = MemoryStore()
    _funded(s, A, 0.3)
    for _ in range(3):
        x.place_order(s, A, "sell", 0.1, 10)
    x.place_order(s, B, "buy", 0.3, 10)
    assert x.wallet(s, A)["balance_kg"] == 0 and x.wallet(s, B)["balance_kg"] == 0.3


def test_old_entries_keep_their_hash():
    """An entry written before the exchange (no 'type') still verifies after the hash fields grew."""
    s = MemoryStore()
    o = {"id": "old", "carbon_offset": {"included": True, "covered_co2e_kg": 5.0},
         "items": [{"product_id": "1", "quantity": 1, "co2e_kg": 5.0, "co2e_source": "manufacturer"}]}
    s.append_registry(lambda head: carbon_registry.build_entry(o, head, "2026-12-13T00:00:00+00:00"))
    _funded(s, A)
    entries = s.registry_entries()
    assert carbon_registry.entry_type(entries[0]) == "retire_on_confirm" and carbon_registry.verify(entries)["ok"]


def test_market_has_no_figures_without_trades():
    m = x.market(MemoryStore(), "1h", now=2_000_000_000)
    assert m["last_price_vnd_per_kg"] is None and m["change_24h_pct"] is None and m["high_24h"] is None
    assert m["candles"] == [] and m["volume_24h_kg"] == 0.0 and m["trades_total"] == 0 and m["simulated"]


def test_market_ticker_and_candles_come_from_the_trades(monkeypatch):
    s = MemoryStore()
    _funded(s, A, 100.0)
    clock = {"t": ""}
    monkeypatch.setattr(x, "now_iso", lambda: clock["t"])
    for at, price in (("2026-12-12T10:00:00+00:00", 1000), ("2026-12-13T09:10:00+00:00", 1200),
                      ("2026-12-13T09:40:00+00:00", 900), ("2026-12-13T10:05:00+00:00", 1100)):
        clock["t"] = at
        x.place_order(s, A, "sell", 1, price)
        x.place_order(s, B, "buy", 1, price)
    from datetime import datetime
    now = datetime.fromisoformat("2026-12-13T10:30:00+00:00").timestamp()
    m = x.market(s, "1h", now=now)
    assert m["last_price_vnd_per_kg"] == 1100 and m["change_24h_pct"] == 10.0      # vs 1000 more than 24 h ago
    assert (m["high_24h"], m["low_24h"], m["volume_24h_kg"], m["trades_24h"]) == (1200, 900, 3.0, 3)
    assert [(c["start"][11:16], c["open"], c["high"], c["low"], c["close"], c["trades"]) for c in m["candles"]] == [
        ("10:00", 1000, 1000, 1000, 1000, 1), ("09:00", 1200, 1200, 900, 900, 2), ("10:00", 1100, 1100, 1100, 1100, 1)]
    assert len(x.market(s, "1d", now=now)["candles"]) == 2
    with pytest.raises(x.ExchangeError):
        x.market(s, "7m")


def test_book_levels_carry_a_running_total_for_depth():
    s = MemoryStore()
    _funded(s, A, 100.0)
    x.place_order(s, A, "sell", 2, 900)
    x.place_order(s, A, "sell", 3, 800)
    x.place_order(s, B, "buy", 1, 500)
    b = x.book(s)
    assert [(r["price_vnd_per_kg"], r["cum_kg"]) for r in b["asks"]] == [(800, 3.0), (900, 5.0)]
    assert b["bids"] == [{"price_vnd_per_kg": 500, "amount_kg": 1.0, "cum_kg": 1.0}]


def test_trades_record_which_side_made_the_match():
    s = MemoryStore()
    _funded(s, A, 100.0)
    x.place_order(s, A, "sell", 1, 900)
    x.place_order(s, B, "buy", 1, 900)                  # buyer comes in: taker = buy
    x.place_order(s, B, "buy", 1, 800)
    x.place_order(s, A, "sell", 1, 800)                 # seller comes in: taker = sell
    assert [t["taker_side"] for t in x.book(s)["trades"]] == ["sell", "buy"]
    assert carbon_registry.verify(s.registry_entries())["ok"]
