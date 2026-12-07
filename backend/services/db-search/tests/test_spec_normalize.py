"""Numbers and parts read from the shops' spec rows (T7). The rows of TGDD_LAPTOP, DMX_WATCH,
CPS_TABLET, PV_LAPTOP and FPT_WATCH are copied from real product pages (the crawler fixtures in
airflow/scrapers/tests/fixtures/specs_*.html), except the two rows marked "shape only"; the short
inputs inside single tests are made up to pin one parsing rule each."""
import sys
import types
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.modules.setdefault("sqlmodel", types.SimpleNamespace(Session=None, text=None))

import pytest  # noqa: E402

from spec_api import build  # noqa: E402
from spec_normalize import display_rows, normalize, part_of, parts  # noqa: E402


def r(key, value, group=None):
    return {"group": group, "key": key, "value": value}


# Thế Giới Di Động, laptop (grouped table + JSON-LD extras)
TGDD_LAPTOP = [
    r("Công nghệ CPU", "AMD Ryzen 5 - 7530U", "Bộ xử lý"),
    r("RAM", "8 GB", "Bộ nhớ RAM, Ổ cứng"),
    r("Ổ cứng", "512 GB SSD NVMe PCIe", "Bộ nhớ RAM, Ổ cứng"),
    r("Kích thước màn hình", "14 inch", "Màn hình"),
    r("Card màn hình", "Card tích hợp - AMD Radeon Graphics", "Đồ hoạ (GPU)"),
    r("Công nghệ sạc", "Sạc nhanh PD 20W"),          # shape only: CellphoneS wording, ungrouped here
    r("Thông tin Pin", "3-cell Li-ion, 41 Wh", "Kích thước - Khối lượng - Pin"),
    r("Thời điểm ra mắt", "2025", "Kích thước - Khối lượng - Pin"),
    r("Kích thước", "Dài 324 mm - Rộng 215 mm - Dày 17.9 mm - Nặng 1.36 kg", "Kích thước - Khối lượng - Pin"),
    r("Loại CPU", "7530U"),
    r("Khối lượng máy", "Nặng 1.36 kg"),
    r("Kết nối", "Wi-Fi 6 (802.11ax), Bluetooth 5.3"),
    r("Kết nối không dây", "Wi-Fi 6 (802.11ax)|Bluetooth 5.3", "Cổng kết nối & tính năng mở rộng"),
]
# Điện Máy Xanh, watch: the weight only inside a combined cell, origin given
DMX_WATCH = [
    r("Kích thước màn hình", "1.52 inch", "Màn hình"),
    r("Kích thước, khối lượng", "Dài 55mm - Ngang 41.9mm - Dày 15.4mm - Không - Nặng 50.3g", "Thiết kế"),
    r("Dung lượng pin", "770 mAh", "Pin"),
    r("Bộ nhớ trong", "128 MB", "Cấu hình & Kết nối"),
    r("Sản xuất tại", "Trung Quốc", "Thông tin khác"),
    r("Thời gian ra mắt", "05/2026", "Thông tin khác"),
]
# CellphoneS, tablet
CPS_TABLET = [
    r("Hãng sản xuất", "Samsung"),                   # shape only: the CellphoneS brand row
    r("Dung lượng RAM", "8 GB", "Cấu hình & Bộ nhớ"),
    r("Bộ nhớ trong", "256 GB", "Cấu hình & Bộ nhớ"),
    r("Kích thước màn hình", "8.8 inches", "Màn hình"),
    r("Pin", "6500 mAh", "Pin & công nghệ sạc"),
    r("Trọng lượng", "295 g", "Thiết kế & Chất liệu"),
]
# Phong Vũ, laptop (JSON-LD, no groups)
PV_LAPTOP = [
    r("Màn hình", '14" ( 1920 x 1200 ) WUXGA IPS , không cảm ứng , 400 nits , 45% NTSC , Màn hình chống lóa'),
    r("Ram", "1 x 8GB DDR5 5600MHz ( 1 Khe cắm / Hỗ trợ tối đa 32GB )"),
    r("Lưu trữ", "512GB SSD M.2 NVMe ( 1 x M.2 2242 )"),
    r("Pin", "50 Wh , Pin liền"),
    r("Khối lượng", "1.39 kg"),
    r("Thương hiệu", "Lenovo"),
]
# FPT Shop, watch: headline specs only, the face size is in mm (not a screen diagonal)
FPT_WATCH = [r("Kích thước mặt đồng hồ", "44 mm"), r("Công nghệ màn hình", "AMOLED")]


def values(rows):
    return {k: v["value"] for k, v in normalize(rows).items()}


def test_tgdd_laptop():
    assert values(TGDD_LAPTOP) == {"weight_kg": 1.36, "screen_inch": 14, "ram_gb": 8, "storage_gb": 512,
                                   "battery_wh": 41, "release_year": 2025}


def test_each_number_names_the_row_it_came_from():
    got = normalize(TGDD_LAPTOP)["weight_kg"]
    # the row named for the weight wins over the combined "Kích thước" cell
    assert got == {"value": 1.36, "from_key": "Khối lượng máy", "from_value": "Nặng 1.36 kg"}


