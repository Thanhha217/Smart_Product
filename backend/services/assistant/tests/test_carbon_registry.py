"""Simulated carbon registry: hash chain, kg copied from the order, tampering detected."""
import pytest

import carbon_registry
from store import MemoryStore


def _order(oid, kg=300.0, included=True):
    return {"id": oid, "carbon_offset": {"included": included, "covered_co2e_kg": kg},
            "items": [{"product_id": "1", "name": "A", "quantity": 1, "co2e_kg": kg, "co2e_source": "manufacturer"},
                      {"product_id": "2", "name": "B", "quantity": 1, "co2e_kg": 2.0, "co2e_source": "eeio_price"}]}


def _chain(n=3):
    store = MemoryStore()
    for i in range(n):
        store.append_registry(lambda head, i=i: carbon_registry.build_entry(_order(f"o{i}", 100.0 + i), head, "2026-12-13T00:00:00+00:00"))
    return store.registry_entries()


def test_chain_links_and_serials():
    entries = _chain()
    assert [e["serial"] for e in entries] == ["SIM-VN-000001", "SIM-VN-000002", "SIM-VN-000003"]
    assert entries[0]["prev_hash"] == carbon_registry.GENESIS
    assert entries[1]["prev_hash"] == entries[0]["hash"] and entries[2]["prev_hash"] == entries[1]["hash"]
    assert carbon_registry.verify(entries) == {"ok": True, "checked": 3, "broken_seq": None, "head": entries[2]["hash"]}


def test_kg_is_the_order_figure_unrounded_and_only_whole_life_lines_listed():
    e = carbon_registry.build_entry(_order("x", 96.84), None, "2026-12-13T00:00:00+00:00")
    assert e["co2e_kg"] == 96.84 and [line["product_id"] for line in e["lines"]] == ["1"]
    assert e["kind"] == "simulated" and e["status"] == "retired"


def test_tampering_with_a_past_entry_is_detected():
    entries = _chain()
    entries[1]["co2e_kg"] = 1.0
    check = carbon_registry.verify(entries)
    assert not check["ok"] and check["broken_seq"] == 2 and check["checked"] == 1


def test_removing_an_entry_is_detected():
    entries = _chain()
    assert not carbon_registry.verify([entries[0], entries[2]])["ok"]


def test_orders_without_offset_cannot_be_recorded():
    with pytest.raises(ValueError):
        carbon_registry.build_entry(_order("x", included=False), None, "t")
    with pytest.raises(ValueError):
        carbon_registry.build_entry(_order("x", kg=0), None, "t")


def test_summary_totals():
    s = carbon_registry.summary(_chain())
    assert s["entries"] == 3 and s["retired_co2e_kg"] == 303.0 and s["verify"]["ok"] and s["kind"] == "simulated"
    assert carbon_registry.summary([])["retired_co2e_kg"] == 0


def test_postgres_concurrent_appends_keep_one_chain():
    """Runs only against a throwaway Postgres: TEST_POSTGRES_URL=postgresql://... (never the live database)."""
    import os
    import threading
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("TEST_POSTGRES_URL not set")
    from store import SqlStore
    store = SqlStore(url)
    start = len(store.registry_entries())
    errors = []

    def write(i):
        try:
            store.append_registry(lambda head: carbon_registry.build_entry(
                _order(f"pg-{start}-{i}", 10.0 + i), head, "2026-12-13T00:00:00+00:00"))
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    threads = [threading.Thread(target=write, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    entries = store.registry_entries()
    assert errors == [] and len(entries) == start + 8 and carbon_registry.verify(entries)["ok"]
