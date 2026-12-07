"""The has_specs flag and filter (T1 left it for T7): true only when product_spec has rows for the
product; on a database made before T7 (no product_spec table) nothing has specs and nothing breaks."""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.modules.setdefault("sqlmodel", types.SimpleNamespace(Session=None, text=None))
sys.modules.setdefault("green_score", types.SimpleNamespace(green_score=None, parse_references=None))

import pytest  # noqa: E402

import search_api  # noqa: E402


class _Result:
    def __init__(self, first):
        self.first = first

    def one(self):
        return (self.first,)

    def all(self):
        return []

    def mappings(self):
        return self


class _Session:
    def __init__(self, sql, table):
        self.sql, self.table = sql, table

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def exec(self, stmt, params=None):
        self.sql.append(stmt)
        return _Result(self.table if stmt == search_api.SPEC_TABLE else 0)


def _run(monkeypatch, table, **kwargs):
    sql: list[str] = []
    monkeypatch.setattr(search_api, "Session", lambda engine: _Session(sql, table))
    monkeypatch.setattr(search_api, "text", lambda s: s)
    result = search_api.search(engine=None, **kwargs)
    return result, sql


def _select(sql):
    return next(s for s in sql if "LIMIT :limit" in s)


def test_filter_uses_the_spec_table(monkeypatch):
    result, sql = _run(monkeypatch, True, category="laptops", has_specs=True)
    assert search_api.HAS_SPECS_SQL in _select(sql).split("WHERE", 1)[1]
    assert f"{search_api.HAS_SPECS_SQL} AS has_specs" in _select(sql)
    assert result["filters"]["has_specs"] is True and "_spec_table" not in result["filters"]


def test_before_t7_nothing_has_specs(monkeypatch):
    result, sql = _run(monkeypatch, False, has_specs=True)
    assert "product_spec s" not in _select(sql)          # the missing table is never named
    assert "FALSE AS has_specs" in _select(sql) and "AND FALSE" in _select(sql)


def test_no_filter_by_default(monkeypatch):
    _, sql = _run(monkeypatch, True, category="laptops")
    where = _select(sql).split("WHERE", 1)[1]
    assert search_api.HAS_SPECS_SQL not in where.split("ORDER BY")[0]


@pytest.fixture
def _no_score(monkeypatch):
    monkeypatch.setattr(search_api, "green_score", lambda *a, **k: None)
    monkeypatch.setattr(search_api, "parse_references", lambda *a, **k: [])


ROW = {"id": 1, "name": "Laptop X", "display_name": "X", "product_url": "u", "final_price": 1.0, "original_price": None,
       "product_rating": None, "review_count": None, "co2e_kg": None, "co2e_source": None, "co2e_confidence": None,
       "co2e_category": None, "co2e_references": None, "category": "laptops", "platform": "p", "image_url": None}


def test_card_flag(_no_score):
    assert search_api.card({**ROW, "has_specs": True})["has_specs"] is True
    assert search_api.card(dict(ROW))["has_specs"] is False
