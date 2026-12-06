"""T4: duplicates removed, price 0 -> NULL, unique indexes, and the loader no longer creates duplicates."""
import datetime as dt
import json
import os
import tempfile

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel

_TMP = tempfile.mkdtemp()
os.environ.setdefault("FAISS_INDEX_PATH", os.path.join(_TMP, "products.faiss"))
os.environ.setdefault("FAISS_IMAGE_INDEX_PATH", os.path.join(_TMP, "images.faiss"))

import data  # noqa: E402,F401  (registers every table on SQLModel.metadata)
from data.schemes.product import Product  # noqa: E402
from tools import clean_db  # noqa: E402

A = "https://cellphones.com.vn/a.html"
B = "https://cellphones.com.vn/b.html"


def _product(conn, pid, url, price, scraped, platform=1, original=None):
    conn.execute(text(
        "INSERT INTO product (id, name, product_url, original_price, final_price, description, scraped_at, "
        "raw_category, platform_id, seller_id, return_policy_id, category_id) "
        "VALUES (:id, 'x', :url, :op, :fp, '', :s, '', :pl, 1, 1, 1)"),
        {"id": pid, "url": url, "op": price if original is None else original, "fp": price, "s": scraped, "pl": platform})


@pytest.fixture
def engine():
    eng = create_engine("sqlite://")
    SQLModel.metadata.create_all(eng)
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE test_order_item (id INTEGER PRIMARY KEY, order_id TEXT, product_id TEXT, quantity INTEGER)"))
        conn.execute(text("CREATE TABLE assistant_page (id TEXT PRIMARY KEY, product_ids TEXT)"))
        _product(conn, 1, A, 0, 300)          # newest but no price
        _product(conn, 2, A, 100, 200)        # newest with a price -> kept
        _product(conn, 3, A, 90, 100)         # older
        _product(conn, 4, A, 50, 100, platform=2)   # same URL on another platform: a different product
        _product(conn, 5, B, 0, 100, original=0)    # only row, no price
        conn.execute(text("INSERT INTO image (id, image_url, product_id) VALUES "
                          "(1, 'u1', 3), (2, 'u2', 2), (3, 'u2', 2), (4, 'u2', 1)"))
        conn.execute(text("INSERT INTO test_order_item (id, order_id, product_id, quantity) VALUES (1, 'o', '3', 1), (2, 'o', '5', 1)"))
        conn.execute(text("INSERT INTO assistant_page (id, product_ids) VALUES ('p', :ids)"), {"ids": json.dumps(["1", "3", "4"])})
    return eng


def test_audit_counts_duplicates_and_missing_prices(engine):
    with engine.connect() as conn:
        a = clean_db.audit(conn)
    assert (a["rows"], a["unique_url_platform"], a["duplicate_rows"]) == (5, 3, 2)
    assert a["no_price"] == 2 and a["duplicate_image_rows"] == 1


def test_keeps_the_most_recent_row_that_has_a_price(engine):
    with engine.connect() as conn:
        assert clean_db.duplicate_map(conn) == {1: 2, 3: 2}


def test_apply_merges_duplicates_and_moves_their_references(engine):
    with engine.begin() as conn:
        changes = clean_db.apply(conn)
    assert changes["duplicates_dropped"] == 2 and changes["order_lines_remapped"] == 1
    with engine.connect() as conn:
        assert [r.id for r in conn.execute(text("SELECT id FROM product ORDER BY id"))] == [2, 4, 5]
        # u1 moved from dropped row 3, the three u2 copies became one
        assert sorted(conn.execute(text("SELECT image_url FROM image WHERE product_id = 2")).scalars()) == ["u1", "u2"]
        assert list(conn.execute(text("SELECT product_id FROM test_order_item ORDER BY id")).scalars()) == ["2", "5"]
        assert json.loads(conn.execute(text("SELECT product_ids FROM assistant_page")).scalar()) == ["2", "4"]


def test_price_zero_becomes_null_not_a_price(engine):
    with engine.begin() as conn:
        clean_db.apply(conn)
    with engine.connect() as conn:
        row = conn.execute(text("SELECT final_price, original_price FROM product WHERE id = 5")).one()
        assert row.final_price is None and row.original_price is None
        assert clean_db.audit(conn)["price_zero"] == 0


def test_after_apply_the_same_page_cannot_be_stored_twice(engine):
    with engine.begin() as conn:
        clean_db.apply(conn)
    with engine.connect() as conn:
        after = clean_db.audit(conn)
        assert after["duplicate_rows"] == 0 and after["duplicate_image_rows"] == 0
        assert {"ux_product_url_platform", "ux_image_product_url"} <= set(after["indexes"])
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            _product(conn, 9, A, 120, 400)


def test_apply_twice_changes_nothing_more(engine):
    with engine.begin() as conn:
        clean_db.apply(conn)
    with engine.begin() as conn:
        again = clean_db.apply(conn)
    assert again["duplicates_dropped"] == 0 and again["final_price_to_null"] == 0


def test_apply_needs_a_backup_dated_today(tmp_path):
    today = dt.date(2026, 12, 6)
    with pytest.raises(SystemExit):
        clean_db.check_backup("2026-12-06_before_t4.dump", today, tmp_path)          # missing
    (tmp_path / "2026-12-05_before_t4.dump").write_bytes(b"x")
    with pytest.raises(SystemExit):
        clean_db.check_backup("2026-12-05_before_t4.dump", today, tmp_path)          # not today's
    (tmp_path / "2026-12-06_empty.dump").write_bytes(b"")
    with pytest.raises(SystemExit):
        clean_db.check_backup("2026-12-06_empty.dump", today, tmp_path)              # empty
    (tmp_path / "2026-12-06_before_t4.dump").write_bytes(b"PGDMP")
    assert clean_db.check_backup("2026-12-06_before_t4.dump", today, tmp_path).name == "2026-12-06_before_t4.dump"


def test_apply_without_backup_is_refused(monkeypatch):
    monkeypatch.setenv("POSTGRES_URL", "sqlite://")
    with pytest.raises(SystemExit):
        clean_db.main(["--apply"])


def test_loader_updates_a_recrawled_page_instead_of_adding_a_row(engine):
    from data.process.data_loader import get_or_create_product
    with Session(engine) as session:
        first, created = get_or_create_product(session, Product(
            name="n", product_url="https://x/1", original_price=10, final_price=10, description="",
            scraped_at=1.0, platform_id=7, seller_id=1, return_policy_id=1, category_id=1), 7)
        again, created_again = get_or_create_product(session, Product(
            name="n", product_url="https://x/1", original_price=12, final_price=9, description="",
            scraped_at=2.0, platform_id=7, seller_id=1, return_policy_id=1, category_id=1), 7)
        assert created and not created_again and again.id == first.id and again.final_price == 9
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM product WHERE product_url = 'https://x/1'")).scalar() == 1

