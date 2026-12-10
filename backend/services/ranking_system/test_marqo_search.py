"""IMAGE_BACKBONE=marqo (photo search option (b)): the switch, the index/meta/model checks, the
fallback to ViT-B-32 on every failure, text and text + photo queries unchanged, CO2 only from the
database rows. Runs without a database, faiss index files or clip-provider."""
import json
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

import marqo_search as ms  # noqa: E402

META = {"model": "marqo-ecommerce-embeddings-L", "revision": "92e3b2606e34fe9a91b732229689e9fb9d422929",
        "weights_sha256": "7404549ee3bf8f0f5591af6db09736580d3349e524fb4a6e707ead6814d7c4e0", "dim": 1024, "count": 3}


class _Index:
    def __init__(self, ids, scores, d=1024):
        self.ids, self.scores, self.d, self.ntotal = ids, scores, d, len(ids)
        self.asked = None

    def search(self, query, k):
        self.asked = (query.shape, k)
        return np.array([self.scores[:k]], dtype=np.float32), np.array([self.ids[:k]], dtype=np.int64)


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


def _answer(**over):
    body = {"embedding": [0.0] * 1024, "model": META["model"], "revision": META["revision"],
            "weights_sha256": META["weights_sha256"], "dim": 1024}
    body.update(over)
    return body


class _Unreadable(ValueError):
    pass


# ---- switch and checks ----

def test_backbone_switch(monkeypatch):
    monkeypatch.delenv("IMAGE_BACKBONE", raising=False)
    assert ms.backbone() == "b32"
    monkeypatch.setenv("IMAGE_BACKBONE", "marqo")
    assert ms.backbone() == "marqo"
    monkeypatch.setenv("IMAGE_BACKBONE", " MARQO ")
    assert ms.backbone() == "marqo"
    monkeypatch.setenv("IMAGE_BACKBONE", "siglip")
    assert ms.backbone() == "b32"


def test_index_path_defaults_next_to_images_faiss(monkeypatch):
    monkeypatch.delenv("FAISS_IMAGE_MARQO_INDEX_PATH", raising=False)
    monkeypatch.setenv("FAISS_IMAGE_INDEX_PATH", "/opt/faiss_index/images.faiss")
    assert ms.index_path() == Path("/opt/faiss_index/images_marqo.faiss")
    assert ms.meta_path(ms.index_path()) == Path("/opt/faiss_index/images_marqo.json")
    monkeypatch.setenv("FAISS_IMAGE_MARQO_INDEX_PATH", "/x/m.faiss")
    assert ms.index_path() == Path("/x/m.faiss")


@pytest.mark.parametrize("change, message", [
    ({"model": "ViT-B-32"}, "model"),
    ({"dim": 512}, "dimension"),
    ({"count": 4}, "vectors"),
    ({"revision": ""}, "revision"),
])
def test_validate_rejects_mismatched_meta(change, message):
    with pytest.raises(ms.MarqoUnavailable, match=message):
        ms.validate(_Index([1, 2, 3], [0.9, 0.8, 0.7]), {**META, **change})


def test_validate_rejects_b32_sized_index():
    with pytest.raises(ms.MarqoUnavailable, match="dimension"):
        ms.validate(_Index([1, 2, 3], [0.9, 0.8, 0.7], d=512), META)


def test_check_same_model_rejects_other_revision():
    ms.check_same_model(META, _answer())
    with pytest.raises(ms.MarqoUnavailable, match="revision"):
        ms.check_same_model(META, _answer(revision="main"))
    with pytest.raises(ms.MarqoUnavailable, match="weights_sha256"):
        ms.check_same_model(META, _answer(weights_sha256="0" * 64))


def test_cache_missing_files_and_reload_on_change(tmp_path):
    path = tmp_path / "images_marqo.faiss"
    reads = []
    cache = ms.IndexCache(read_index=lambda p: (reads.append(p), _Index([1, 2, 3], [0.9, 0.8, 0.7]))[1])
    with pytest.raises(ms.MarqoUnavailable, match="missing"):
        cache.get(path)
    path.write_bytes(b"x")
    with pytest.raises(ms.MarqoUnavailable, match="missing"):     # meta missing
        cache.get(path)
    ms.meta_path(path).write_text(json.dumps(META))
    cache.get(path)
    cache.get(path)
    assert len(reads) == 1                                        # read once
    ms.meta_path(path).write_text(json.dumps({**META, "count": 3, "created_at": "later"}))
    cache.get(path)
    assert len(reads) == 2                                        # meta changed: read again
    ms.meta_path(path).write_text("{not json")
    with pytest.raises(ms.MarqoUnavailable, match="unreadable"):
        cache.get(path)


