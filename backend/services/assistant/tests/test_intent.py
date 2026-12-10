"""intent.py: language, needs, compare names, ranking on spec rows (pure, no network)."""
import intent
from intent import Needs, detect_lang, parse_needs, rank


def test_language_follows_the_question():
    assert detect_lang("Which phone has the best battery under 10 million VND?", "vi") == "en"
    assert detect_lang("headphones for running", "vi") == "en"
    assert detect_lang("điện thoại pin trâu", "en") == "vi"
    assert detect_lang("dien thoai duoi 10 trieu", "en") == "vi"       # Vietnamese typed without accents
    assert detect_lang("laptop gaming", "vi") == "vi"                   # unclear -> the requested language
    assert detect_lang("iPad", "en") == "en"
    assert detect_lang("laptop", "fr") == "en"


def test_needs_from_explicit_words():
    n = parse_needs("laptop chơi game 16GB RAM 512GB dưới 30 triệu")
    assert n.gaming and n.ram_gb == 16 and n.storage_gb == 512 and not n.battery
    assert parse_needs("RAM 8GB").ram_gb == 8
    assert parse_needs("điện thoại pin trâu").battery
    assert parse_needs("phone with long battery life").battery
    assert parse_needs("tai nghe chạy bộ chống nước").water and parse_needs("smartwatch for swimming").water
    assert parse_needs("màn hình cho thiết kế đồ họa").design and parse_needs("monitor for photo editing").design
    assert parse_needs("màn hình 27 inch xanh nhất").screen_inch == 27
    assert parse_needs('monitor 23.8"').screen_inch == 23.8
    assert parse_needs("rẻ hơn nữa").cheaper and not parse_needs("rẻ nhất").cheaper
    assert parse_needs("cheapest tablet").cheapest
    plain = parse_needs("laptop văn phòng")
    assert plain.labels() == [] and not plain.hard()


def test_compare_names():
    assert parse_needs("so sánh iPhone 16 và Samsung Galaxy S25 về CO2").compare == ["iphone 16", "samsung galaxy s25"]
    assert parse_needs("Compare the CO2 of iPad Air M4 and iPad Pro M5").compare == ["ipad air m4", "ipad pro m5"]
    assert parse_needs("iPhone 16 vs Galaxy S25").compare == ["iphone 16", "galaxy s25"]
    assert parse_needs("laptop và màn hình").compare == []            # no compare word
    assert parse_needs("so sánh laptop").compare == []                # one name only


def card(pid, name, price, kg, category="smartphones"):
    return {"product_id": pid, "name": name, "price_vnd": price, "co2e_kg": kg, "category": category}


def spec(**normalized):
    rows = normalized.pop("rows", [])
    return {"normalized": {k: {"value": v} for k, v in normalized.items()},
            "specs": [{"key": k, "value": v} for k, v in rows]}


def test_rank_keeps_priced_unique_products_greenest_first():
    cards = [card("1", "Phone A", 5e6, 60), card("2", "Phone B", None, 10), card("3", "Phone A", 6e6, 60),
             card("4", "Phone C", 4e6, None), card("5", "Phone D", 7e6, 40)]
    out, info = rank(cards, {}, Needs(), eco=False)
    assert [c["product_id"] for c in out] == ["5", "1", "4"]    # no price dropped, same name once, no CO2 last
    assert info["matched"] == 3


def test_hard_needs_drop_unverifiable_products():
    cards = [card("1", "Laptop Acer Nitro V", 25e6, 300, "laptops"), card("2", "Laptop Acer Aspire", 15e6, 200, "laptops"),
             card("3", "Laptop ASUS TUF Gaming", 28e6, 320, "laptops")]
    out, _ = rank(cards, {}, Needs(gaming=True), eco=False)
    assert [c["product_id"] for c in out] == ["1", "3"]
    specs = {"1": spec(ram_gb=16), "3": spec(ram_gb=8)}
    out, info = rank(cards, specs, Needs(ram_gb=16), eco=False)
    assert [c["product_id"] for c in out] == ["1"] and info["unknown"]["ram_gb"] == 1   # "2": no RAM row -> not claimed
    monitors = [card("7", "Màn hình LG 27 inch", 5e6, 400, "monitors"), card("8", "Màn hình Dell", 4e6, 300, "monitors"),
                card("9", "Màn hình Dell P2425", 4e6, 350, "monitors")]
    out, _ = rank(monitors, {"8": spec(screen_inch=23.8), "9": spec(screen_inch=27)}, Needs(screen_inch=27), eco=True)
    assert [c["product_id"] for c in out] == ["9", "7"]     # spec first, then the name


