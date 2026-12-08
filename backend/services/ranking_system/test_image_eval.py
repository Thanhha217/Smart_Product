"""T17 evaluation code: the 'same model' rule on real shop name formats, the query set's leave-out,
and the hit@k / bootstrap math. The tiny id lists below test arithmetic only; they are not results."""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.modules.setdefault("catboost", types.SimpleNamespace())

from evaluation.image_search_eval import (  # noqa: E402
    build_queries, cpu_tier, hits, memory_of, model_codes, same_model, shop_group, signature, summarize,
)


def _p(name, category, display=None, pid=1, platform="FPT Shop"):
    return {"id": pid, "name": name, "display_name": display or name, "category": category, "platform": platform}


# ---- same model ----------------------------------------------------------------------------------

def test_memory_formats_of_the_five_shops():
    assert memory_of("Honor 600 5G (8+256GB) - Cam")[:2] == (8, 256)
    assert memory_of("Samsung Galaxy A17 5G 8GB/128GB")[:2] == (8, 128)
    assert memory_of("Samsung Galaxy A17 5G 8GB 128GB")[:2] == (8, 128)
    assert memory_of("Honor 600s 5G 128GB")[:2] == (None, 128)
    assert memory_of("MacBook Pro 14 inch M5 Max 36GB/2TB")[:2] == (36, 2048)


def test_phone_names_from_different_shops_match():
    pv = _p("Điện thoại di động Honor 600 5G (8+256GB) - Cam (VKJ-NX9ORG8256)", "smartphones",
            "Honor 600 5G (8+256GB) - Cam (VKJ-NX9ORG8256)")
    fpt = _p("Honor 600 5G 8GB 256GB", "smartphones")
    assert same_model(pv, fpt)[0]


def test_storage_or_ram_difference_is_another_model():
    assert not same_model(_p("Honor X7d 8GB 128GB", "smartphones"), _p("Honor X7d 5G 8GB/256GB", "smartphones"))[0]
    assert not same_model(_p("realme 16 5G 12GB/256GB", "smartphones"), _p("realme 16 5G 8GB/256GB", "smartphones"))[0]
    # RAM stated on one side only: still the same model
    assert same_model(_p("Honor 600s 5G 128GB", "smartphones"), _p("Honor 600s 5G 6GB 128GB", "smartphones"))[0]
    # storage stated on one side only: not decided, so not a pair
    assert not same_model(_p("Nokia 105 4G", "smartphones"), _p("Nokia 105 4G 128GB", "smartphones"))[0]


def test_watch_band_is_not_part_of_the_model_but_size_is():
    a = _p("Huawei Watch GT7 41mm dây da", "smartwatches")
    b = _p("Huawei Watch GT 7 41mm Leather", "smartwatches")
    c = _p("Huawei Watch GT 7 46mm dây Fluor", "smartwatches")
    assert signature(a["name"])["key"] == "huaweiwatchgt741mm"
    assert same_model(a, b)[0] and not same_model(a, c)[0]


def test_brand_aliases_and_type_words():
    assert same_model(_p("Galaxy Tab A11 Wifi 64GB - Bạc", "tablets"),
                      _p("Máy tính bảng Samsung Galaxy Tab A11 WiFi 4GB/64GB", "tablets",
                         "Samsung Galaxy Tab A11 WiFi 4GB/64GB"))[0]
    assert same_model(_p("Tai nghe Sony không dây chống ồn WF-1000XM6", "headphones", "Sony không dây chống ồn WF-1000XM6"),
                      _p("Sony WF-1000XM6", "headphones"))[0]


def test_ipad_wifi_and_cellular_are_different():
    assert not same_model(_p("iPad Air M4 13 inch 5G 128GB", "tablets"), _p("iPad Air M4 13 inch WiFi 128GB", "tablets"))[0]


def test_monitor_codes():
    assert model_codes("Asus ProArt PA248QFV (24.1 inch, Full HD, IPS, 100Hz, 5ms)") == {"pa248qfv"}
    assert model_codes("LG UltraGear OLED GX7 27GX704A-B 27 inch") == {"27gx704ab"}
    assert same_model(_p("Viewsonic VA24G2-H 24 inch", "monitors"), _p("ViewSonic VA24G2-H 23.8 inch (Full HD/ IPS/ 144Hz/ 1 ms)", "monitors"))[0]
    assert not same_model(_p("AOC 24G50Z 24 inch Full", "monitors"), _p("AOC 24G50Z2 24 inch", "monitors"))[0]
    assert not same_model(_p("MSI Pro MP275Q 27 inch", "monitors"), _p("MSI PRO MP275Q-E14 (27 inch, WQHD)", "monitors"))[0]


