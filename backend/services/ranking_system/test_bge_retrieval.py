"""RANKER_MODE=bge (bge_retrieval.py, ranker._query_bge, tools.build_bge_index).

The default stays the FAISS ranker; bge is used for text-only queries; any failure at start or per
query falls back to the FAISS path; candidates are reranked then fused with the CO2 RRF read from
product.co2e_kg of the database rows; photo queries never touch the bge stage. Runs without torch,
sentence-transformers, catboost, a database or the models (fakes stand in)."""
import importlib
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bge_retrieval as br  # noqa: E402
import hybrid_retrieval as hr  # noqa: E402
from rrf import _rrf_fuse  # noqa: E402


# ---- configuration ----------------------------------------------------------------------------

def test_mode_switch_accepts_bge_and_defaults_to_faiss():
    assert hr.ranker_mode({}) == "faiss"
    assert hr.ranker_mode({"RANKER_MODE": "BGE "}) == "bge"
    assert hr.ranker_mode({"RANKER_MODE": "bge_m3"}) == "faiss"     # unknown value: current ranker


def test_env_dev_keeps_the_faiss_ranker():
    env = (Path(__file__).resolve().parents[2] / ".env.dev").read_text(encoding="utf-8")
    assert 'RANKER_MODE="faiss"' in env


def test_config_from_env_defaults_and_overrides():
    cfg = br.BgeConfig.from_env({})
    assert (cfg.top_n, cfg.device, cfg.dtype, cfg.local_files_only) == (50, "auto", "auto", True)
    assert cfg.embed_revision == br.EMBED_REVISION and cfg.rerank_revision == br.RERANK_REVISION
    assert cfg.index_path == br.DEFAULT_INDEX_PATH
    cfg = br.BgeConfig.from_env({"BGE_RERANK_TOP_N": "20", "BGE_DEVICE": "CPU", "BGE_INDEX_PATH": "/x.faiss",
                                 "BGE_LOCAL_FILES_ONLY": "0"})
    assert (cfg.top_n, cfg.device, cfg.index_path, cfg.local_files_only) == (20, "cpu", "/x.faiss", False)
    with pytest.raises(ValueError):
        br.BgeConfig.from_env({"BGE_RERANK_TOP_N": "0"})


def test_device_and_dtype_resolution():
    assert br.resolve_device("auto", True) == "cuda"
    assert br.resolve_device("auto", False) == "cpu"
    with pytest.raises(RuntimeError):
        br.resolve_device("cuda", False)
    with pytest.raises(ValueError):
        br.resolve_device("tpu", True)
    assert br.resolve_dtype("auto", "cuda") == "float16"
    assert br.resolve_dtype("auto", "cpu") == "float32"
    with pytest.raises(ValueError):
        br.resolve_dtype("float16", "cpu")


def test_index_meta_must_match_model_revision_and_template():
    cfg = br.BgeConfig()
    good = {"model": br.EMBED_MODEL, "revision": br.EMBED_REVISION, "template": "full", "n_products": 3}
    assert br.index_meta_problems(good, cfg) == []
    assert any("revision" in p for p in br.index_meta_problems({**good, "revision": "abc"}, cfg))
    assert any("template" in p for p in br.index_meta_problems({**good, "template": "name"}, cfg))
    assert br.index_meta_problems({**good, "n_products": 0}, cfg)


# ---- ordering ---------------------------------------------------------------------------------

def test_exact_top_n_breaks_ties_by_smaller_id():
    matrix = np.array([[1, 0], [1, 0], [0, 1]], dtype=np.float32)
    ids = np.array([9, 4, 7])
    assert br.exact_top_n(np.array([1, 0]), matrix, ids, 3) == [(4, 1.0), (9, 1.0), (7, 0.0)]


def test_rerank_order_sorts_the_head_and_keeps_the_tail_in_dense_order():
    ids = [10, 11, 12, 13, 14]
    assert br.rerank_order(ids, [0.1, 0.9, 0.5], top_n=3) == [1, 2, 0, 3, 4]
    assert br.rerank_order([10, 11], [0.5, 0.5], top_n=3) == [0, 1]          # tie: smaller id first
    with pytest.raises(ValueError):
        br.rerank_order(ids, [0.1, 0.2], top_n=3)


