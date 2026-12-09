"""Find page search no longer answers a reasonable query with nothing (T18b).

Parser: the first product noun wins, the other categories' words and shopping qualifiers are not
name words, accents never matter. search_api: with relax=true, too few exact matches widen the words
by one reported rule, exact matches first, filters kept, nothing pinned; without relax nothing changes.
"""
import re
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.modules.setdefault("sqlmodel", types.SimpleNamespace(Session=None, text=None))
sys.modules.setdefault("green_score", types.SimpleNamespace(green_score=None, parse_references=None))

import pytest  # noqa: E402

import search_api  # noqa: E402
from search_query import parse_query  # noqa: E402


# ---------------------------------------------------------------- parser

def test_first_product_noun_wins_over_attribute_words():
    q = parse_query("laptop màn hình oled")
    assert (q.category, q.terms, q.ignored) == ("laptops", ["oled"], ["man hinh"])
    q = parse_query("4k monitor for macbook")
    assert (q.category, q.terms, q.ignored) == ("monitors", ["4k"], ["macbook"])
    q = parse_query("tai nghe cho iphone")
    assert (q.category, q.terms, q.ignored) == ("headphones", [], ["iphone"])


def test_product_line_of_the_chosen_category_stays_a_term():
    assert parse_query("điện thoại iphone 15").terms == ["iphone", "15"]
    assert parse_query("tai nghe airpods pro").terms == ["airpods", "pro"]
    q = parse_query("samsung galaxy tab s9")
    assert (q.category, q.brand, q.terms) == ("tablets", "Samsung", ["galaxy", "tab", "s9"])


def test_same_place_longest_word_wins():
    q = parse_query("đồng hồ thông minh garmin")
    assert (q.category, q.brand, q.terms, q.ignored) == ("smartwatches", "Garmin", [], [])


def test_shopping_qualifiers_are_not_name_words():
    q = parse_query("điện thoại samsung chính hãng")
    assert (q.category, q.brand, q.terms, q.ignored) == ("smartphones", "Samsung", [], ["chinh hang"])
    assert parse_query("samsung s24 ultra trả góp").terms == ["s24", "ultra"]
    q = parse_query("premium flagship smartphone")
    assert (q.category, q.terms) == ("smartphones", [])


@pytest.mark.parametrize("accented, plain", [
    ("điện thoại samsung chính hãng", "dien thoai samsung chinh hang"),
    ("máy tính bảng pin trâu", "may tinh bang pin trau"),
    ("tai nghe chống ồn sony", "tai nghe chong on sony"),
    ("đồng hồ thông minh dưới 5 triệu", "dong ho thong minh duoi 5 trieu"),
])
def test_accents_never_change_the_reading(accented, plain):
    assert parse_query(accented).to_dict() | {"raw": ""} == parse_query(plain).to_dict() | {"raw": ""}


def test_accessory_queries_are_flagged_and_bare_portable_is_not_a_laptop():
    for text in ("bao da ipad air", "usb c hub for laptop", "anker power bank", "loa bluetooth bass mạnh",
                 "phụ kiện điện thoại giá sỉ", "tempered glass screen protector"):
        assert parse_query(text).accessory, text
    for text in ("máy tính bảng pin trâu", "laptop gaming", "tai nghe gaming có mic", "laptop ram 16gb"):
        assert not parse_query(text).accessory, text
    assert parse_query("portable ssd 1tb").category is None


# ---------------------------------------------------------------- helpers

def test_whole_word_rule():
    rx = re.compile(search_api._word_re("16"))
    assert rx.search("dien thoai iphone 16 pro max")
    assert not rx.search("laptop dell 16gb/512gb")
    assert re.search(search_api._word_re("i7"), "laptop (i7-13620h, 16gb)")
    assert not search_api.relax_word("do") and not search_api.relax_word("on")
    assert search_api.relax_word("i7") and search_api.relax_word("4k") and search_api.relax_word("oled")


# ---------------------------------------------------------------- search_api with a fake database

class _Result:
    def __init__(self, value, rows=()):
        self.value, self.rows = value, list(rows)

    def one(self):
        return (self.value,)

    def all(self):
        return self.rows

    def mappings(self):
        return self


class _Session:
    """Counts: exact rule -> exact, widened rule (a whole-word test on the name) -> some, no words -> scope."""

    def __init__(self, sql, exact, some, scope, spec_rows=()):
        self.sql, self.exact, self.some, self.scope, self.spec_rows = sql, exact, some, scope, spec_rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def exec(self, stmt, params=None):
        self.sql.append((stmt, dict(params or {})))
        if stmt == search_api.SPEC_TABLE:
            return _Result(True)
        if stmt.startswith("SELECT DISTINCT s.product_id"):
            return _Result(0, [(i,) for i in self.spec_rows])
        if stmt.startswith("SELECT count(*)"):
            if "~ :w" in stmt:
                return _Result(self.some)
            if "LIKE :t" in stmt:
                return _Result(self.exact)
            return _Result(self.scope)
        return _Result(0)


def _run(monkeypatch, q, exact, some, scope, **kwargs):
    sql = []
    monkeypatch.setattr(search_api, "Session", lambda engine: _Session(sql, exact, some, scope))
    monkeypatch.setattr(search_api, "text", lambda s: s)
    return search_api.search(engine=None, q=q, **kwargs), sql


