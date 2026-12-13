"""Simulated carbon credit exchange (sàn tín chỉ carbon mô phỏng).  TEST MODE ONLY.

* Wallets: one per browser.  The browser keeps a random secret (header ``X-Sim-Trader``); the chain
  and the book show only its public wallet id (SHA-256, 16 hex).  A user signed in with a phone
  number (sim_auth.py, test mode, header ``X-Sim-Session``) uses the account's wallet instead, the
  same on every device.  No money: it is a demo, not a market.
* Supply: confirming a test order that asked for the carbon offset ISSUES the order's covered
  kg CO2e (from ``product.co2e_kg`` only) into the confirming browser's wallet.  Nothing else
  creates units: no project, no grant, no starting balance.
* A holder can RETIRE units (to offset an order) or SELL them; anyone can BUY.  Prices are typed in
  by the demo users, in VND per kg, and are labelled as simulated: the code holds no price at all.
  Buy orders are not checked against any cash balance because there is no money in this demo.
* Matching: price, then time.  A trade executes at the resting order's price.  A wallet never
  trades with itself.  Units offered for sale are reserved until the order fills or is cancelled.
* Every issue, trade and retirement is appended to the hash-chained registry (carbon_registry.py).

Quantities are handled in whole grams internally so that sums never drift.  The service runs as
one uvicorn process; ``_LOCK`` serialises all exchange changes (with several workers it would have
to become a database lock).
"""
from __future__ import annotations

import hashlib
import re
import threading
import uuid
from typing import Any

import carbon_registry
from store import Store, now_iso

_LOCK = threading.RLock()
TRADER_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
MAX_GRAMS = 100_000 * 1000          # 100 t per order: a demo guard, not a market rule
MAX_PRICE = 1_000_000_000           # VND per kg: only rejects typing mistakes


class ExchangeError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class WalletId(str):
    """A wallet id already resolved by the server (a signed-in account), not a browser secret."""


def check_trader(secret: str | None) -> str:
    """A signed-in account passes its WalletId as is.  The browser keeps a random secret; the chain and the book only ever see its public wallet id
    (first 16 hex of SHA-256), so reading the public registry does not let anyone act for a wallet."""
    if isinstance(secret, WalletId):
        return str(secret)
    if not secret or not TRADER_RE.match(secret):
        raise ExchangeError("trader_required", "Header X-Sim-Trader (8-64 letters, digits or '-') is required")
    return wallet_id(secret)


def wallet_id(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:16]


def grams(kg: float) -> int:
    return int(round(float(kg) * 1000))


def kg(g: int) -> float:
    return round(g / 1000, 3)


# ------------------------------------------------------------------ balances from the chain

