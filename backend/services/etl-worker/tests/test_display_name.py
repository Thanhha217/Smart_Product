"""Display names drop the shop's type / form-factor words and the colour, never the model."""
import pytest

from data.process.data_parser import parse_product_data
from data.process.display_name import display_name


@pytest.mark.parametrize("full, short", [
    ("Tai nghe Gaming không dây choàng đầu Logitech ASTRO A20X 939-002248 (Đen)", "Logitech ASTRO A20X 939-002248"),
    ("Tai nghe nhét tai Samsung IA500", "Samsung IA500"),
    ("Tai nghe Bluetooth Chụp Tai Gaming Sony INZONE H9 WH-G900N", "Sony INZONE H9 WH-G900N"),
    ("Tai nghe Bluetooth True Wireless Kieslect Adjustable Earbuds - Đen", "Kieslect Adjustable Earbuds"),
    ("Tai nghe Bluetooth Open-Ear OWS Rezo MuseGo 2", "Rezo MuseGo 2"),
    ("Tai nghe Có Dây Gaming EP Sony INZONE E9 IER-G900", "Sony INZONE E9 IER-G900"),
    ("Tai nghe Bluetooth thể thao dẫn khí truyền âm Soul OPENEAR PLUS", "Soul OPENEAR PLUS"),
    ("Tai nghe Bluetooth Apple AirPods 4 chống ồn chủ động | Chính hãng Apple Việt Nam", "Apple AirPods 4 chống ồn chủ động"),
    ("Màn hình Gaming E-DRA EGM27Q200 27 inch", "E-DRA EGM27Q200 27 inch"),
    ("Máy tính bảng Lenovo Tab 4G 10.1 inch 4GB/64GB (Xám) - ZAEJ0145VN", "Lenovo Tab 4G 10.1 inch 4GB/64GB - ZAEJ0145VN"),
    ("Điện thoại Samsung Galaxy A17 4GB/128GB", "Samsung Galaxy A17 4GB/128GB"),
])
def test_shop_words_and_colour_removed(full, short):
    assert display_name(full) == short


@pytest.mark.parametrize("name", [
    "Laptop HP EliteBook 6 G1i 13 - BQ9L8PT (Ultra 5 225U, 16GB, 512GB, WUXGA)",  # specs in brackets stay
    "Apple Watch Ultra 3 GPS + Cellular 49mm",                                     # no type word in front
    "Tai nghe Bluetooth Nothing Ear (a)",                                           # "(a)" is the model
])
def test_model_information_is_kept(name):
    assert display_name(name).endswith(name.split(" ")[-1])
    assert "Tai nghe" not in display_name(name)


def test_nothing_left_keeps_the_shop_name():
    assert display_name("Tai nghe") == "Tai nghe"
    assert display_name("Tai nghe Bluetooth") == "Tai nghe Bluetooth"
    assert display_name("") == ""


def test_decomposed_unicode_is_matched():
    import unicodedata
    assert display_name(unicodedata.normalize("NFD", "Tai nghe nhét tai Samsung IA500")) == "Samsung IA500"


def test_parser_stores_display_name_and_keeps_full_name():
    full = "Tai nghe chụp tai Sony WH-ULT900N (Đen)"
    product = parse_product_data({"name": full, "url": "u", "platform": "p", "category": "Tai nghe",
                                  "final_price": 1, "original_price": 1})["product"]
    assert product.name == full and product.display_name == "Sony WH-ULT900N"


def test_backfill_fills_only_missing_rows():
    from sqlalchemy import create_engine, text
    from tools.display_names import fill, pending
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE product (id INTEGER PRIMARY KEY, name TEXT, display_name TEXT)"))
        conn.execute(text("INSERT INTO product VALUES (1, 'Tai nghe nhét tai Samsung IA500', NULL),"
                          " (2, 'Laptop HP 245 G10', 'kept')"))
        assert fill(conn, pending(conn)) == 1
        rows = dict(conn.execute(text("SELECT id, display_name FROM product")).all())
        names = dict(conn.execute(text("SELECT id, name FROM product")).all())
    assert rows == {1: "Samsung IA500", 2: "kept"}
    assert names[1] == "Tai nghe nhét tai Samsung IA500"
