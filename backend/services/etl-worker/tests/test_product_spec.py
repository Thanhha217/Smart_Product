"""T7: spec rows sent by the crawler are stored per product, with their source page and date."""
import os
import tempfile

os.environ.setdefault("FAISS_INDEX_PATH", os.path.join(tempfile.gettempdir(), "t_spec", "p.faiss"))
os.environ.setdefault("FAISS_IMAGE_INDEX_PATH", os.path.join(tempfile.gettempdir(), "t_spec", "i.faiss"))

import pytest  # noqa: E402
from sqlmodel import Session, SQLModel, select  # noqa: E402

from data import engine  # noqa: E402
from data.process.data_parser import parse_product_data, parse_specs  # noqa: E402
from data.schemes.product_spec import ProductSpec  # noqa: E402

URL = "https://www.thegioididong.com/laptop/hp-245-g10-r5-b8pf9at"
MESSAGE = {"name": "Laptop HP 245 G10 R5 7530U", "url": URL, "platform": "Thế Giới Di Động", "seller": "TGDĐ",
           "category": "Laptop", "final_price": "10990000", "original_price": "12990000", "scraped_at": 1796688000.0,
           "specs": [{"group": "Bộ nhớ RAM, Ổ cứng", "key": "RAM", "value": "8 GB"},
                     {"group": None, "key": "Khối lượng máy", "value": "Nặng 1.36 kg"},
                     {"group": "Màn hình", "key": "Tấm nền", "value": ""},          # empty value: dropped
                     "not a spec"]}


def test_parse_specs_keeps_the_shop_words_and_the_source():
    rows = parse_specs(MESSAGE)
    assert [(r.group_name, r.spec_key, r.spec_value) for r in rows] == [
        ("Bộ nhớ RAM, Ổ cứng", "RAM", "8 GB"), (None, "Khối lượng máy", "Nặng 1.36 kg")]
    assert all(r.source_url == URL and r.scraped_at.year == 2026 for r in rows)


def test_message_without_specs_gives_none():
    assert parse_specs({"url": URL}) == [] and parse_product_data({**MESSAGE, "specs": None})["specs"] == []


@pytest.fixture()
def db():
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    yield
    SQLModel.metadata.drop_all(engine)


def _stored():
    with Session(engine) as s:
        return sorted((r.spec_key, r.spec_value) for r in s.exec(select(ProductSpec)).all())


def test_recrawl_replaces_the_specs_and_an_empty_crawl_keeps_them(db):
    from data.process.data_loader import load_data_into_database
    vector = ([0.1] * 512, [])
    load_data_into_database(parse_product_data(MESSAGE), vector)
    assert _stored() == [("Khối lượng máy", "Nặng 1.36 kg"), ("RAM", "8 GB")]

    newer = {**MESSAGE, "specs": [{"group": "Bộ nhớ RAM, Ổ cứng", "key": "RAM", "value": "16 GB"}]}
    load_data_into_database(parse_product_data(newer), vector)
    assert _stored() == [("RAM", "16 GB")]

    load_data_into_database(parse_product_data({**MESSAGE, "specs": []}), vector)   # old crawler / no table
    assert _stored() == [("RAM", "16 GB")]