def test_relevance_from_order_is_strictly_decreasing_along_the_order():
    rel = br.relevance_from_order([2, 0, 1])
    assert rel[2] > rel[0] > rel[1]
    # without any CO2 number the RRF keeps the relevance order exactly
    assert list(_rrf_fuse(rel, [np.nan] * 3)) == [2, 0, 1]


def _row(pid, price=1_000_000, co2=None, name=None):
    return SimpleNamespace(product_id=pid, product_name=name or f"p{pid}", final_price=price, co2e_kg=co2,
                           product_rating=4.0, review_count=10, seller_rating=0.9, free_delivery=1,
                           days_for_return=7, warranty_duration=12)


class _FakeRetriever:
    """BgeRetriever stand-in: fixed dense hits, reranker score = given per product id."""

    def __init__(self, hits, rerank, top_n=50):
        self.cfg = br.BgeConfig(top_n=top_n)
        self.hits, self.rerank = hits, rerank
        self.reranked_docs = []
        self.dense_calls = []

    def refresh_index(self):
        pass

    def dense(self, query, n):
        self.dense_calls.append(n)
        return self.hits[:n]

    def rerank_scores(self, query, documents):
        self.reranked_docs.append(list(documents))
        return np.array([self.rerank[int(d.split(":")[1])] for d in documents])


def _docs(ids):
    return {i: f"doc:{i}" for i in ids}


def test_rank_text_query_filters_price_reranks_top_n_and_cuts_to_limit():
    hits = [(1, .9), (2, .8), (3, .7), (4, .6), (5, .5)]
    rows = [_row(1), _row(2, price=0), _row(3), _row(4), _row(5, price=None)]
    retr = _FakeRetriever(hits, {1: 0.1, 3: 0.9, 4: 0.5}, top_n=2)
    products, rel, info = br.rank_text_query(retr, "q", 3, lambda ids: rows, _docs)
    # priced pool in dense order: 1, 3, 4; the first top_n=2 are reranked (3 before 1), 4 stays behind
    assert [p.product_id for p in products] == [3, 1, 4]
    assert list(rel) == sorted(rel, reverse=True)
    assert retr.reranked_docs == [["doc:1", "doc:3"]]
    assert info["rerank_scores"] == [0.9, 0.1, None]
    assert retr.dense_calls == [max(3, 2) * br.OVERFETCH]
    products, _, _ = br.rank_text_query(retr, "q", 1, lambda ids: rows, _docs)
    assert [p.product_id for p in products] == [3]


def test_rank_text_query_refuses_a_candidate_without_document():
    retr = _FakeRetriever([(1, .9), (2, .8)], {1: .5, 2: .4})
    with pytest.raises(LookupError):
        br.rank_text_query(retr, "q", 5, lambda ids: [_row(1), _row(2)], lambda ids: {1: "doc:1"})


def test_rank_text_query_without_priced_product_returns_nothing():
    retr = _FakeRetriever([(1, .9)], {1: .5})
    products, rel, info = br.rank_text_query(retr, "q", 5, lambda ids: [_row(1, price=0)], _docs)
    assert products == [] and info["pool"] == 0 and retr.reranked_docs == []


def test_documents_use_the_offline_evaluation_template():
    from evaluation.text_embedding_eval import build_document
    row = {"product_id": 5, "name": "Laptop A", "display_name": None, "final_price": 15990000.0,
           "category": "Laptops", "specs": [["RAM", "16GB"], ["co2e_kg", "999"]]}
    assert br.documents_for([row]) == {5: build_document(row, "full")}
    assert "999" not in br.documents_for([row])[5]          # no CO2 number enters the reranker text


# ---- ranker wiring (fake catboost / database / clip-provider) ---------------------------------