def _select(sql):
    return next(s for s in sql if "LIMIT :limit" in s[0])


_PARTS = re.compile(r"\n\s*WHERE (.+?)\n\s*ORDER BY (.+?)\n\s*LIMIT :limit", re.S)


def _where_order(stmt):
    return _PARTS.search(stmt).groups()


def test_without_relax_nothing_changes(monkeypatch):
    # the assistant (data_client.browse / understand) and MCP never send relax: same results as before
    result, sql = _run(monkeypatch, "apple watch series 10", exact=0, some=7, scope=20)
    assert result["understood"]["relaxed"] is None and result["total"] == 0
    stmt, _ = _select(sql)
    assert "~ :w" not in stmt and "LIKE :t0" in stmt and "LIKE :t1" in stmt
    assert {"drop": "term", "value": "10", "count": 0} not in result["relaxations"]


def test_some_words_rule(monkeypatch):
    result, sql = _run(monkeypatch, "apple watch series 10", exact=0, some=7, scope=20, relax=True)
    rel = result["understood"]["relaxed"]
    assert rel["rule"] == "some_words" and rel["exact_total"] == 0 and rel["min_exact"] == search_api.MIN_EXACT
    assert result["total"] == 7
    stmt, params = _select(sql)
    where, order = _where_order(stmt)
    # the category and brand filters stay; the words become "exact OR any whole word"
    assert "c.slug = :category" in where and ":brand_re" in where and " OR " in where
    assert params["category"] == "smartwatches" and params["w1"] == search_api._word_re("10")
    # exact matches first, then the number of words found, then the usual relevance order; no id pinned
    assert order.strip().startswith("CASE WHEN (unaccent(lower(p.name)) LIKE :t0 AND")
    assert ") DESC, CASE WHEN :phrase" in order
    assert "CASE p.id" not in order and "p.id = " not in order
    assert order.strip().endswith("p.id")


def test_no_words_rule_keeps_the_category(monkeypatch):
    result, sql = _run(monkeypatch, "điện thoại dung lượng lớn", exact=0, some=0, scope=138, relax=True)
    rel = result["understood"]["relaxed"]
    assert rel["rule"] == "no_words" and result["total"] == 138
    assert rel["unmatched"] == ["dung", "luong", "lon"]
    stmt, _ = _select(sql)
    where, _ = _where_order(stmt)
    assert "LIKE :t" not in where and "~ :w" not in where and "c.slug = :category" in where


def test_relaxation_buttons_still_undo_the_exact_search(monkeypatch):
    result, sql = _run(monkeypatch, "apple watch series 10", exact=0, some=7, scope=20, relax=True)
    # every count behind a button was made with the exact (all words) rule
    first_select = next(i for i, (s, _) in enumerate(sql) if "LIMIT :limit" in s)
    button_counts = [s for s, p in sql[first_select:] if s.startswith("SELECT count(*)") and "~ :w" in s]
    assert button_counts == [] or all("LIKE :t" in s for s in button_counts)


@pytest.mark.parametrize("q, exact", [
    ("laptop gaming", 18),                   # enough exact matches
    ("mechanical gaming keyboard", 0),       # no category / brand to stay inside
    ("usb c hub for laptop", 0),             # an accessory: never widened into laptops
    ("laptop dưới 20 triệu", 0),             # no words to widen
])
def test_no_widening(monkeypatch, q, exact):
    result, sql = _run(monkeypatch, q, exact=exact, some=50, scope=132, relax=True)
    assert result["understood"]["relaxed"] is None
    assert "~ :w" not in _select(sql)[0]


def test_spec_row_with_every_word_counts(monkeypatch):
    sql = []
    monkeypatch.setattr(search_api, "Session", lambda engine: _Session(sql, 0, 15, 124, spec_rows=[5, 9]))
    monkeypatch.setattr(search_api, "text", lambda s: s)
    result = search_api.search(engine=None, q="smartwatch đo huyết áp", relax=True)
    spec_sql = [(s, p) for s, p in sql if s.startswith("SELECT DISTINCT s.product_id")]
    assert len(spec_sql) == 1
    stmt, params = spec_sql[0]
    # all three words must be in the same spec row
    assert stmt.count("~ :r") == 3 and " AND " in stmt
    assert params["r1"] == search_api._word_re("huyet")
    sel, sel_params = _select(sql)
    assert "p.id = ANY(:spec_ids)" in sel and sel_params["spec_ids"] == [5, 9]
    assert result["understood"]["relaxed"]["spec_row"] is True


def test_response_shape_unchanged(monkeypatch):
    result, _ = _run(monkeypatch, "iphone 16 pro max", exact=1, some=35, scope=138, relax=True)
    for key in ("query", "understood", "unsupported", "filters", "sort", "effective_sort", "page", "page_size",
                "total", "items", "facets", "relaxations"):
        assert key in result
    for key in ("category", "brand", "min_price", "max_price", "eco", "terms"):
        assert key in result["understood"]
    assert "term_mode" not in result["filters"] and "spec_ids" not in result["filters"]
