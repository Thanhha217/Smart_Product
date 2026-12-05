"""Offline evaluation pipeline (T2): real candidates only, no paid call without --paid, no model swap
without a person-graded check set. Runs without catboost, anthropic or an API key."""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.modules.setdefault("catboost", types.SimpleNamespace())

from evaluation.gate import human_label_status, replacement_decision  # noqa: E402
from evaluation.llm_judge import LLMJudge, NotCached, _cache_key  # noqa: E402
from evaluation.run_eval import api_usage, human_agreement, load_candidates, uncached_pairs  # noqa: E402
from evaluation.pool_stats import pool_stats  # noqa: E402
from evaluation.sample_human_pairs import sample_pairs  # noqa: E402
from evaluation.train_ranker import build_matrix  # noqa: E402


def _row(qid, query, pid, faiss_rank, name=None):
    return {"qid": qid, "query": query, "product_id": pid, "name": name or f"Product {pid}",
            "platform": "fptshop", "final_price": 1000.0 + pid, "features": [0.1 * pid] * 7,
            "ranks": {"faiss": faiss_rank, "catboost": faiss_rank, "catboost_rrf": faiss_rank}}


def _pool(qid=1, query="laptop gaming", n=30):
    return [_row(qid, query, qid * 100 + i, i) for i in range(1, n + 1)]