@pytest.fixture
def ranker_mod(monkeypatch):
    """ranker.py imported with fakes for the modules that need catboost, a database or the network;
    sys.modules is restored afterwards so other test files keep their own imports."""
    class _Ranker:
        def load_model(self, path):
            pass

        def predict(self, features):
            return np.asarray(features, dtype=float)[:, 0]        # = similarity feature
    monkeypatch.setitem(sys.modules, "catboost", types.SimpleNamespace(CatBoostRanker=_Ranker))
    monkeypatch.setitem(sys.modules, "product_embeddings", types.SimpleNamespace(
        create_text_embedding=lambda q: np.ones((1, 4), dtype=np.float32),
        create_image_embedding=lambda b: np.ones((1, 4), dtype=np.float32)))
    monkeypatch.setitem(sys.modules, "product_searcher", types.SimpleNamespace(
        _load_faiss=None, get_products_from_ids=None, get_similar_products_indices=None, engine=None))
    monkeypatch.setitem(sys.modules, "explanation_generator", types.SimpleNamespace(
        generate_ranking_explanations=lambda q, top: {}))
    monkeypatch.setenv("RANKER_MODE", "faiss")
    monkeypatch.delitem(sys.modules, "ranker", raising=False)
    mod = importlib.import_module("ranker")
    yield mod
    sys.modules.pop("ranker", None)


def _faiss_stubs(mod, monkeypatch, rows, calls):
    def similar(vec, n, index_type="text"):
        calls.append(index_type)
        ids = [r.product_id for r in rows][:n]
        return np.array([ids]), np.array([[1.0 - 0.1 * i for i in range(len(ids))]])
    monkeypatch.setattr(mod, "get_similar_products_indices", similar)
    by_id = {r.product_id: r for r in rows}
    monkeypatch.setattr(mod, "get_products_from_ids", lambda ids: [by_id[int(i)] for i in ids if int(i) in by_id])


def test_default_mode_is_faiss_and_bge_is_not_loaded(ranker_mod):
    assert ranker_mod.RANKER_MODE == "faiss" and ranker_mod.BGE is None


def test_bge_that_cannot_start_leaves_the_faiss_ranker(monkeypatch, ranker_mod):
    monkeypatch.setenv("RANKER_MODE", "bge")
    monkeypatch.setenv("BGE_INDEX_PATH", "/nonexistent/products_bge_m3.faiss")
    sys.modules.pop("ranker", None)
    mod = importlib.import_module("ranker")
    assert mod.RANKER_MODE == "faiss" and mod.BGE is None


def test_bge_text_query_is_reranked_then_fused_with_co2_from_the_rows(ranker_mod, monkeypatch):
    # 8 candidates; the reranker puts 1 just before 2; 1 has the highest kg CO2e, 2 the lowest
    co2 = {1: 900.0, 2: 10.0, 3: None, 4: 80.0, 5: 90.0, 6: 100.0, 7: 110.0, 8: 120.0}
    rows = [_row(i, co2=c) for i, c in co2.items()]
    by_id = {r.product_id: r for r in rows}
    monkeypatch.setattr(ranker_mod, "get_products_from_ids", lambda ids: [by_id[int(i)] for i in ids if int(i) in by_id])
    monkeypatch.setattr(ranker_mod, "_bge_documents", _docs)
    hits = [(i, 1.0 - i / 10) for i in range(8, 0, -1)]          # dense order 8..1: the reranker decides
    retr = _FakeRetriever(hits, {i: 1.0 - i / 100 for i in co2})
    ids, _ = ranker_mod._query_bge("laptop", 8, retriever=retr)
    relevance_order = list(range(1, 9))
    expected = [relevance_order[i] for i in _rrf_fuse(np.arange(8, 0, -1), [co2[i] if co2[i] is not None else np.nan
                                                                          for i in relevance_order])]
    assert ids == expected
    assert ids[:2] == [2, 1]           # adjacent relevance ranks: the lower kg CO2e of the database row wins
    # the CO2 number is the row's: swap it and the order follows
    by_id[1].co2e_kg, by_id[2].co2e_kg = 10.0, 900.0
    ids, _ = ranker_mod._query_bge("laptop", 8, retriever=retr)
    assert ids[:2] == [1, 2]