def test_laptop_code_line_cpu_and_memory():
    dmx = _p("Acer Aspire Go 15 AG15-52P-52WT - NX.JWKSV.001 (Ultra 5 115U, 16GB, 512GB, Full HD, Win11)", "laptops")
    pv = _p("Acer Aspire Go 15 AI AG15-52P-52WT (Ultra 5-115U/ 16GB/ 512GB/ Windows 11 Home SL)", "laptops")
    assert same_model(dmx, pv)[0]
    # shared chassis code, other product line
    assert not same_model(_p("Lenovo Yoga Slim 7 14IPH11 - 83QM002EVN (Ultra 7-355/ 32GB/ 1TB)", "laptops"),
                          _p("Lenovo IdeaPad Slim 3 14IPH11 U5", "laptops"))[0]
    # same chassis, another processor tier
    assert cpu_tier("Dell 15 DC15250 - DC5I7748W1 (i7 1355U, 16GB, 512GB)") == "i7"
    assert not same_model(_p("Dell 15 DC15250 - DC5I7748W1 (i7 1355U, 16GB, 512GB)", "laptops"), _p("Dell 15 DC15250 i5", "laptops"))[0]
    assert same_model(_p("Dell 15 DC15250 - CPH99 (i5 1334U, 16GB, 512GB)", "laptops"), _p("Dell 15 DC15250 i5", "laptops"))[0]
    # two different part numbers of one series
    assert not same_model(_p("Lenovo LOQ 15IRX9 - 83DV01ALVN (i7-13650HX)", "laptops"),
                          _p("Lenovo Gaming LOQ 15IRX9 - 83DV003CVN (i5 13450HX)", "laptops"))[0]


def test_mobile_world_is_one_shop():
    assert shop_group("Điện Máy Xanh") == shop_group("Thế Giới Di Động") == "MW"
    assert shop_group("FPT Shop") == "FPT Shop"


# ---- query set ---------------------------------------------------------------------------------

def test_queries_cross_shop_only_with_leave_out():
    products = [
        _p("Tecno Spark 50 4GB/128GB", "smartphones", pid=19, platform="Thế Giới Di Động"),
        _p("Tecno Spark 50 4GB/128GB", "smartphones", pid=21, platform="Điện Máy Xanh"),
        _p("Tecno Spark 50 4GB 128GB", "smartphones", pid=791, platform="FPT Shop"),
        _p("OPPO A6 6GB/128GB", "smartphones", pid=2, platform="Điện Máy Xanh"),
        _p("OPPO A6 6GB/128GB", "smartphones", pid=72, platform="Thế Giới Di Động"),
    ]
    images = [
        {"image_id": 1, "product_id": 19, "sha256": "same", "indexed": "True"},
        {"image_id": 2, "product_id": 21, "sha256": "same", "indexed": "True"},
        {"image_id": 3, "product_id": 791, "sha256": "f1", "indexed": "True"},
        {"image_id": 4, "product_id": 791, "sha256": "f2", "indexed": "True"},
        {"image_id": 5, "product_id": 2, "sha256": "o", "indexed": "True"},
        {"image_id": 6, "product_id": 72, "sha256": "o2", "indexed": "True"},
    ]
    queries, pairs, counts = build_queries(products, images)
    by = {q["query_product_id"]: q for q in queries}
    # OPPO A6 is only on the two Mobile World shops: no query
    assert set(by) == {19, 21, 791}
    # the TGDD page: its DMX twin (same picture, same company) is left out, FPT is the answer
    assert by[19]["truth_ids"] == "791" and by[19]["exclude_ids"] == "19;21"
    # the FPT page: first picture is the query, both MW pages are answers
    assert by[791]["query_image_id"] == 3 and by[791]["truth_ids"] == "19;21"
    assert counts["queries"] == 3


def test_identical_picture_on_another_shop_is_excluded():
    products = [_p("JBL Tune 530BT", "headphones", pid=1, platform="CellPhones"),
                _p("JBL Tune 530BT", "headphones", pid=2, platform="Điện Máy Xanh")]
    images = [{"image_id": 1, "product_id": 1, "sha256": "x", "indexed": "True"},
              {"image_id": 2, "product_id": 2, "sha256": "x", "indexed": "True"}]
    queries, pairs, counts = build_queries(products, images)
    assert queries == [] and counts["dropped_only_identical_picture"] == 2
    assert all(p["identical_picture"] for p in pairs)


# ---- metrics ---------------------------------------------------------------------------------

def test_hits_after_leave_out():
    assert hits([5, 7, 9], truth={9}, exclude={5}) == {"rank": 2, "hit@1": 0, "hit@5": 1}
    assert hits([9, 1], truth={9}, exclude=set()) == {"rank": 1, "hit@1": 1, "hit@5": 1}
    assert hits([1, 2, 3, 4, 5, 6, 9], truth={9}, exclude=set()) == {"rank": 7, "hit@1": 0, "hit@5": 0}
    assert hits([], truth={9}, exclude=set())["rank"] is None


def test_summary_accuracy_and_ci_bounds():
    rows = [{"category": "a", "hit@1": h1, "hit@5": h5} for h1, h5 in [(1, 1), (0, 1), (0, 0), (1, 1)]]
    res = summarize(rows, n_boot=500, seed=42)
    assert res["overall"]["n"] == 4
    assert res["overall"]["top1"]["acc"] == 0.5 and res["overall"]["top5"]["acc"] == 0.75
    lo, hi = res["overall"]["top1"]["ci95"]
    assert 0.0 <= lo <= 0.5 <= hi <= 1.0
    assert summarize(rows, n_boot=500, seed=42) == res          # same seed, same numbers
    assert res["per_category"]["a"]["top5"]["hits"] == 3
