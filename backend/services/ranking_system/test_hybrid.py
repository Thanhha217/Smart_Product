"""Hybrid ranker wiring (RANKER_MODE): default stays the current FAISS ranker, db-search failures
fall back to FAISS, the 11-feature matrix matches training, and a waived human check is recorded.
Runs without catboost, faiss, a database or db-search."""
import json
import math
import sys
import types
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.modules.setdefault("catboost", types.SimpleNamespace())

import hybrid_retrieval as hr  # noqa: E402
from evaluation.gate import HUMAN_CHECK_SKIPPED, replacement_decision  # noqa: E402
from evaluation.llm_judge import _cache_key  # noqa: E402
from evaluation.train_ranker import build_matrix  # noqa: E402


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def _fake_get(pages_by_params):
    """requests.get stand-in: returns items keyed by the 'q'/'category' param; records calls."""
    calls = []

    def get(url, params=None, timeout=None):
        calls.append(dict(params))
        if params.get("page_size") == 1:
            return _Resp({"items": [], "understood": {"category": "laptop", "brand": None}})
        key = params.get("q") or f"category={params.get('category')}"
        return _Resp({"items": [{"product_id": i} for i in pages_by_params.get(key, [])]})
    get.calls = calls
    return get


# ---- mode switch -----------------------------------------------------------------------------

def test_default_mode_keeps_the_current_faiss_ranker():
    assert hr.ranker_mode({}) == "faiss"
    assert hr.ranker_mode({"RANKER_MODE": ""}) == "faiss"
    assert hr.ranker_mode({"RANKER_MODE": " Hybrid "}) == "hybrid"
    assert hr.ranker_mode({"RANKER_MODE": "bm25"}) == "faiss"      # unknown value never changes the site


def test_env_dev_ships_with_the_faiss_ranker():
    env = (Path(__file__).resolve().parents[2] / ".env.dev").read_text(encoding="utf-8")
    assert 'RANKER_MODE="faiss"' in env


# ---- lexical candidates ----------------------------------------------------------------------

def test_lexical_uses_the_text_search_first():
    get = _fake_get({"laptop dell": [5, 3, 9]})
    assert hr.lexical_ids("laptop dell", 50, get) == ([5, 3, 9], "query")
    assert get.calls[0]["has_price"] == "true"


def test_lexical_falls_back_to_understood_category_when_text_search_is_empty():
    get = _fake_get({"category=laptop": [7, 8]})
    assert hr.lexical_ids("máy tính xách tay giá rẻ", 50, get) == ([7, 8], "understood_only")
    assert "q" not in get.calls[-1]


def test_lexical_pages_until_n_and_truncates():
    get = _fake_get({"tai nghe": list(range(1, hr.PAGE_SIZE + 1))})
    ids, _ = hr.lexical_ids("tai nghe", 10, get)
    assert ids == list(range(1, 11))


def test_db_search_failure_falls_back_to_faiss_only():
    def broken(*a, **k):
        raise ConnectionError("db-search down")
    assert hr.safe_lexical_ids("laptop", 50, broken) == ([], "error")
    assert hr.fuse([4, 2, 1], []) == [4, 2, 1]                     # FAISS order preserved


def test_fuse_rewards_products_found_by_both_and_caps_the_pool():
    fused = hr.fuse([1, 2, 3], [3, 4], pool=3)
    assert fused[0] == 3 and len(fused) == 3


# ---- features ----------------------------------------------------------------------------------

def test_cosine_is_nan_for_products_without_a_vector():
    class Index:
        def reconstruct(self, pid):
            if pid == 2:
                raise RuntimeError("not in index")
            return np.array([3.0, 4.0])
    assert math.isclose(hr.cosine(Index(), np.array([0.6, 0.8]), 1), 1.0)
    assert math.isnan(hr.cosine(Index(), np.array([0.6, 0.8]), 2))


def test_hybrid_features_are_7_base_plus_4_query_columns():
    products = [types.SimpleNamespace(product_name="Laptop Dell Inspiron 15", final_price=1.2e7),
                types.SimpleNamespace(product_name="Tai nghe Sony WH-1000XM5", final_price=8e6)]
    base = np.zeros((2, 7))
    X = hr.hybrid_features("laptop dell dưới 15 triệu", products, base, np.array([0.3, np.nan]))
    assert X.shape == (2, 11)
    assert X[0, 0] == 0.3 and math.isnan(X[1, 0])
    assert (X[0, 7], X[0, 8], X[0, 10]) == (1.0, 1.0, 1.0)         # category, brand, in budget
    assert 0.0 < X[0, 9] < 1.0                                      # some query words are in the name
    assert X[1, 7] == 0.0                                           # headphones are not a laptop


def test_training_matrix_matches_the_live_hybrid_features(tmp_path):
    row = {"qid": 1, "query": "laptop dell dưới 15 triệu", "product_id": 1, "name": "Laptop Dell Inspiron 15",
           "final_price": 1.2e7, "features": [None, 1, 1, 0, 0, 0, 0],
           "ranks": {"faiss": 1001, "hybrid": 1, "catboost": 1, "catboost_rrf": 1}}
    (tmp_path / "candidates.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    (tmp_path / "labels.jsonl").write_text(json.dumps({"key": _cache_key(row["query"], row), "label": 3}) + "\n",
                                           encoding="utf-8")
    X, y, _ = build_matrix(tmp_path / "candidates.jsonl", tmp_path / "labels.jsonl",
                           rank_key="hybrid", feature_set="base7+query")
    live = hr.hybrid_features(row["query"], [types.SimpleNamespace(product_name=row["name"],
                                                                     final_price=row["final_price"])],
                              np.array([[0, 1, 1, 0, 0, 0, 0]], dtype=float), np.array([np.nan]))
    assert X.shape == (1, 11) and list(y) == [3.0]
    np.testing.assert_array_equal(X, live)                          # NaN in the same place, same 11 values


# ---- replacement gate --------------------------------------------------------------------------

def test_waived_human_check_still_requires_not_worse_and_is_recorded():
    none = {"rows": 0, "labelled": 0, "complete": False}
    assert not replacement_decision([0.9] * 5, [0.5] * 5, none)[0]  # default still demands the person-graded set
    ok, reason = replacement_decision([0.6] * 5, [0.5] * 5, none, require_human=False)
    assert ok and HUMAN_CHECK_SKIPPED in reason
    ok, reason = replacement_decision([0.4] * 5, [0.5] * 5, none, require_human=False)
    assert not ok and HUMAN_CHECK_SKIPPED in reason