def test_battery_orders_by_the_shops_capacity_then_co2_when_asked():
    cards = [card("1", "A", 5e6, 30), card("2", "B", 5e6, 50), card("3", "C", 5e6, 20)]
    specs = {"1": spec(battery_mah=5000), "2": spec(battery_mah=6000)}
    out, _ = rank(cards, specs, Needs(battery=True), eco=False)
    assert [c["product_id"] for c in out] == ["2", "1", "3"]          # unknown capacity after the known ones
    out, _ = rank(cards, specs, Needs(battery=True), eco=True)
    assert [c["product_id"] for c in out][:2] == ["1", "2"]          # long-battery ones, greenest first
    out, info = rank(cards, {}, Needs(battery=True), eco=False)
    assert info["no_spec_data"] == ["battery"] and [c["product_id"] for c in out] == ["3", "1", "2"]
    laptops = [card("4", "L1", 2e7, 200, "laptops"), card("5", "L2", 2e7, 210, "laptops")]
    out, _ = rank(laptops, {"5": spec(battery_wh=70), "4": spec(battery_mah=9000)}, Needs(battery=True), eco=False)
    assert out[0]["product_id"] == "5"                                 # laptops compare Wh


def test_water_resistance_from_spec_rows_or_name():
    assert intent.water_resistant("Tai nghe X", spec(rows=[("Chống nước", "IPX5")]))
    assert intent.water_resistant("Đồng hồ Y", spec(rows=[("Kháng nước", "5 ATM")]))
    assert not intent.water_resistant("Tai nghe Z", spec(rows=[("Chống nước", "Không")]))
    assert intent.water_resistant("Tai nghe thể thao IPX4", None)
    cards = [card("1", "Tai nghe A", 5e5, 6, "headphones"), card("2", "Tai nghe B", 6e5, 7, "headphones")]
    out, _ = rank(cards, {"2": spec(rows=[("Chống nước", "IPX4")])}, Needs(water=True), eco=False)
    assert out[0]["product_id"] == "2"


def test_design_and_price_cap():
    cards = [card("1", "Màn hình A", 5e6, 300, "monitors"), card("2", "Màn hình ProArt B", 9e6, 400, "monitors")]
    out, _ = rank(cards, {"1": spec(rows=[("Độ phủ màu", "72% NTSC")])}, Needs(design=True), eco=False)
    assert out[0]["product_id"] == "2"
    out, _ = rank(cards, {}, Needs(cheaper=True), eco=False, price_cap=9e6)
    assert [c["product_id"] for c in out] == ["1"]
    out, _ = rank([card("1", "A", 9e6, 10), card("2", "B", 3e6, 50)], {}, Needs(cheapest=True), eco=False)
    assert out[0]["product_id"] == "2"


def test_same_model_key_merges_shops_and_colours_not_configurations():
    k = intent.same_model_key
    assert k("Điện thoại di động Honor 600s 5G 128GB - Đen") == k("Điện thoại di động Honor 600s 5G 128GB - Tím")
    assert k("Điện thoại Samsung Galaxy A17 5G (8GB/128GB) (Xanh) (SM-A176BZBJXXV)") == \
        k("Điện thoại Samsung Galaxy A17 5G (8GB/128GB) (Xám) (SM-A176BZAJXXV)")
    assert k("Galaxy Tab A11 Wifi 64GB - Bạc") == k("Galaxy Tab A11 Wifi 64GB - Xám")
    assert k("Laptop Acer Aspire Lite 14") == k("Laptop Acer Aspire Lite 14")
    assert k("iPhone 16 128GB") != k("iPhone 16 256GB")
    assert k("Màn hình Dell 24 inch") != k("Màn hình Dell 27 inch")


def test_part_numbers_of_one_configuration_merge():
    # staging 09/12/2026: two part numbers of one Yoga Slim 7 configuration filled 2 of the 3 slots for "tầm 50 triệu"
    k = intent.same_model_key
    a = "Laptop Lenovo Yoga Slim 7 14IPH11 - 83QM002FVN (Ultra 7-355/ 32GB/ 1TB/ Windows 11 Home + Microsoft + Office)"
    assert k(a) == k(a.replace("83QM002FVN", "83QM002EVN"))
    assert k(a) != k("Laptop Lenovo Yoga Slim 7 14IPH11 - 83QM002GVN (Ultra 5-225/ 16GB/ 512GB/ Windows 11 Home)")
    assert k("Honor 600s 5G 128GB - Đen") == "honor 600s 5g 128gb"      # a colour is not a part number


def test_samsung_colour_names_merge():
    k = intent.same_model_key
    assert k("Điện thoại Samsung Galaxy A37 5G (8GB/128GB) (Awesome Lavender) (SM-A376BLVSXXV)") == \
        k("Điện thoại Samsung Galaxy A37 5G (8GB/128GB) (Awesome Graygreen) (SM-A376BDGSXXV)")
    assert k("Tai nghe SoundPeats T3 Pro (ANC)") != k("Tai nghe SoundPeats T3")
