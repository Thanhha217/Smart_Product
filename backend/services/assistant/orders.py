"""Test orders (B3): the AI may compare and put products in an order, but only a
person on the web confirms it.  No money moves, no card, no bank, no wallet.

    draft -> awaiting_confirmation -> confirmed_test
                                   \\-> cancelled

saved_co2e_kg = sum over lines of (category median - chosen product) x quantity.
carbon_offset (optional, simulated): see carbon_offset.py; it is added to grand_total_vnd only
when requested and a sourced price and rate exist.  On confirmation, an order with the offset
gets one entry in the simulated carbon registry (carbon_registry.py).
"""
from __future__ import annotations

import os
import uuid
from typing import Any, Callable

import carbon_offset
import carbon_registry
from store import Store, now_iso

CHECKOUT_MODE = os.environ.get("CHECKOUT_MODE", "test")
CONFIRM_HEADER = "X-Confirm-Source"
CONFIRM_VALUE = "web-ui"
CREATORS = {"user", "assistant", "mcp"}
MAX_QTY = 10


class OrderError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def require_test_mode() -> None:
    """Called at start-up: the service refuses to run with anything but test checkout."""
    if CHECKOUT_MODE != "test":
        raise RuntimeError(f"CHECKOUT_MODE must be 'test' (got {CHECKOUT_MODE!r}); real payments are out of scope")


def _event(order: dict, actor: str, action: str, detail: str | None = None) -> None:
    order["events"].append({"at": now_iso(), "actor": actor, "action": action, "detail": detail})


def summarize(items: list[dict], get_card: Callable[[str], dict | None],
              get_median: Callable[[str | None], float | None]) -> dict[str, Any]:
    """Order lines and their totals, shared by create_order and the offset quote."""
    if not items:
        raise OrderError("empty_order", "An order needs at least one item")
    lines = []
    for raw in items[:20]:
        pid = str(raw.get("product_id", "")).strip()
        qty = int(raw.get("quantity") or 1)
        if not pid.isdigit() or not 1 <= qty <= MAX_QTY:
            raise OrderError("invalid_item", f"Invalid product_id or quantity (1-{MAX_QTY})")
        card = get_card(pid)
        if card is None:
            raise OrderError("product_not_found", f"Product {pid} not found", 404)
        if not card.get("price_vnd") or card["price_vnd"] <= 0:
            # a missing price is not 0 VND: such a product cannot be ordered, even in test mode
            raise OrderError("missing_price", f"Product {pid} has no price yet", 409)
        lines.append({"product_id": pid, "name": card["name"], "quantity": qty,
                      "unit_price_vnd": card["price_vnd"], "co2e_kg": card.get("co2e_kg"),
                      "category": card.get("category"), "image_url": card.get("image_url"),
                      "co2e_source": card.get("co2e_source")})

    total_vnd = sum(line["unit_price_vnd"] * line["quantity"] for line in lines)
    # only whole-life figures are added up; the price-based estimate (production + delivery only)
    # has another scope and is reported apart, like products without any figure
    known = [line for line in lines if line["co2e_kg"] is not None and line.get("co2e_source") != "eeio_price"]
    co2_missing = sum(1 for line in lines if line["co2e_kg"] is None)
    co2_other_scope = sum(1 for line in lines if line["co2e_kg"] is not None and line.get("co2e_source") == "eeio_price")
    total_co2 = round(sum(line["co2e_kg"] * line["quantity"] for line in known), 2) if known else None
    baseline = saved = None
    medians = {line["category"]: get_median(line["category"]) for line in known}
    if known and all(medians[line["category"]] is not None for line in known):
        baseline = round(sum(medians[line["category"]] * line["quantity"] for line in known), 2)
        saved = round(baseline - total_co2, 2)
    return {"items": lines, "total_vnd": total_vnd, "total_co2e_kg": total_co2, "baseline_co2e_kg": baseline,
            "saved_co2e_kg": saved, "co2_scope": "cradle_to_grave", "co2_missing_items": co2_missing,
            "co2_other_scope_items": co2_other_scope}