def test_weight_inside_a_combined_cell_in_grams():
    got = normalize(DMX_WATCH)
    assert got["weight_kg"]["value"] == 0.0503 and got["weight_kg"]["from_key"] == "Kích thước, khối lượng"
    assert values(DMX_WATCH) == {"weight_kg": 0.0503, "screen_inch": 1.52, "storage_gb": 0.125, "battery_mah": 770,
                                 "release_year": 2026, "origin": "Trung Quốc"}


def test_cellphones_brand_is_not_an_origin():
    got = values(CPS_TABLET)
    assert "origin" not in got                     # "Hãng sản xuất" is the brand
    assert got == {"weight_kg": 0.295, "screen_inch": 8.8, "ram_gb": 8, "storage_gb": 256, "battery_mah": 6500}


def test_phongvu_sticks_and_inch_mark():
    assert values(PV_LAPTOP) == {"weight_kg": 1.39, "screen_inch": 14, "ram_gb": 8, "storage_gb": 512,
                                 "battery_wh": 50}


@pytest.mark.parametrize("value, gb", [("2 x 16GB DDR5 5600MHz", 32), ("2 × 16 GB", 32), ("1 TB SSD", 1024),
                                       ("16 GB", 16)])
def test_ram_and_storage_sizes(value, gb):
    assert values([r("Ram", value)])["ram_gb"] == gb


def test_nothing_is_guessed():
    assert values(FPT_WATCH) == {}                         # 44 mm is not an inch figure
    assert values([r("Màn hình", "Laptop 2 in 1 xoay gập")]) == {}
    assert values([r("Sản xuất tại", "Đang cập nhật")]) == {}
    assert values([r("Kích thước", "314.4 x 222.1 x 16.9-17.9 mm")]) == {}   # no weight in it
    assert values([r("Pin", "5.000 mAh")]) == {"battery_mah": 5000}


@pytest.mark.parametrize("key, group, part", [
    ("Card màn hình", "Đồ hoạ (GPU)", "chip"),        # a graphics card, not the screen
    ("Kích thước màn hình", "Màn hình", "screen"),
    ("Tốc độ Bus RAM", None, "memory"),
    ("Công nghệ sạc", None, "battery_body"),
    ("Cổng giao tiếp", None, "connectivity"),
    ("Sản xuất tại", None, "made"),
    ("Thương hiệu", None, "info"),
    ("Camera sau", "Camera sau", "camera"),
    ("Công nghệ", "Màn hình", "screen"),                # the group decides when the key says nothing
    ("Môn thể thao", "Tiện ích", "other"),
])
def test_parts(key, group, part):
    assert part_of(key, group) == part


def test_duplicate_jsonld_rows_are_hidden_from_the_view_only():
    shown = [x["key"] for x in display_rows(TGDD_LAPTOP)]
    for duplicate in ("Loại CPU", "Khối lượng máy", "Kết nối"):
        assert duplicate not in shown
    assert "Công nghệ sạc" in shown                    # ungrouped but said nowhere else
    assert [x["key"] for x in display_rows(PV_LAPTOP)] == [x["key"] for x in PV_LAPTOP]   # no groups: all kept


def test_parts_order_and_empties():
    got = parts(PV_LAPTOP)
    assert [p["part"] for p in got] == ["screen", "memory", "battery_body", "info"]


def test_build_api_body():
    rows = [{"group_name": "Pin", "spec_key": "Dung lượng pin", "spec_value": "770 mAh", "source_url": "https://shop/p",
             "scraped_at": datetime(2026, 12, 8, 9, 30)}]
    body = build({"id": 7, "name": " Đồng hồ X ", "display_name": None, "category": "smartwatches"}, rows)
    assert body["product_id"] == "7" and body["count"] == 1 and body["display_name"] == "Đồng hồ X"
    assert body["source_url"] == "https://shop/p" and body["scraped_at"] == "2026-12-08T09:30:00"
    assert body["normalized"]["battery_mah"]["value"] == 770
    assert body["parts"] == [{"part": "battery_body", "rows": [{"group": "Pin", "key": "Dung lượng pin", "value": "770 mAh"}]}]


def test_build_without_specs():
    body = build({"id": 8, "name": "Tai nghe", "display_name": "Tai nghe", "category": "headphones"}, [])
    assert body["count"] == 0 and body["specs"] == [] and body["parts"] == [] and body["normalized"] == {}
    assert body["source_url"] is None and body["scraped_at"] is None


def test_monitor_weight_with_and_without_stand():
    # key names seen on ĐMX monitors in the staging crawl, 07/12/2026; values shape only
    rows = [r("Khối lượng (không chân đế)", "3.2 kg"), r("Khối lượng có chân đế", "4.5 kg")]
    got = normalize(rows)["weight_kg"]
    assert got["value"] == 4.5 and got["from_key"] == "Khối lượng có chân đế"
    assert values([r("Khối lượng (không chân đế)", "3.2 kg")]) == {"weight_kg": 3.2}


