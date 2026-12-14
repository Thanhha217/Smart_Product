"""Carbon offset contribution on a TEST order (simulated, nothing is bought or retired).

    amount_vnd = covered kg CO2e / 1000 x price (USD per tonne) x rate (VND per USD)

* The kg come only from the order lines, i.e. from ``product.co2e_kg`` (CLAUDE.md rule 2), and only
  the whole-life figures the order already adds up (``total_co2e_kg``); lines with no figure or with
  the price-based estimate (other scope) are not covered and are counted apart.
* The price and the exchange rate are configuration, each with its source URL and date
  (CLAUDE.md rule 5).  If any of them is missing no money amount is shown (``price_reason`` =
  ``no_price_source`` / ``no_fx_source``): no default number exists in the code (rule 1).  The
  registry record (carbon_registry.py) needs only the kg, so it works without a price.
* The amount is a pro-rata contribution.  Real credits are sold per whole tonne; the result says so.
* Test mode only: no payment field, no gateway, no wallet (rule 4).  ``simulated`` is always true.
"""
from __future__ import annotations

import os
from typing import Any

ENV = {
    "price": "CARBON_OFFSET_PRICE_USD_PER_T",
    "price_source": "CARBON_OFFSET_PRICE_SOURCE",
    "price_accessed": "CARBON_OFFSET_PRICE_ACCESSED",
    "price_label": "CARBON_OFFSET_PRICE_LABEL",
    "fx": "CARBON_OFFSET_FX_VND_PER_USD",
    "fx_source": "CARBON_OFFSET_FX_SOURCE",
    "fx_date": "CARBON_OFFSET_FX_DATE",
}


def _positive(value: str | None) -> float | None:
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def config(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Read the sourced price and rate.  A number without its source and date counts as missing."""
    env = os.environ if env is None else env
    get = lambda key: (env.get(ENV[key]) or "").strip()  # noqa: E731
    price, fx = _positive(get("price")), _positive(get("fx"))
    price_ok = price is not None and bool(get("price_source")) and bool(get("price_accessed"))
    fx_ok = fx is not None and bool(get("fx_source")) and bool(get("fx_date"))
    return {
        "price_usd_per_t": price if price_ok else None,
        "price_source": get("price_source") or None,
        "price_accessed": get("price_accessed") or None,
        "price_label": get("price_label") or None,
        "fx_vnd_per_usd": fx if fx_ok else None,
        "fx_source": get("fx_source") or None,
        "fx_date": get("fx_date") or None,
    }


def quote(covered_kg: float | None, excluded_items: int, requested: bool = True,
          cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Two separate questions:
    * ``available``: is there any whole-life kg to record in the simulated registry?  (no price needed)
    * ``priced``: can a money contribution be shown?  (needs a sourced price and rate)
    """
    cfg = config() if cfg is None else cfg
    available = covered_kg is not None and covered_kg > 0
    price_reason = None
    if cfg["price_usd_per_t"] is None:
        price_reason = "no_price_source"
    elif cfg["fx_vnd_per_usd"] is None:
        price_reason = "no_fx_source"
    priced = available and price_reason is None
    amount = None
    if priced:
        # VND has no minor unit: the only rounding is to the whole dong
        amount = int(round(covered_kg / 1000 * cfg["price_usd_per_t"] * cfg["fx_vnd_per_usd"]))
    return {
        "requested": bool(requested),
        "available": available,
        "included": bool(requested) and available,
        "reason": None if available else "no_co2",
        "priced": priced,
        "price_reason": price_reason,
        "simulated": True,
        "covered_co2e_kg": covered_kg,
        "excluded_items": int(excluded_items),
        "amount_vnd": amount,
        "unit": "pro_rata_kg",
        "note": "Simulated: the covered kg are recorded in the simulated registry when the order is confirmed. "
                "No credit is bought or retired in any real registry. A money amount is shown only with a sourced "
                "price, pro rata per kg (real credits are sold per whole tonne).",
        **cfg,
    }