def _write_jsonl(path: Path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


# ---- human check set -------------------------------------------------------------------------

def test_sample_is_deterministic_and_leaves_labels_empty():
    by_query = {1: _pool(1, "laptop gaming"), 2: _pool(2, "iphone 16")}
    a, b = sample_pairs(by_query, seed=42), sample_pairs(by_query, seed=42)
    assert a == b
    assert len(a) == 10                                   # 2 queries x (2 top + 3 rest)
    assert all(p["label"] == "" for p in a)
    for q in ("laptop gaming", "iphone 16"):
        ranks = [p["faiss_rank"] for p in a if p["query"] == q]
        assert sum(r <= 10 for r in ranks) == 2 and sum(r > 10 for r in ranks) == 3
    assert sample_pairs(by_query, seed=7) != a


def test_sample_skips_duplicate_listings():
    rows = [_row(1, "laptop", i, i, name="Đồng hồ KR 3" if i <= 8 else None) for i in range(1, 31)]
    picked = sample_pairs({1: rows}, seed=1)
    names = [p["name"].lower() for p in picked]
    assert len(names) == len(set(names))


def test_human_status_counts_only_graded_rows(tmp_path):
    path = tmp_path / "human.csv"
    path.write_text("query,product_id,label\nq,1,3\nq,2,\nq,3,x\n", encoding="utf-8")
    assert human_label_status(path) == {"file": str(path), "rows": 3, "labelled": 1, "complete": False}
    assert human_label_status(tmp_path / "missing.csv")["complete"] is False
    assert human_label_status(None)["complete"] is False


def test_agreement_ignores_ungraded_rows(tmp_path):
    path = tmp_path / "human.csv"
    path.write_text("query,product_id,label\nq,1,3\nq,2,\n", encoding="utf-8")
    by_query = {1: [dict(_row(1, "q", 1, 1), label=3), dict(_row(1, "q", 2, 2), label=0)]}
    agreement = human_agreement(by_query, path)
    assert agreement["n"] == 1 and agreement["accuracy"] == 1.0


# ---- replacement gate -------------------------------------------------------------------------

COMPLETE = {"rows": 200, "labelled": 200, "complete": True}


def test_no_replacement_without_person_labels():
    ok, reason = replacement_decision([0.9] * 5, [0.5] * 5, {"rows": 200, "labelled": 0, "complete": False})
    assert not ok and "human labels incomplete" in reason


def test_no_replacement_when_new_model_is_worse():
    ok, reason = replacement_decision([0.50] * 5, [0.51] * 5, COMPLETE)
    assert not ok and "<" in reason


def test_replacement_when_not_worse_on_same_folds():
    assert replacement_decision([0.51] * 5, [0.51] * 5, COMPLETE)[0]
    assert not replacement_decision([0.9] * 4, [0.5] * 5, COMPLETE)[0]


# ---- paid judge guard and cost -----------------------------------------------------------------

class _ExplodingClient:
    @property
    def beta(self):
        raise AssertionError("a paid call was made")


def test_unpaid_judge_never_calls_the_api(tmp_path):
    judge = LLMJudge(tmp_path / "labels.jsonl", client=_ExplodingClient(), paid=False)
    with pytest.raises(NotCached):
        judge.judge("laptop gaming", _row(1, "laptop gaming", 1, 1))


def test_cached_judgements_are_free_and_usage_is_summed(tmp_path):
    product = _row(1, "laptop gaming", 1, 1)
    cache = tmp_path / "labels.jsonl"
    _write_jsonl(cache, [
        {"key": _cache_key("laptop gaming", product), "query": "laptop gaming", "product_id": 1, "label": 3,
         "rationale": "match", "model": "m", "usage": {"input_tokens": 100, "output_tokens": 20}},
        {"key": "old-row", "query": "x", "product_id": 2, "label": 0, "rationale": "", "model": "m"},
    ])
    judge = LLMJudge(cache, client=_ExplodingClient(), paid=False)
    assert judge.judge("laptop gaming", product).label == 3
    assert uncached_pairs({1: [product, _row(1, "laptop gaming", 2, 2)]}, judge) == 1
    usage = api_usage(judge)
    assert usage["calls"] == 2 and usage["calls_without_usage"] == 1
    assert usage["input_tokens"] == 100 and usage["output_tokens"] == 20 and usage["models"] == ["m"]


def test_pool_stats_counts_duplicates_and_top1():
    rows = [_row(1, "laptop", i, i, name="Watch KR 3" if i <= 3 else None) for i in range(1, 11)]
    stats = pool_stats({1: rows, 2: _pool(2, "iphone", 10)})
    assert stats["rows"] == 20 and stats["queries"] == 2
    assert stats["mean_distinct_names_per_query"] == 9.0      # (8 + 10) / 2
    assert stats["duplicate_share"] == 0.1
    assert {"name": "watch kr 3", "queries": 1} in stats["most_common_top1"]


class _CountingJudge(LLMJudge):
    def __init__(self, path):
        super().__init__(path, client=_ExplodingClient(), paid=True)
        self.calls = 0

    def judge(self, query, product):
        key = self.key(query, product)
        if key not in self.cache:
            self.calls += 1
            self.cache[key] = {"key": key, "label": 2, "rationale": "fake"}
        return super().judge(query, product)


def test_duplicate_listings_are_judged_once(tmp_path):
    from evaluation.run_eval import judge_all
    rows = [_row(1, "laptop", i, i, name="Laptop Dell 15") for i in range(1, 6)] + [_row(1, "laptop", 9, 9)]
    for r in rows:
        r["final_price"] = 1000.0
    judge = _CountingJudge(tmp_path / "labels.jsonl")
    judge_all({1: rows}, judge, workers=4)
    assert judge.calls == 2                                   # 5 duplicate listings + 1 other product
    assert all(r["label"] == 2 for r in rows)


def test_cache_key_ignores_product_id_but_not_price():
    a = _row(1, "laptop", 1, 1, name="Laptop  Dell 15")
    b = dict(_row(1, "laptop", 2, 2, name="laptop dell 15"), final_price=a["final_price"])
    assert _cache_key("laptop", a) == _cache_key("laptop", b)
    assert _cache_key("laptop", a) != _cache_key("laptop", dict(a, final_price=1.0))


# ---- training matrix -----------------------------------------------------------------------------

def test_training_matrix_holds_only_judged_real_candidates(tmp_path):
    rows = _pool(1, "laptop gaming", 5) + _pool(2, "iphone 16", 5)
    dup = dict(rows[0], product_id=999, ranks={"faiss": 6, "catboost": 6, "catboost_rrf": 6})
    _write_jsonl(tmp_path / "candidates.jsonl", rows + [dup])
    judged = [{"key": _cache_key(r["query"], r), "label": 2} for r in rows[:7]]
    _write_jsonl(tmp_path / "labels.jsonl", judged)
    X, y, groups = build_matrix(tmp_path / "candidates.jsonl", tmp_path / "labels.jsonl")
    assert X.shape == (7, 7) and list(y) == [2.0] * 7       # duplicate listing (id 999) counted once
    assert sorted(set(groups)) == [1, 2]
    assert len(load_candidates(tmp_path / "candidates.jsonl")) == 2


# ---- diagnosis and query features -------------------------------------------------------------

def test_query_features_detect_type_brand_terms_and_budget():
    from evaluation.query_features import query_features
    assert query_features("máy tính xách tay giá rẻ", "Đồng hồ thông minh KR 3", 5e5)[0] == 0.0
    assert query_features("máy tính xách tay giá rẻ", "Laptop Acer Aspire 3", 9e6)[0] == 1.0
    assert query_features("laptop văn phòng dell", "Laptop HP 15s", 1.2e7)[1] == 0.0
    assert query_features("laptop văn phòng dell", "Laptop Dell Inspiron 15", 1.2e7)[1] == 1.0
    assert query_features("iphone 16 pro max", "Điện thoại iPhone 16 Pro Max 256GB", 3e7)[2] == 1.0
    assert query_features("laptop dưới 15 triệu", "Laptop HP 15s", 1.2e7)[3] == 1.0
    assert query_features("laptop dưới 15 triệu", "Laptop HP 15s", 2.2e7)[3] == 0.0
    assert query_features("laptop gaming", "Laptop HP 15s", 2.2e7)[3] == 0.5


def test_diagnosis_separates_retrieval_failures(tmp_path):
    from evaluation.diagnose import diagnose
    good = [dict(_row(1, "laptop", i, i), label=3 if i == 2 else 0) for i in range(1, 6)]
    empty = [dict(_row(2, "ssd", 10 + i, i), label=0) for i in range(1, 6)]
    for r in good + empty:
        r["features"] = [r["product_id"] / 100, 0.5, 0.5, 0.75, 0, 0.5, 0.5]   # seller_rating constant
    report = diagnose({1: good, 2: empty})
    assert report["queries_without_relevant_candidate"] == 1
    assert report["ndcg@10_queries_with_relevant"]["faiss"] > report["ndcg@10_all_queries"]["faiss"]
    assert report["features"]["seller_rating"]["constant_in_queries"] == 2
    assert report["features"]["similarity"]["constant_in_queries"] == 0


# ---- hybrid retrieval ---------------------------------------------------------------------------

def test_rrf_rewards_products_found_by_both_lists():
    from evaluation.fusion import rrf
    fused = rrf([[1, 2, 3], [3, 4, 1]])
    assert fused[:2] == [1, 3]                    # in both lists
    assert set(fused) == {1, 2, 3, 4}
    assert rrf([[5, 6]]) == [5, 6]


def test_compare_uses_one_ideal_per_query(tmp_path):
    from evaluation.compare_retrieval import compare
    faiss_dir, hybrid_dir = tmp_path / "f", tmp_path / "h"
    faiss_dir.mkdir(), hybrid_dir.mkdir()
    bad = [_row(1, "laptop", i, i, name=f"Watch {i}") for i in range(1, 4)]          # FAISS: wrong products
    for r in bad:
        r["ranks"]["catboost_rrf"] = r["ranks"]["faiss"]
    good = [dict(_row(1, "laptop", 10 + i, i, name=f"Laptop {i}"),
                 ranks={"faiss": 1000 + i, "lexical": i, "hybrid": i, "catboost": i, "catboost_rrf": i})
            for i in range(1, 4)]
    _write_jsonl(faiss_dir / "candidates.jsonl", bad)
    _write_jsonl(hybrid_dir / "candidates.jsonl", good)
    labels = [{"key": _cache_key("laptop", r), "label": 0} for r in bad] + \
             [{"key": _cache_key("laptop", r), "label": 3} for r in good]
    _write_jsonl(faiss_dir / "labels.jsonl", labels)
    _write_jsonl(hybrid_dir / "labels.jsonl", labels)
    report = compare(faiss_dir, hybrid_dir)
    assert report["systems"]["faiss"]["ndcg@10"]["mean"] == 0.0
    assert report["systems"]["hybrid"]["ndcg@10"]["mean"] == 1.0
    assert report["queries_without_relevant_in_pool"] == {"faiss": ["laptop"], "hybrid": []}