def test_encode_query_errors():
    post = lambda url, json=None, timeout=None: _Resp(400, {"detail": "not a readable image"})
    with pytest.raises(_Unreadable):
        ms.encode_query("aGVsbG8=", post, "http://clip", _Unreadable)
    post = lambda url, json=None, timeout=None: _Resp(503, {"detail": "tower off"})
    with pytest.raises(ms.MarqoUnavailable, match="503"):
        ms.encode_query("aGVsbG8=", post, "http://clip", _Unreadable)
    post = lambda url, json=None, timeout=None: _Resp(200, _answer(embedding=[0.1] * 512))
    with pytest.raises(ms.MarqoUnavailable, match="512"):
        ms.encode_query("aGVsbG8=", post, "http://clip", _Unreadable)

    def down(url, json=None, timeout=None):
        raise ConnectionError("refused")
    with pytest.raises(ms.MarqoUnavailable, match="unreachable"):
        ms.encode_query("aGVsbG8=", down, "http://clip", _Unreadable)


def test_query_vector_posts_the_uncropped_upload_to_the_marqo_endpoint(tmp_path, monkeypatch):
    path = tmp_path / "images_marqo.faiss"
    path.write_bytes(b"x")
    ms.meta_path(path).write_text(json.dumps(META))
    monkeypatch.setenv("FAISS_IMAGE_MARQO_INDEX_PATH", str(path))
    cache = ms.IndexCache(read_index=lambda p: _Index([1, 2, 3], [0.9, 0.8, 0.7]))
    sent = []
    post = lambda url, json=None, timeout=None: (sent.append((url, json)), _Resp(200, _answer()))[1]
    index, vec = ms.query_vector("QUJD", post, "http://clip:8067", _Unreadable, cache=cache)
    assert sent == [("http://clip:8067/encode-image-marqo", {"image_base64": "QUJD"})]
    assert vec.shape == (1, 1024) and vec.dtype == np.float32 and index.ntotal == 3


# ---- product_searcher: image ids -> products, as for images.faiss ----

def test_marqo_hits_map_image_ids_to_products(monkeypatch):
    try:
        import faiss  # noqa: F401
    except ImportError:
        sys.modules["faiss"] = types.SimpleNamespace(read_index=None, normalize_L2=lambda a: None)
    import product_searcher as ps
    index = _Index([102, 103, 101, 7], [0.9, 0.8, 0.7, 0.6])
    monkeypatch.setattr(ps.marqo_search, "query_vector", lambda b64, post, url, err: (index, np.ones((1, 1024), np.float32)))
    mapping = {101: 1, 102: 1, 103: 2, 7: 3}
    monkeypatch.setattr(ps, "image_product_map", lambda ids: {i: mapping[i] for i in ids if i in mapping})
    ids, scores = ps.get_similar_products_marqo("QUJD", 3)
    assert ids.tolist() == [[1, 2, 3]]
    assert np.allclose(scores, [[0.95, 0.9, 0.8]])
    assert index.asked == ((1, 1024), 4)


# ---- ranker: which path answers ----

def _ranker(monkeypatch):
    import importlib

    class _FakeRanker:
        def load_model(self, path):
            pass

        def predict(self, features):
            return -np.arange(len(features), dtype=float)[::-1]

    monkeypatch.setitem(sys.modules, "catboost", types.SimpleNamespace(CatBoostRanker=_FakeRanker))
    monkeypatch.setitem(sys.modules, "explanation_generator", types.SimpleNamespace(generate_ranking_explanations=lambda q, p: {}))
    sys.modules.pop("ranker", None)
    return importlib.import_module("ranker")


def _cand(pid, co2=None):
    return types.SimpleNamespace(product_id=pid, product_name=f"Product {pid}", final_price=100.0, review_count=0,
                                 product_rating=None, seller_rating=-1, free_delivery=False, days_for_return=30,
                                 warranty_duration=12, co2e_kg=co2)


@pytest.fixture()
def wired(monkeypatch):
    """ranker with stand-ins; records which encoders / searches ran."""
    r = _ranker(monkeypatch)
    calls = []
    monkeypatch.setattr(r, "create_image_embedding", lambda b64: (calls.append("b32_image"), np.ones((1, 4), np.float32))[1])
    monkeypatch.setattr(r, "create_text_embedding", lambda q: (calls.append("b32_text"), np.ones((1, 4), np.float32))[1])

    def b32_search(q, n, index_type="text"):
        calls.append(f"faiss_{index_type}")
        return np.array([[21, 22, 23]]), np.array([[0.9, 0.8, 0.7]])

    def marqo_search_fn(b64, n):
        calls.append("marqo")
        return np.array([[11, 12, 13]]), np.array([[0.95, 0.90, 0.60]])

    monkeypatch.setattr(r, "get_similar_products_indices", b32_search)
    monkeypatch.setattr(r, "get_similar_products_marqo", marqo_search_fn)
    rows = {11: 500.0, 12: 100.0, 13: 50.0, 21: 1.0, 22: 2.0, 23: 3.0}
    monkeypatch.setattr(r, "get_products_from_ids", lambda ids: [_cand(i, rows[i]) for i in ids])
    return r, calls