def balances(entries: list[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for e in entries:
        t, g = carbon_registry.entry_type(e), grams(e["co2e_kg"])
        if t == "issue":
            out[e["to"]] = out.get(e["to"], 0) + g
        elif t == "trade":
            out[e["from"]] = out.get(e["from"], 0) - g
            out[e["to"]] = out.get(e["to"], 0) + g
        elif t == "retire":
            out[e["from"]] = out.get(e["from"], 0) - g
    return out


def _reserved(orders: list[dict[str, Any]], trader: str) -> int:
    return sum(o["left_g"] for o in orders if o["trader"] == trader and o["side"] == "sell" and o["status"] == "open")


def _append(store: Store, fields: dict[str, Any]) -> dict[str, Any]:
    def build(head):
        seq = (head["seq"] + 1) if head else 1
        entry = {"seq": seq, "serial": carbon_registry.serial_for(seq), "kind": carbon_registry.KIND,
                 "prev_hash": head["hash"] if head else carbon_registry.GENESIS, **fields}
        entry["hash"] = carbon_registry.entry_hash(entry)
        return entry
    return store.append_registry(build)


# ------------------------------------------------------------------ issue (from a confirmed order)

def issue_for_order(store: Store, order: dict[str, Any], secret: str, at: str) -> dict[str, Any]:
    trader = check_trader(secret)
    offset = order.get("carbon_offset") or {}
    covered = offset.get("covered_co2e_kg")
    if not offset.get("included") or covered is None or covered <= 0:
        raise ExchangeError("no_offset", "Order has no carbon offset to issue")
    lines = [{"product_id": line["product_id"], "name": line.get("name"), "quantity": line["quantity"],
              "co2e_kg": line.get("co2e_kg"), "co2e_source": line.get("co2e_source")}
             for line in order["items"]
             if line.get("co2e_kg") is not None and line.get("co2e_source") != "eeio_price"]
    with _LOCK:
        return _append(store, {"type": "issue", "status": "issued", "at": at, "order_id": order["id"],
                               "to": trader, "co2e_kg": covered, "lines": lines})


# ------------------------------------------------------------------ wallet

def wallet(store: Store, trader: str) -> dict[str, Any]:
    trader = check_trader(trader)
    entries = store.registry_entries()
    orders = store.exchange_orders()
    bal = balances(entries).get(trader, 0)
    reserved = _reserved(orders, trader)
    mine = [e for e in entries if trader in (e.get("to"), e.get("from"))]
    return {"trader": trader, "balance_kg": kg(bal), "reserved_kg": kg(reserved), "available_kg": kg(bal - reserved),
            "open_orders": [public_order(o) for o in orders if o["trader"] == trader and o["status"] == "open"],
            "history": list(reversed(mine))[:50], "simulated": True}


def retire(store: Store, trader: str, amount_kg: float, for_order: str | None = None) -> dict[str, Any]:
    trader = check_trader(trader)
    g = _amount(amount_kg)
    with _LOCK:
        available = balances(store.registry_entries()).get(trader, 0) - _reserved(store.exchange_orders(), trader)
        if g > available:
            raise ExchangeError("insufficient_units", f"Only {kg(available)} kg available in this wallet", 409)
        fields = {"type": "retire", "status": "retired", "at": now_iso(), "from": trader, "co2e_kg": kg(g)}
        if for_order:
            fields["for_order"] = str(for_order)[:36]
        return _append(store, fields)


# ------------------------------------------------------------------ order book

def _amount(amount_kg: Any) -> int:
    try:
        g = grams(amount_kg)
    except (TypeError, ValueError):
        raise ExchangeError("invalid_amount", "Amount must be a number of kg") from None
    if not 0 < g <= MAX_GRAMS:
        raise ExchangeError("invalid_amount", "Amount must be between 0.001 kg and 100,000 kg")
    return g


def _price(price: Any) -> int:
    try:
        p = int(price)
    except (TypeError, ValueError):
        raise ExchangeError("invalid_price", "Price must be a whole number of VND per kg") from None
    if not 1 <= p <= MAX_PRICE or float(price) != p:
        raise ExchangeError("invalid_price", "Price must be a whole number of VND per kg, at least 1")
    return p


def public_order(o: dict[str, Any]) -> dict[str, Any]:
    return {"id": o["id"], "side": o["side"], "price_vnd_per_kg": o["price"], "amount_kg": kg(o["amount_g"]),
            "left_kg": kg(o["left_g"]), "status": o["status"], "created_at": o["created_at"],
            "trader": o["trader"][:6]}


def place_order(store: Store, trader: str, side: str, amount_kg: Any, price: Any) -> dict[str, Any]:
    trader = check_trader(trader)
    if side not in ("buy", "sell"):
        raise ExchangeError("invalid_side", "side must be 'buy' or 'sell'")
    g, p = _amount(amount_kg), _price(price)
    with _LOCK:
        orders = store.exchange_orders()
        if side == "sell":
            available = balances(store.registry_entries()).get(trader, 0) - _reserved(orders, trader)
            if g > available:
                raise ExchangeError("insufficient_units", f"Only {kg(available)} kg available to sell", 409)
        order = {"id": str(uuid.uuid4()), "trader": trader, "side": side, "amount_g": g, "left_g": g, "price": p,
                 "status": "open", "created_at": now_iso()}
        if side == "buy":
            book = sorted((o for o in orders if o["side"] == "sell" and o["status"] == "open"
                           and o["trader"] != trader and o["price"] <= p), key=lambda o: (o["price"], o["created_at"]))
        else:
            book = sorted((o for o in orders if o["side"] == "buy" and o["status"] == "open"
                           and o["trader"] != trader and o["price"] >= p), key=lambda o: (-o["price"], o["created_at"]))
        trades = []
        for resting in book:
            if order["left_g"] == 0:
                break
            q = min(order["left_g"], resting["left_g"])
            buy, sell = (order, resting) if side == "buy" else (resting, order)
            trades.append(_append(store, {
                "type": "trade", "status": "settled_sim", "at": now_iso(), "from": sell["trader"], "to": buy["trader"],
                "co2e_kg": kg(q), "price_vnd_per_kg": resting["price"], "buy_order": buy["id"], "sell_order": sell["id"],
                "taker": side}))
            for o in (order, resting):
                o["left_g"] -= q
                if o["left_g"] == 0:
                    o["status"] = "filled"
            store.save_exchange_order(resting)
        store.save_exchange_order(order)
        return {"order": public_order(order), "trades": trades, "simulated": True}


def cancel_order(store: Store, trader: str, order_id: str) -> dict[str, Any]:
    trader = check_trader(trader)
    with _LOCK:
        found = next((o for o in store.exchange_orders() if o["id"] == order_id), None)
        if found is None:
            raise ExchangeError("order_not_found", "No such order", 404)
        if found["trader"] != trader:
            raise ExchangeError("not_your_order", "Only the wallet that placed an order can cancel it", 403)
        if found["status"] != "open":
            raise ExchangeError("invalid_status", f"Order is {found['status']}", 409)
        found["status"] = "cancelled"
        store.save_exchange_order(found)
        return public_order(found)


def book(store: Store) -> dict[str, Any]:
    """Open orders grouped by price, the last trades, and totals.  Wallet ids are cut to 6 characters."""
    orders = [o for o in store.exchange_orders() if o["status"] == "open"]
    def levels(side, reverse):
        agg: dict[int, int] = {}
        for o in orders:
            if o["side"] == side:
                agg[o["price"]] = agg.get(o["price"], 0) + o["left_g"]
        out, cum = [], 0
        for p, g in sorted(agg.items(), reverse=reverse):   # best price first, running total for depth bars
            cum += g
            out.append({"price_vnd_per_kg": p, "amount_kg": kg(g), "cum_kg": kg(cum)})
        return out
    entries = store.registry_entries()
    trades = [e for e in entries if carbon_registry.entry_type(e) == "trade"]
    recent = [{"serial": t["serial"], "at": t["at"], "amount_kg": t["co2e_kg"], "price_vnd_per_kg": t["price_vnd_per_kg"],
               "from": t["from"][:6], "to": t["to"][:6],
               # the side of the incoming order that made the match; trades made before it was recorded: None
               "taker_side": t.get("taker")} for t in reversed(trades)][:20]
    return {"bids": levels("buy", True), "asks": levels("sell", False), "trades": recent,
            "last_price_vnd_per_kg": trades[-1]["price_vnd_per_kg"] if trades else None,
            "simulated": True,
            "note": "Simulated exchange: prices are typed in by demo users, no money moves, units are not real "
                    "carbon credits."}


# ------------------------------------------------------------------ market statistics (from trades only)

INTERVALS = {"5m": 300, "1h": 3600, "1d": 86400}
MAX_CANDLES = 120


def _ts(iso: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(iso).timestamp()


def market(store: Store, interval: str = "1h", now: float | None = None) -> dict[str, Any]:
    """Ticker (last 24 h) and OHLC candles, computed only from the simulated trades in the registry.
    No trade -> every figure is None and there are no candles: nothing is filled in."""
    import time as _time
    from datetime import datetime, timezone

    if interval not in INTERVALS:
        raise ExchangeError("invalid_interval", f"interval must be one of {', '.join(INTERVALS)}")
    now = _time.time() if now is None else now
    step = INTERVALS[interval]
    trades = [(_ts(e["at"]), e["price_vnd_per_kg"], grams(e["co2e_kg"]))
              for e in store.registry_entries() if carbon_registry.entry_type(e) == "trade"]
    day = [t for t in trades if t[0] >= now - 86400]
    before = [t for t in trades if t[0] < now - 86400]
    last = trades[-1][1] if trades else None
    ref = before[-1][1] if before else (day[0][1] if day else None)   # price 24 h ago, else first trade since
    change = None if last is None or ref is None else round((last - ref) / ref * 100, 2)
    candles: dict[int, dict[str, Any]] = {}
    for t, price, g in trades:
        b = int(t // step) * step
        c = candles.get(b)
        if c is None:
            candles[b] = {"t": b, "o": price, "h": price, "l": price, "c": price, "g": g, "n": 1}
        else:
            c["h"], c["l"], c["c"] = max(c["h"], price), min(c["l"], price), price
            c["g"] += g
            c["n"] += 1
    out = [{"start": datetime.fromtimestamp(c["t"], timezone.utc).isoformat(timespec="seconds"),
            "open": c["o"], "high": c["h"], "low": c["l"], "close": c["c"], "volume_kg": kg(c["g"]), "trades": c["n"]}
           for c in sorted(candles.values(), key=lambda c: c["t"])][-MAX_CANDLES:]
    return {"pair": "CO2e-SIM/VND", "unit": "VND per kg CO2e", "interval": interval,
            "last_price_vnd_per_kg": last,
            "change_24h_pct": change,
            "high_24h": max((t[1] for t in day), default=None),
            "low_24h": min((t[1] for t in day), default=None),
            "volume_24h_kg": kg(sum(t[2] for t in day)) if day else 0.0,
            "trades_24h": len(day), "trades_total": len(trades),
            "candles": out, "simulated": True}
