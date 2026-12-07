"""tools.drop_products: explicit ids only, backup first, images go too, test orders are protected."""
import datetime as dt

import pytest
from sqlalchemy import create_engine, text

from tools import drop_products


@pytest.fixture()
def conn():
    engine = create_engine("sqlite://")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE category (id INTEGER PRIMARY KEY, slug TEXT)"))
        c.execute(text("CREATE TABLE product (id INTEGER PRIMARY KEY, name TEXT, category_id INT, product_url TEXT)"))
        c.execute(text("CREATE TABLE image (id INTEGER PRIMARY KEY, product_id INT, image_url TEXT)"))
        c.execute(text("CREATE TABLE test_order_item (id INTEGER PRIMARY KEY, product_id TEXT)"))
        c.execute(text("INSERT INTO category VALUES (1, 'laptops'), (2, 'uncategorized')"))
        c.execute(text("INSERT INTO product VALUES (243, 'Dán màn hình laptop Kasr', 1, 'a'),"
                       " (638, 'Máy đọc sách New Kindle 2024', 2, 'b'), (300, 'Laptop HP 250R G10', 1, 'c')"))
        c.execute(text("INSERT INTO image VALUES (1, 243, 'x'), (2, 243, 'y'), (3, 638, 'z'), (4, 300, 'w')"))
        yield c


def test_drops_only_the_listed_products_and_their_images(conn):
    assert drop_products.drop(conn, [243, 638]) == {"products_removed": 2, "images_removed": 3, "specs_removed": 0}
    assert [r.id for r in conn.execute(text("SELECT id FROM product"))] == [300]
    assert [r.product_id for r in conn.execute(text("SELECT product_id FROM image"))] == [300]


def test_unknown_id_stops_everything(conn):
    with pytest.raises(SystemExit, match="not in the product table"):
        drop_products.drop(conn, [243, 999])
    assert conn.execute(text("SELECT count(*) FROM product")).scalar() == 3


def test_product_in_a_test_order_is_not_removed(conn):
    conn.execute(text("INSERT INTO test_order_item VALUES (1, '243')"))
    with pytest.raises(SystemExit, match="test orders"):
        drop_products.drop(conn, [243])


def test_apply_without_todays_backup_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="backup-confirmed"):
        drop_products.main(["--ids", "243", "--apply"])
    old = tmp_path / "2026-01-01_staging_before_drop.dump"
    old.write_bytes(b"x")
    with pytest.raises(SystemExit, match="not dated"):
        drop_products.main(["--ids", "243", "--apply", "--backup-confirmed", old.name, "--backup-dir", str(tmp_path)])
    assert dt.date.today().isoformat() not in old.name