def test_query_ranking_system_uses_bge_for_text_only(ranker_mod, monkeypatch):
    rows = [_row(1, co2=1.0), _row(2, co2=1.0)]
    calls = []
    _faiss_stubs(ranker_mod, monkeypatch, rows, calls)
    monkeypatch.setattr(ranker_mod, "_bge_documents", _docs)
    retr = _FakeRetriever([(2, .9), (1, .8)], {2: .9, 1: .1})
    monkeypatch.setattr(ranker_mod, "RANKER_MODE", "bge")
    monkeypatch.setattr(ranker_mod, "BGE", retr)
    ids, _ = ranker_mod.query_ranking_system("tai nghe", 2)
    assert ids == [2, 1] and calls == [] and retr.reranked_docs


def test_bge_failure_on_a_query_falls_back_to_the_faiss_path(ranker_mod, monkeypatch, capsys):
    rows = [_row(1), _row(2)]
    calls = []
    _faiss_stubs(ranker_mod, monkeypatch, rows, calls)

    class _Broken(_FakeRetriever):
        def dense(self, query, n):
            raise RuntimeError("CUDA out of memory")
    monkeypatch.setattr(ranker_mod, "RANKER_MODE", "bge")
    monkeypatch.setattr(ranker_mod, "BGE", _Broken([], {}))
    ids, _ = ranker_mod.query_ranking_system("laptop", 2)
    assert ids == [1, 2] and calls == ["text"]
    assert "FAISS ranker used for this query" in capsys.readouterr().out


def test_image_queries_never_touch_the_bge_stage(ranker_mod, monkeypatch):
    rows = [_row(1), _row(2)]
    calls = []
    _faiss_stubs(ranker_mod, monkeypatch, rows, calls)

    class _MustNotRun(_FakeRetriever):
        def dense(self, query, n):
            raise AssertionError("bge used for a photo query")
    monkeypatch.setattr(ranker_mod, "RANKER_MODE", "bge")
    monkeypatch.setattr(ranker_mod, "BGE", _MustNotRun([], {}))
    ids, _ = ranker_mod.query_ranking_system(None, 2, image_base64="aGVsbG8=")
    assert ids == [1, 2] and calls == ["image"]
    ids, _ = ranker_mod.query_ranking_system("laptop", 2, image_base64="aGVsbG8=")   # words + photo: unchanged
    assert calls == ["image", "image"]


# ---- index build tool -------------------------------------------------------------------------

def test_built_index_round_trips_and_a_wrong_meta_is_refused(tmp_path):
    pytest.importorskip("faiss")
    from tools.build_bge_index import build_meta, documents_sha256, write_index
    ids = [7, 3, 5]
    vecs = np.eye(3, 1024, dtype=np.float32)
    docs = ["a", "b", "c"]
    cfg = br.BgeConfig(index_path=str(tmp_path / "idx.faiss"))
    meta = build_meta(cfg, "cpu", "float32", ids, docs, 1.0, "test", {})
    assert meta["n_products"] == 3 and meta["template"] == "full" and meta["revision"] == br.EMBED_REVISION
    assert documents_sha256(ids, docs) == documents_sha256(ids, docs) != documents_sha256(ids, ["a", "b", "x"])
    assert write_index(ids, vecs, Path(cfg.index_path), meta) == 3
    assert not list(tmp_path.glob("*.tmp"))
    retr = br.BgeRetriever(cfg)
    retr.load_index()
    assert list(retr.ids) == ids and retr.matrix.shape == (3, 1024)
    assert br.exact_top_n(vecs[2], retr.matrix, retr.ids, 1) == [(5, 1.0)]
    json.dump({**meta, "revision": "0" * 40}, open(br.meta_path(cfg.index_path), "w"))
    with pytest.raises(ValueError):
        br.BgeRetriever(cfg).load_index()