def test_photo_only_uses_marqo_when_switched_on(wired, monkeypatch):
    r, calls = wired
    monkeypatch.setenv("IMAGE_BACKBONE", "marqo")
    info = {}
    ids, _ = r.query_ranking_system(None, 3, image_base64="QUJD", info=info)
    assert calls == ["marqo"]                    # no ViT-B-32 picture encode, no images.faiss search
    assert ids == [11, 12, 13] and info["image_backbone"] == "marqo"


def test_photo_only_uses_b32_when_switched_off(wired, monkeypatch):
    r, calls = wired
    monkeypatch.setenv("IMAGE_BACKBONE", "b32")
    info = {}
    ids, _ = r.query_ranking_system(None, 3, image_base64="QUJD", info=info)
    assert calls == ["b32_image", "faiss_image"] and info["image_backbone"] == "b32"


@pytest.mark.parametrize("error", [ms.MarqoUnavailable("missing: images_marqo.faiss"), RuntimeError("boom"),
                                   ConnectionError("db down")])
def test_marqo_failure_falls_back_to_b32_and_logs(wired, monkeypatch, capsys, error):
    r, calls = wired
    monkeypatch.setenv("IMAGE_BACKBONE", "marqo")

    def broken(b64, n):
        calls.append("marqo")
        raise error
    monkeypatch.setattr(r, "get_similar_products_marqo", broken)
    info = {}
    ids, _ = r.query_ranking_system(None, 3, image_base64="QUJD", info=info)
    assert calls == ["marqo", "b32_image", "faiss_image"]
    assert ids and info["image_backbone"] == "b32"
    assert "fallback to ViT-B-32" in capsys.readouterr().out


def test_unreadable_picture_is_still_a_400_not_a_fallback(wired, monkeypatch):
    r, calls = wired
    monkeypatch.setenv("IMAGE_BACKBONE", "marqo")

    def unreadable(b64, n):
        raise r.UnreadableImage("not a readable image")
    monkeypatch.setattr(r, "get_similar_products_marqo", unreadable)
    with pytest.raises(r.UnreadableImage):
        r.query_ranking_system(None, 3, image_base64="aGVsbG8=")
    assert "b32_image" not in calls


def test_text_query_unchanged_by_the_switch(wired, monkeypatch):
    r, calls = wired
    results = {}
    for value in ("b32", "marqo"):
        monkeypatch.setenv("IMAGE_BACKBONE", value)
        calls.clear()
        info = {}
        results[value] = r.query_ranking_system("laptop", 3, info=info)[0]
        assert calls == ["b32_text", "faiss_text"] and info["image_backbone"] is None
    assert results["b32"] == results["marqo"]


def test_text_plus_photo_keeps_the_b32_path(wired, monkeypatch):
    r, calls = wired
    monkeypatch.setenv("IMAGE_BACKBONE", "marqo")
    info = {}
    r.query_ranking_system("laptop", 3, image_base64="QUJD", info=info)
    assert "marqo" not in calls
    assert calls == ["b32_text", "b32_image", "faiss_image"] and info["image_backbone"] == "b32"


def test_co2_comes_only_from_the_database_rows(wired, monkeypatch):
    """Marqo candidates with equal similarity: the CO2 RRF orders them by the rows' co2e_kg, and a
    product whose row has no co2e_kg gets the middle carbon rank (no value is made up)."""
    r, calls = wired
    monkeypatch.setenv("IMAGE_BACKBONE", "marqo")
    monkeypatch.setattr(r, "get_similar_products_marqo", lambda b64, n: (np.array([[11, 12, 13]]), np.array([[0.8, 0.8, 0.8]])))
    rows = {11: 300.0, 12: None, 13: 20.0}
    monkeypatch.setattr(r, "get_products_from_ids", lambda ids: [_cand(i, rows[i]) for i in ids])
    ids, _ = r.query_ranking_system(None, 3, image_base64="QUJD")
    assert ids == [13, 12, 11]
    import inspect
    src = inspect.getsource(ms)
    assert "co2" not in src.lower()              # the Marqo path never touches CO2


def test_products_without_price_are_dropped_on_the_marqo_path(wired, monkeypatch):
    r, _ = wired
    monkeypatch.setenv("IMAGE_BACKBONE", "marqo")

    def rows(ids):
        out = [_cand(i, 10.0) for i in ids]
        out[1].final_price = None
        return out
    monkeypatch.setattr(r, "get_products_from_ids", rows)
    ids, _ = r.query_ranking_system(None, 3, image_base64="QUJD")
    assert ids == [11, 13]