def test_cellphones_place_of_manufacture_is_an_origin():
    # CellphoneS writes "Nơi sản xuất" (staging crawl 07/12/2026); "Hãng sản xuất" stays the brand
    assert values([r("Hãng sản xuất", "Samsung"), r("Nơi sản xuất", "Việt Nam")]) == {"origin": "Việt Nam"}


def test_tgdd_phone_keys_with_a_colon():
    # TGDĐ phone pages write "Màn hình rộng:" and "Kích thước, khối lượng:" (staging crawl 07/12/2026);
    # values shape only
    rows = [r("Màn hình rộng:", '6.7" - Tần số quét 120 Hz', "Màn hình"),
            r("Kích thước, khối lượng:", "Dài 163.9 mm - Ngang 76.4 mm - Dày 7.99 mm - Nặng 199 g", "Thiết kế & Chất liệu")]
    assert values(rows) == {"screen_inch": 6.7, "weight_kg": 0.199}
    assert part_of("Màn hình rộng:", "Màn hình") == "screen"


def test_camera_group_owns_its_rows():
    # TGDĐ phones list "Độ phân giải" under both "Màn hình" and "Camera sau"
    assert part_of("Độ phân giải:", "Camera sau") == "camera"
    assert part_of("Độ phân giải:", "Màn hình") == "screen"


# TGDĐ phone, rows copied from the staging database (product_spec of
# https://www.thegioididong.com/dtdd/vivo-v70-fe-8gb-256gb, crawled 07/12/2026)
TGDD_PHONE = [
    r("Độ phân giải camera sau", "Chính 200MP & Phụ 8 MP", "Camera & Màn hình"),
    r("Quay phim camera sau", "FullHD 1080p@30fps|4K 2160p@30fps", "Camera & Màn hình"),
    r("Độ phân giải camera trước", "32 MP", "Camera & Màn hình"),
    r("Công nghệ màn hình", "AMOLED", "Camera & Màn hình"),
    r("Độ phân giải màn hình", "1.5K (1260 x 2800 Pixels)", "Camera & Màn hình"),
    r("Màn hình rộng:", '6.83" - Tần số quét 120 Hz', "Camera & Màn hình"),
    r("RAM", "8 GB", "Cấu hình & Bộ nhớ"),
    r("Dung lượng lưu trữ", "256 GB", "Cấu hình & Bộ nhớ"),
    r("Dung lượng pin", "7000 mAh", "Pin & Sạc"),
    r("Kích thước, khối lượng", "Khối lượng 200g - Dày 7.59 mm - Dài 163.7 mm - Ngang 76.2 mm", "Thiết kế & Chất liệu"),
    r("Thời điểm ra mắt", "03/3026", "Thiết kế & Chất liệu"),
]


def test_tgdd_phone_weight_written_as_khoi_luong_in_the_combined_cell():
    got = normalize(TGDD_PHONE)["weight_kg"]
    assert got["value"] == 0.2 and got["from_key"] == "Kích thước, khối lượng"
    # the shop's own typo "03/3026" is not a year: left out, not corrected
    assert values(TGDD_PHONE) == {"weight_kg": 0.2, "screen_inch": 6.83, "ram_gb": 8, "storage_gb": 256,
                                  "battery_mah": 7000}


def test_mixed_camera_and_screen_group_is_split_by_key():
    parts = {row["key"]: part_of(row["key"], row["group"]) for row in TGDD_PHONE[:6]}
    assert parts == {"Độ phân giải camera sau": "camera", "Quay phim camera sau": "camera",
                     "Độ phân giải camera trước": "camera", "Công nghệ màn hình": "screen",
                     "Độ phân giải màn hình": "screen", "Màn hình rộng:": "screen"}


def test_battery_type_is_not_a_speaker_and_storage_is_memory():
    # "Loại pin" used to match the speaker pattern "loa.*"; TGDĐ phone keys, staging crawl 07/12/2026
    assert part_of("Loại pin", "Pin & Sạc") == "battery_body"
    assert part_of("Loa ngoài") == part_of("Loa") == "sound"
    for key in ("Dung lượng lưu trữ", "Dung lượng còn lại (khả dụng) khoảng", "Thẻ nhớ"):
        assert part_of(key, "Cấu hình & Bộ nhớ") == "memory"


def test_fpt_attribute_api_keys():
    # key names of FPT's attribute API (real answer for an Amazfit watch, 08/12/2026)
    rows = [r("Trọng lượng sản phẩm", "37 g", "Thiết kế & Trọng lượng"),
            r("Kích thước màn hình", "1.75 inch", "Màn hình"),
            r("Xuất xứ", "Trung Quốc", "Thông tin hàng hóa"),
            r("Thời điểm ra mắt", "2023", "Thông tin hàng hóa")]
    assert values(rows) == {"weight_kg": 0.037, "screen_inch": 1.75, "origin": "Trung Quốc", "release_year": 2023}
    assert values([r("Dung lượng (ROM)", "256 GB")]) == {"storage_gb": 256}     # shape only
    assert part_of("Thời gian bảo hành theo chính sách hãng", "Thông tin hàng hóa") == "info"
