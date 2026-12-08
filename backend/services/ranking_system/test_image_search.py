"""Photo search (T17): images.faiss ids are image ids and must come back as product ids; one product
per picture group, best picture first; text/both modes unchanged. Runs without a database or faiss."""
import os
import sys
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.modules.setdefault("catboost", types.SimpleNamespace())
os.environ.setdefault("POSTGRES_URL", "sqlite://")
os.environ.setdefault("FAISS_INDEX_PATH", "/nonexistent/products.faiss")
try:  # the ranking image has faiss; elsewhere a stand-in is enough (the indexes below are fakes)
    import faiss  # noqa: F401
except ImportError:
    sys.modules["faiss"] = types.SimpleNamespace(read_index=None, normalize_L2=lambda a: None)
try:
    import product_embeddings  # noqa: F401  (requests + faiss + numpy)
except ImportError:
    sys.modules["product_embeddings"] = types.SimpleNamespace(create_text_embedding=None)

from image_hits import collapse_to_products, image_search_k, merge_text_and_image  # noqa: E402
import product_searcher  # noqa: E402


def test_collapse_maps_image_ids_to_products_and_keeps_best_picture():
    # pictures 10, 11 belong to product 1; 12 to product 2; 13 was deleted; -1 is FAISS padding
    hits = collapse_to_products([11, 12, 10, 13, -1], [0.9, 0.8, 0.95, 0.99, 0.0], {10: 1, 11: 1, 12: 2})
    assert hits == [(1, 0.95), (2, 0.8)]


def test_collapse_truncates_and_keeps_faiss_order_on_ties():
    hits = collapse_to_products([5, 6, 7], [0.5, 0.5, 0.5], {5: 50, 6: 60, 7: 70}, n=2)
    assert hits == [(50, 0.5), (60, 0.5)]


def test_image_search_k_overfetches_but_never_exceeds_index():
    assert image_search_k(10, 1000) == 40
    assert image_search_k(10, 25) == 25
    assert image_search_k(0, 1000) == 4
    assert image_search_k(5, 0) == 0


def test_merge_takes_higher_score_per_product():
    merged = merge_text_and_image([(1, 0.3), (2, 0.6)], [(1, 0.7), (3, 0.5)], n=3)
    assert merged == [(1, 0.7), (2, 0.6), (3, 0.5)]


class _FakeIndex:
    def __init__(self, ids, scores):
        self.ids, self.scores, self.ntotal = ids, scores, len(ids)
        self.asked = None

    def search(self, query, k):
        self.asked = k
        return np.array([self.scores[:k]], dtype=np.float32), np.array([self.ids[:k]], dtype=np.int64)


@pytest.fixture()
def fake_indexes(monkeypatch):
    text_index = _FakeIndex([7, 8, 9], [0.2, 0.1, 0.0])
    # picture ids 101/102 -> product 1, 103 -> product 2; picture id 7 is NOT product 7
    image_index = _FakeIndex([102, 103, 101, 7], [0.9, 0.8, 0.7, 0.6])
    monkeypatch.setattr(product_searcher, "_load_faiss", lambda: (text_index, image_index))
    mapping = {101: 1, 102: 1, 103: 2, 7: 3}
    monkeypatch.setattr(product_searcher, "image_product_map", lambda ids: {i: mapping[i] for i in ids if i in mapping})
    return text_index, image_index


def test_image_mode_returns_product_ids_not_picture_ids(fake_indexes):
    _, image_index = fake_indexes
    ids, scores = product_searcher.get_similar_products_indices(np.ones(4, dtype=np.float32), 3, index_type="image")
    assert ids.tolist() == [[1, 2, 3]]
    assert np.allclose(scores, [[(0.9 + 1) / 2, (0.8 + 1) / 2, (0.6 + 1) / 2]])
    assert image_index.asked == 4          # 3 products wanted, overfetch capped by the 4 vectors