def offset_for(summary: dict[str, Any], requested: bool = True, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    excluded = summary["co2_missing_items"] + summary["co2_other_scope_items"]
    return carbon_offset.quote(summary["total_co2e_kg"], excluded, requested, cfg)


def create_order(store: Store, items: list[dict], created_by: str, get_card: Callable[[str], dict | None],
                 get_median: Callable[[str | None], float | None], note: str | None = None,
                 with_carbon_offset: bool = False, offset_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    if created_by not in CREATORS:
        raise OrderError("invalid_creator", f"created_by must be one of {sorted(CREATORS)}")
    summary = summarize(items, get_card, get_median)
    offset = offset_for(summary, with_carbon_offset, offset_cfg)
    grand_total = summary["total_vnd"] + (offset["amount_vnd"] if offset["included"] and offset["priced"] else 0)

    order_id = str(uuid.uuid4())
    order = {"id": order_id, "mode": "test", "status": "draft", "created_by": created_by, "created_at": now_iso(),
             "confirmed_at": None, **summary, "carbon_offset": offset, "grand_total_vnd": grand_total,
             "note": (note or "")[:300], "confirm_url": f"/orders/{order_id}", "events": []}
    lines = summary["items"]
    _event(order, created_by, "created", f"{len(lines)} item(s)")
    if offset["included"]:
        money = f"{offset['amount_vnd']} VND" if offset["priced"] else "no sourced price"
        _event(order, "system", "carbon_offset_simulated", f"{offset['covered_co2e_kg']} kg, {money}, nothing bought")
    order["status"] = "awaiting_confirmation"
    _event(order, "system", "awaiting_confirmation")
    store.save_order(order)
    return order


def get_order(store: Store, order_id: str) -> dict:
    order = store.get_order(order_id)
    if order is None:
        raise OrderError("order_not_found", "Order not found", 404)
    return order


def confirm_order(store: Store, order_id: str, confirm_source: str | None, trader: str | None = None) -> dict:
    """``trader``: the confirming browser's simulated-exchange secret.  With it, the offset kg are
    issued into that browser's wallet (sim_exchange.py); without it (API clients, older pages) they
    are recorded as issued and retired at once, as before the exchange existed."""
    if confirm_source != CONFIRM_VALUE:
        raise OrderError("confirmation_requires_web", "Only a person on the web page can confirm a test order", 403)
    order = get_order(store, order_id)
    if order["status"] != "awaiting_confirmation":
        raise OrderError("invalid_status", f"Order is {order['status']}", 409)
    order["status"] = "confirmed_test"
    order["confirmed_at"] = now_iso()
    _event(order, "user", "confirmed_test", "no payment taken (test mode)")
    if (order.get("carbon_offset") or {}).get("included"):
        import sim_exchange
        use_wallet = bool(trader) and bool(sim_exchange.TRADER_RE.match(trader))
        if use_wallet:
            entry = sim_exchange.issue_for_order(store, order, trader, order["confirmed_at"])
        else:
            entry = store.append_registry(lambda head: carbon_registry.build_entry(order, head, order["confirmed_at"]))
        kind = carbon_registry.entry_type(entry)
        order["carbon_registry"] = {"serial": entry["serial"], "hash": entry["hash"], "co2e_kg": entry["co2e_kg"],
                                    "kind": entry["kind"], "type": kind, "wallet": entry.get("to")}
        action = "carbon_units_issued_sim" if use_wallet else "carbon_registry_retired_sim"
        _event(order, "system", action, f"{entry['serial']} {entry['co2e_kg']} kg (simulated)")
    store.save_order(order)
    return order


def cancel_order(store: Store, order_id: str, actor: str = "user") -> dict:
    order = get_order(store, order_id)
    if order["status"] not in ("draft", "awaiting_confirmation"):
        raise OrderError("invalid_status", f"Order is {order['status']}", 409)
    order["status"] = "cancelled"
    _event(order, actor if actor in CREATORS else "user", "cancelled")
    store.save_order(order)
    return order
