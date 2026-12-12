"""Step B1 by listing: manufacturer figures matched to a listing by hand (green/manufacturer_matches.py)."""
import json

from green import manufacturer_matches as mm
from green.co2_formula import EF_GRID

ROWS = [
    {"name": "AirPods 5 with Wireless Charging Case", "category": "headphone", "brand": "Apple", "co2e_kg": 11,
     "source": "Apple PER", "source_url": "https://www.apple.com/x.pdf", "exact_model_match": True,
     "product_urls": ["https://shop.vn/airpods-5", " https://shop.vn/airpods-5-b "]},
    {"name": "Acer Swift Air 14 SFA14-I31", "category": "laptop", "brand": "Acer", "co2e_kg": 249,
     "source": "Acer PCF", "source_url": "https://acer/x.pdf", "exact_model_match": False,
     "product_urls": ["https://shop.vn/acer-swift"]},
]


def test_only_exact_rows_match_listings():
    table = mm.listing_matches(ROWS)
    assert set(table) == {"https://shop.vn/airpods-5", "https://shop.vn/airpods-5-b"}
    ref = table["https://shop.vn/airpods-5"]
    assert ref["co2e_kg"] == 11.0 and ref["url"] == "https://www.apple.com/x.pdf"


def test_series_rows_are_never_a_listing_match():
    assert "https://shop.vn/acer-swift" not in mm.listing_matches(ROWS)


def test_match_listing_reads_the_seed_file(tmp_path, monkeypatch):
    path = tmp_path / "partner.json"
    path.write_text(json.dumps(ROWS), encoding="utf-8")
    mm._table.cache_clear()
    monkeypatch.setattr(mm, "_table", lambda: mm.listing_matches(json.loads(path.read_text())))
    assert mm.match_listing("https://shop.vn/airpods-5")["name"].startswith("AirPods 5")
    assert mm.match_listing("https://shop.vn/other") is None
    assert mm.match_listing(None) is None


def test_shipped_partner_seed_is_consistent():
    rows = json.loads(mm.PARTNER_FILE.read_text(encoding="utf-8"))
    assert rows, "partner seed file missing"
    for row in rows:
        assert row["co2e_kg"] > 0 and row["source_url"].startswith("http"), row["name"]
        assert row["exact_model_match"] or not row["product_urls"], row["name"]
    urls = [u for r in rows for u in r["product_urls"]]
    assert len(urls) == len(set(urls)), "one listing matched to two reports"


def test_grid_factor_is_the_official_2024_value():
    assert EF_GRID == 0.6187


def test_verified_mode_keeps_only_checked_references():
    from data.seed import carbon_seeder as cs
    from green.references import in_scope, is_verified, keep
    checked = {"verification": "Đã mở link, số khớp", "category": "laptop"}
    assert is_verified(checked) and keep(checked)
    assert is_verified({"verification": "Partner đối chiếu tay, đúng mẫu (truy cập 10/12/2026)"})
    for label in ("Boavizta, chưa đối chiếu số", "EcoAmazon, chưa có link gốc",
                  "Chỉ mục báo cáo Apple, chưa mở PDF", "Có tài liệu chính thức nhưng số khác", "", None):
        assert not is_verified({"verification": label}), label
    desktop = {"verification": "Đã mở link, số khớp", "category": "desktop"}
    assert not keep(desktop) and keep(desktop, "verified_all") and keep(desktop, "all")
    assert in_scope({"category": "gaming_laptop"}) and in_scope({"category": "earphone"})
    verified, checked_all, everything = cs.load_rows("verified"), cs.load_rows("verified_all"), cs.load_rows("all")
    assert 0 < len(verified) < len(checked_all) < len(everything)
    assert all(is_verified(r) and in_scope(r) for r in verified)