def test_both_mode_merges_text_products_and_picture_products(fake_indexes):
    ids, _ = product_searcher.get_similar_products_indices(np.ones(4, dtype=np.float32), 4, index_type="both")
    assert ids.tolist() == [[1, 2, 3, 7]]


def test_text_mode_unchanged(fake_indexes):
    ids, scores = product_searcher.get_similar_products_indices(np.ones(4, dtype=np.float32), 2, index_type="text")
    assert ids.tolist() == [[7, 8]]
    assert np.allclose(scores, [[0.6, 0.55]])


def test_unreadable_upload_is_reported_not_crashed(monkeypatch):
    pe = sys.modules["product_embeddings"]
    if not hasattr(pe, "UnreadableImage"):
        pytest.skip("needs the real product_embeddings module (ranking image)")

    class _R:
        def __init__(self, status, body):
            self.status_code, self._body = status, body

        def json(self):
            return self._body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

    monkeypatch.setattr(pe._session, "post", lambda url, json=None, timeout=None: _R(400, {"detail": "not a readable image"}))
    with pytest.raises(pe.UnreadableImage):
        pe.create_image_embedding("aGVsbG8=")
    monkeypatch.setattr(pe._session, "post", lambda url, json=None, timeout=None: _R(200, [3.0, 4.0]))
    assert np.allclose(pe.create_image_embedding("aGVsbG8="), [[0.6, 0.8]])


def _import_ranker_with_fake_catboost(monkeypatch):
    """ranker loads a CatBoost model at import: give it a stand-in whose scores reverse the input order."""
    import importlib

    class _FakeRanker:
        def load_model(self, path):
            self.path = path

        def predict(self, features):
            return -np.arange(len(features), dtype=float)[::-1]     # last candidate scores highest

    monkeypatch.setitem(sys.modules, "catboost", types.SimpleNamespace(CatBoostRanker=_FakeRanker))
    monkeypatch.setitem(sys.modules, "explanation_generator", types.SimpleNamespace(generate_ranking_explanations=lambda q, p: {}))
    sys.modules.pop("ranker", None)
    ranker = importlib.import_module("ranker")
    return ranker


def _cand(pid, co2=None):
    return types.SimpleNamespace(product_id=pid, product_name=f"Product {pid}", final_price=100.0, review_count=0,
                                 product_rating=None, seller_rating=-1, free_delivery=False, days_for_return=30,
                                 warranty_duration=12, co2e_kg=co2)


def test_photo_only_query_ranks_by_picture_similarity(monkeypatch):
    ranker = _import_ranker_with_fake_catboost(monkeypatch)
    products = [_cand(1), _cand(2), _cand(3)]
    sims = np.array([0.9, 0.8, 0.7])
    assert list(ranker._relevance(None, "aGVsbG8=", products, sims)) == [0.9, 0.8, 0.7]
    # words present: the CatBoost model decides (the stand-in prefers the last candidate)
    text_scores = ranker._relevance("laptop", None, products, sims)
    assert int(np.argmax(text_scores)) == 2


def test_photo_only_end_to_end_order_keeps_similarity_with_co2_tiebreak(monkeypatch):
    ranker = _import_ranker_with_fake_catboost(monkeypatch)
    monkeypatch.setattr(ranker, "create_image_embedding", lambda b64: np.ones((1, 4), dtype=np.float32))
    monkeypatch.setattr(ranker, "get_similar_products_indices",
                        lambda q, n, index_type="text": (np.array([[11, 12, 13]]), np.array([[0.95, 0.90, 0.60]])))
    monkeypatch.setattr(ranker, "get_products_from_ids", lambda ids: [_cand(11, 500.0), _cand(12, 100.0), _cand(13, 50.0)])
    ids, _ = ranker.query_ranking_system(None, 3, image_base64="aGVsbG8=")
    assert ids == [11, 12, 13]
