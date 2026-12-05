"""The default search order comes from the data only: no product id is ever pinned to the front."""
import importlib
import re
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.modules.setdefault("sqlmodel", types.SimpleNamespace(Session=None, text=None))
sys.modules.setdefault("green_score", types.SimpleNamespace(green_score=None, parse_references=None))

ORDER_BY = re.compile(r"\n\s*ORDER BY (.+?)\s+LIMIT :limit", re.S)


class _Result:
    def one(self):
        return (0,)

    def all(self):
        return []

    def mappings(self):
        return self


class _Session:
    def __init__(self, sql):
        self.sql = sql

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def exec(self, stmt, params=None):
        self.sql.append(stmt)
        return _Result()


def _order_clause(monkeypatch, search_api, **kwargs) -> str:
    sql: list[str] = []
    monkeypatch.setattr(search_api, "Session", lambda engine: _Session(sql))
    monkeypatch.setattr(search_api, "text", lambda s: s)
    search_api.search(engine=None, **kwargs)
    clauses = [m.group(1) for s in sql if (m := ORDER_BY.search(s))]
    assert len(clauses) == 1
    return clauses[0]


def _assert_id_only_breaks_ties(order: str) -> None:
    assert "CASE p.id" not in order
    terms = [t.strip() for t in order.split(",")]
    assert terms[-1] == "p.id"
    assert "p.id" not in terms[:-1]


def test_pin_variable_has_no_effect(monkeypatch):
    monkeypatch.setenv("DEMO_PINNED_IDS", "660,718,823,287,640")
    import search_api
    search_api = importlib.reload(search_api)
    assert not hasattr(search_api, "DEMO_PINNED")
    for name, order in search_api.SORTS.items():
        if order:
            assert "CASE p.id" not in order, name
            assert "660" not in order, name


def test_relevance_order_uses_id_only_as_last_tie_breaker(monkeypatch):
    import search_api
    _assert_id_only_breaks_ties(_order_clause(monkeypatch, search_api, category="laptops"))


def test_complete_order_uses_id_only_as_last_tie_breaker(monkeypatch):
    import search_api
    order = _order_clause(monkeypatch, search_api, sort="complete")
    assert "CASE p.id" not in order
    assert order.rstrip().endswith("p.id")
