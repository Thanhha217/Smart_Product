"""Fixes from the first staging crawl on an empty stack (07/12/2026, GPU host):
1. the shop consumers shared one Kafka group and never settled on a fresh Kafka;
2. two threads created the same category and one message was lost (UniqueViolation);
3. messages that arrived while clip-provider was still downloading its model were skipped;
4. the price string "0" was not recognised as "no price".
"""
import os
import tempfile
import threading

import pytest
import requests

os.environ.setdefault("FAISS_INDEX_PATH", os.path.join(tempfile.gettempdir(), "t_fresh", "p.faiss"))
os.environ.setdefault("FAISS_IMAGE_INDEX_PATH", os.path.join(tempfile.gettempdir(), "t_fresh", "i.faiss"))

from kafka.errors import NoBrokersAvailable  # noqa: E402

from data.process import data_transformer  # noqa: E402
from data.process.data_parser import parse_product_data, price_or_none  # noqa: E402
from worker import etl_worker  # noqa: E402

MESSAGE = {"name": "Xiaomi 15T", "url": "https://cellphones.com.vn/xiaomi-15t.html", "platform": "CellphoneS",
           "seller": "CellphoneS", "category": "Điện thoại"}


# ---- 4. prices ----

@pytest.mark.parametrize("value, expected", [
    ("1690000", 1690000.0), (1690000, 1690000.0), ("1,690,000", 1690000.0),
    ("0", None), (0, None), ("", None), (None, None), ("-5", None), ("liên hệ", None),
])
def test_price_or_none(value, expected):
    assert price_or_none(value) == expected


def test_string_zero_prices_are_skipped_not_stored_as_zero():
    assert parse_product_data({**MESSAGE, "original_price": "0", "final_price": "0"}) is None


def test_one_missing_price_takes_the_other():
    product = parse_product_data({**MESSAGE, "original_price": "0", "final_price": "1590000"})["product"]
    assert (product.original_price, product.final_price) == (1590000.0, 1590000.0)
    product = parse_product_data({**MESSAGE, "original_price": "1690000", "final_price": "1590000"})["product"]
    assert (product.original_price, product.final_price) == (1690000.0, 1590000.0)


# ---- 2. concurrent category creation ----

@pytest.fixture()
def db(tmp_path):
    from sqlmodel import SQLModel, create_engine
    from data.schemes.category import Category
    engine = create_engine(f"sqlite:///{tmp_path / 'c.db'}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine, tables=[Category.__table__])
    return engine


def _category():
    from data.schemes.category import Category
    return Category(slug="smartphones", name="Smartphones")


def test_threads_creating_the_same_category_share_one_row(db):
    from sqlmodel import Session, select
    from data.process.data_loader import get_or_create
    from data.schemes.category import Category
    ids, errors, start = [], [], threading.Barrier(5)

    def run():
        start.wait()
        try:
            with Session(db) as session:
                ids.append(get_or_create(session, _category(), unique_column="slug").id)
        except Exception as error:  # the bug: UniqueViolation in one thread
            errors.append(error)

    threads = [threading.Thread(target=run) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == [] and len(set(ids)) == 1
    with Session(db) as session:
        assert len(session.exec(select(Category)).all()) == 1


def test_row_created_by_another_process_is_reused(db):
    """SELECT saw nothing, then another worker inserted the row before our INSERT."""
    from sqlmodel import Session
    from data.process.data_loader import get_or_create
    with Session(db) as other:
        other.add(_category())
        other.commit()

    class StaleFirstRead(Session):
        reads = 0

        def exec(self, statement, *args, **kwargs):
            StaleFirstRead.reads += 1
            result = super().exec(statement, *args, **kwargs)
            if StaleFirstRead.reads == 1:
                return type("Empty", (), {"first": lambda self: None})()
            return result

    with StaleFirstRead(db) as session:
        row = get_or_create(session, _category(), unique_column="slug")
    assert row.slug == "smartphones" and row.id is not None


# ---- 1. Kafka on a fresh stack ----

class FakeAdmin:
    created = []

    def __init__(self, existing=(), fail_times=0, **_):
        self.existing = set(existing)

    def list_topics(self):
        return list(self.existing)

    def create_topics(self, topics):
        FakeAdmin.created.extend(t.name for t in topics)

    def close(self):
        pass


def test_missing_topics_are_created_before_subscribing():
    FakeAdmin.created = []
    made = etl_worker.ensure_topics("kafka:9092", ["fpt_topic", "tgdd_topic"],
                                    admin_factory=lambda **kw: FakeAdmin(existing={"fpt_topic"}, **kw))
    assert made == ["tgdd_topic"] and FakeAdmin.created == ["tgdd_topic"]


def test_each_topic_gets_its_own_consumer_group():
    seen = {}

    def consumer(topic, **kwargs):
        seen[topic] = kwargs["group_id"]
        return object()

    for topic in ("fpt_topic", "cellphone_s_topic"):
        etl_worker.create_worker_for_shop("kafka:9092", topic, consumer_factory=consumer,
                                          admin_factory=lambda **kw: FakeAdmin(existing={topic}))
    assert seen == {"fpt_topic": "etl-worker-fpt_topic", "cellphone_s_topic": "etl-worker-cellphone_s_topic"}
    assert len(set(seen.values())) == 2


def test_waits_for_the_broker_instead_of_crashing():
    calls, sleeps = [], []

    def action():
        calls.append(1)
        if len(calls) < 3:
            raise NoBrokersAvailable()
        return "ok"

    assert etl_worker._retry(action, "test", wait_s=60, sleep=sleeps.append) == "ok"
    assert len(calls) == 3 and sleeps == [2.0, 4.0]


def test_gives_up_on_the_broker_after_the_deadline():
    def action():
        raise NoBrokersAvailable()

    with pytest.raises(NoBrokersAvailable):
        etl_worker._retry(action, "test", wait_s=0, sleep=lambda s: None)


# ---- 3. clip-provider still loading ----

class Response:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        return self.body


def _poster(*outcomes):
    outcomes = list(outcomes)

    def post(url, json):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    return post


def test_message_waits_while_clip_is_down():
    sleeps = []
    post = _poster(requests.ConnectionError(), Response(503), Response(200, [0.1, 0.2]))
    out = data_transformer._post_to_clip_provider("/encode-text", {"text": "x"}, wait_s=600,
                                                  sleep=sleeps.append, post=post)
    assert out == [0.1, 0.2] and sleeps == [5.0, 10.0]


def test_clip_gives_up_after_the_deadline():
    with pytest.raises(RuntimeError, match="unavailable"):
        data_transformer._post_to_clip_provider("/encode-text", {}, wait_s=0, sleep=lambda s: None,
                                                post=_poster(requests.ConnectionError()))


def test_a_real_request_error_is_not_retried():
    with pytest.raises(requests.HTTPError):
        data_transformer._post_to_clip_provider("/encode-text", {}, wait_s=600, sleep=lambda s: None,
                                                post=_poster(Response(422)))
