"""Simulated digital carbon credit registry (sổ tín chỉ số mô phỏng).

When a person confirms a test order that asked for the carbon offset, the registry records one
entry: the order's covered kg CO2e are "issued and retired at once" under a serial number.  Each
entry carries the SHA-256 hash of its content and of the previous entry, so the public list can be
checked end to end (``verify``): changing any past entry breaks every hash after it.

What it is NOT: no credit from any real registry or exchange is bought, issued or retired, nothing
has a price here, and the entries are not a legal instrument.  The quantity is the order's
``covered_co2e_kg`` (whole-life figures from ``product.co2e_kg`` only, CLAUDE.md rule 2), kept
exactly as the order computed it, never rounded into "units".
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

GENESIS = "0" * 64
SERIAL_PREFIX = "SIM-VN"
KIND = "simulated"


# Fields covered by the hash.  The first seven are the original entry; the others exist only on
# exchange entries (sim_exchange.py), so entries written before them keep the same hash.
HASHED = ("seq", "serial", "order_id", "retired_at", "co2e_kg", "lines", "prev_hash",
          "type", "at", "from", "to", "price_vnd_per_kg", "buy_order", "sell_order", "for_order")


def _canonical(entry: dict[str, Any]) -> bytes:
    body = {k: entry[k] for k in HASHED if k in entry}
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def entry_hash(entry: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(entry)).hexdigest()


def serial_for(seq: int) -> str:
    return f"{SERIAL_PREFIX}-{seq:06d}"


def build_entry(order: dict[str, Any], last: dict[str, Any] | None, at: str) -> dict[str, Any]:
    """The next entry for a confirmed order; ``last`` is the current head of the chain (or None)."""
    offset = order.get("carbon_offset") or {}
    kg = offset.get("covered_co2e_kg")
    if not offset.get("included") or kg is None or kg <= 0:
        raise ValueError("order has no carbon offset to record")
    lines = [{"product_id": line["product_id"], "name": line.get("name"), "quantity": line["quantity"],
              "co2e_kg": line.get("co2e_kg"), "co2e_source": line.get("co2e_source")}
             for line in order["items"]
             if line.get("co2e_kg") is not None and line.get("co2e_source") != "eeio_price"]
    seq = (last["seq"] + 1) if last else 1
    entry = {"seq": seq, "serial": serial_for(seq), "kind": KIND, "status": "retired", "order_id": order["id"],
             "retired_at": at, "co2e_kg": kg, "lines": lines, "prev_hash": last["hash"] if last else GENESIS}
    entry["hash"] = entry_hash(entry)
    return entry


def verify(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Check a chain given oldest first.  Returns ok + the first broken seq, if any."""
    prev = GENESIS
    for i, entry in enumerate(entries, start=1):
        if entry.get("seq") != i or entry.get("prev_hash") != prev or entry_hash(entry) != entry.get("hash"):
            return {"ok": False, "checked": i - 1, "broken_seq": entry.get("seq", i)}
        prev = entry["hash"]
    return {"ok": True, "checked": len(entries), "broken_seq": None, "head": prev}


def entry_type(entry: dict[str, Any]) -> str:
    """'retire_on_confirm' = an entry from before the exchange (issued and retired at once)."""
    return entry.get("type") or "retire_on_confirm"


def summary(entries: list[dict[str, Any]]) -> dict[str, Any]:
    def total(types):
        return round(sum(e["co2e_kg"] for e in entries if entry_type(e) in types), 3)
    return {"kind": KIND, "entries": len(entries),
            "retired_co2e_kg": total({"retire", "retire_on_confirm"}),
            "issued_co2e_kg": total({"issue"}), "traded_co2e_kg": total({"trade"}),
            "verify": verify(entries),
            "note": "Simulated registry: no real credit is issued, bought or retired; prices on the simulated "
                    "exchange are typed in by demo users; not a legal instrument."}
