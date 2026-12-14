"""Simulated carbon offset on test orders: sourced numbers only, off when a source is missing."""
import carbon_offset
import orders
from store import MemoryStore

SOURCED = {
    "CARBON_OFFSET_PRICE_USD_PER_T": "20",
    "CARBON_OFFSET_PRICE_SOURCE": "https://example.org/price",
    "CARBON_OFFSET_PRICE_ACCESSED": "2026-12-13",
    "CARBON_OFFSET_FX_VND_PER_USD": "26,250",
    "CARBON_OFFSET_FX_SOURCE": "https://example.org/fx",
    "CARBON_OFFSET_FX_DATE": "2026-12-13",
}
CARDS = {"1": {"name": "A", "price_vnd": 1000, "co2e_kg": 300.0, "category": "laptop", "co2e_source": "manufacturer"},
         "2": {"name": "B", "price_vnd": 500, "co2e_kg": 2.0, "category": "laptop", "co2e_source": "eeio_price"},
         "3": {"name": "C", "price_vnd": 500, "co2e_kg": None, "category": "laptop", "co2e_source": None}}


def _order(env, ids=("1",), requested=True):
    return orders.create_order(MemoryStore(), [{"product_id": k, "quantity": 1} for k in ids], "user",
                               CARDS.get, lambda cat: None, with_carbon_offset=requested,
                               offset_cfg=carbon_offset.config(env))


def test_amount_is_kg_over_1000_times_price_times_rate():
    o = _order(SOURCED)
    off = o["carbon_offset"]
    # 300 kg / 1000 x 20 USD/t x 26,250 VND/USD
    assert off["included"] and off["priced"] and off["simulated"] and off["amount_vnd"] == 157500
    assert o["grand_total_vnd"] == 1000 + 157500 and o["total_vnd"] == 1000
    assert off["price_source"] == "https://example.org/price" and off["fx_date"] == "2026-12-13"
    assert o["events"][1]["action"] == "carbon_offset_simulated"


def _env_dev():
    """CARBON_OFFSET_* lines of the committed backend/.env.dev"""
    from pathlib import Path
    out = {}
    for line in (Path(__file__).resolve().parents[3] / ".env.dev").read_text(encoding="utf-8").splitlines():
        if line.startswith("CARBON_OFFSET_") and "=" in line:
            k, v = line.split("=", 1)
            out[k] = v.strip().strip('"')
    return out


def test_committed_config_has_a_sourced_price_and_rate():
    env = _env_dev()
    cfg = carbon_offset.config(env)
    assert cfg["price_usd_per_t"] == 6.34 and cfg["price_accessed"] == "2026-12-14"
    assert cfg["price_source"].startswith("https://") and "State%20of%20the%20Voluntary%20Carbon%20Market%202025" in cfg["price_source"]
    assert cfg["fx_vnd_per_usd"] == 26250 and cfg["fx_source"].startswith("https://")
    # 300 kg / 1000 x 6.34 USD/t x 26,250 VND/USD = 49,927.5 -> 49,928 VND
    off = _order(env)["carbon_offset"]
    assert off["priced"] and off["amount_vnd"] == 49928


def test_not_requested_changes_nothing():
    o = _order(SOURCED, requested=False)
    assert not o["carbon_offset"]["included"] and o["carbon_offset"]["available"]
    assert o["grand_total_vnd"] == o["total_vnd"]
    assert "carbon_offset_simulated" not in [e["action"] for e in o["events"]]


def test_missing_price_source_means_no_money_but_still_recordable():
    for drop in ("CARBON_OFFSET_PRICE_USD_PER_T", "CARBON_OFFSET_PRICE_SOURCE", "CARBON_OFFSET_PRICE_ACCESSED"):
        env = {k: v for k, v in SOURCED.items() if k != drop}
        o = _order(env)
        off = o["carbon_offset"]
        assert off["price_reason"] == "no_price_source" and off["amount_vnd"] is None and not off["priced"]
        assert off["price_usd_per_t"] is None
        assert off["included"] and off["covered_co2e_kg"] == 300.0      # the kg can still go to the registry
        assert o["grand_total_vnd"] == o["total_vnd"]


def test_missing_rate_source_means_no_money():
    o = _order({**SOURCED, "CARBON_OFFSET_FX_SOURCE": ""})
    assert o["carbon_offset"]["price_reason"] == "no_fx_source" and o["grand_total_vnd"] == o["total_vnd"]


def test_bad_or_zero_numbers_count_as_missing():
    assert _order({**SOURCED, "CARBON_OFFSET_PRICE_USD_PER_T": "abc"})["carbon_offset"]["price_reason"] == "no_price_source"
    assert _order({**SOURCED, "CARBON_OFFSET_FX_VND_PER_USD": "0"})["carbon_offset"]["price_reason"] == "no_fx_source"


def test_only_whole_life_figures_are_covered():
    off = _order(SOURCED, ids=("1", "2", "3"))["carbon_offset"]
    assert off["covered_co2e_kg"] == 300.0 and off["excluded_items"] == 2


def test_no_co2_at_all_means_nothing_to_record():
    off = _order(SOURCED, ids=("3",))["carbon_offset"]
    assert off["reason"] == "no_co2" and off["amount_vnd"] is None and not off["available"] and not off["included"]


def test_shipped_env_has_no_price_until_a_source_is_recorded():
    """backend/.env.dev must not carry an unsourced price (rule 1/5)."""
    from pathlib import Path
    import pytest
    here = Path(__file__).resolve()
    found = [p / ".env.dev" for p in here.parents if (p / ".env.dev").is_file()]
    if not found:
        pytest.skip("backend/.env.dev not mounted")
    env = {}
    for line in found[0].read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"')
    cfg = carbon_offset.config(env)
    if env.get("CARBON_OFFSET_PRICE_USD_PER_T"):
        assert cfg["price_usd_per_t"] is not None, "a price in .env.dev needs its source URL and access date"
    if env.get("CARBON_OFFSET_FX_VND_PER_USD"):
        assert cfg["fx_vnd_per_usd"] is not None, "a rate in .env.dev needs its source URL and date"
