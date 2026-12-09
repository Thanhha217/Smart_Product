"""T18 text-search evaluation: top-10 fetch parsing, hard cost cap, quota stop, scoring.
Tiny synthetic fixtures only (never reported as results). No network, no API key."""
import json
import math
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.modules.setdefault("catboost", types.SimpleNamespace())

from evaluation import fetch_topk, t18_eval  # noqa: E402
from evaluation.llm_judge import (  # noqa: E402
    CapReached, CostCap, LLMJudge, QuotaStop, call_cost, is_quota_error,
)


# ---- fetch ----------------------------------------------------------------------------------

def test_find_and_query_urls_match_the_front_end():
    assert fetch_topk.find_url("http://g", "laptop gaming") == \
        "http://g/api/search?q=laptop+gaming&sort=relevance&page=1&page_size=24"
    assert fetch_topk.query_url("http://g", "tai nghe") == "http://g/query?q=tai%20nghe&limit=12"


def test_id_parsers_accept_both_payload_shapes():
    assert fetch_topk.ids_from_find({"items": [{"product_id": "5"}, {"product_id": "7"}]}) == [5, 7]
    item = {"product": {"id": 9}}
    assert fetch_topk.ids_from_query({"products": [item]}) == [9]
    assert fetch_topk.ids_from_query({"products": {"products": [item]}}) == [9]
    assert fetch_topk.ids_from_find({"items": []}) == []


def _detail(pid, name="P", price=100.0):
    return {"product": {"platform_name": "FPT Shop", "category_name": "Laptops",
                        "product": {"id": pid, "name": f"{name} {pid}", "final_price": price,
                                    "product_rating": 0.9, "review_count": 3, "description": "d" * 900,
                                    "product_url": f"https://x/{pid}"}}}


def test_fetch_keeps_top_k_reads_each_product_once_and_records_empty_queries(tmp_path):
    calls = []

    def http(method, url):
        calls.append((method, url))
        if "/product/" in url:
            return _detail(int(url.rsplit("/", 1)[1]))
        if "q=empty" in url:
            return {"items": [], "total": 0, "relaxations": [{"drop": "term", "value": "x", "count": 2}]}
        return {"items": [{"product_id": str(i)} for i in (3, 1, 2)], "total": 3}

    out = tmp_path / "find_top10.jsonl"
    meta = fetch_topk.fetch("http://g", "find", [("a", "s"), ("b", "s"), ("empty", "s")], 2, out, http=http)
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [(r["query"], r["rank"], r["product_id"]) for r in rows] == [("a", 1, 3), ("a", 2, 1), ("b", 1, 3), ("b", 2, 1)]
    assert sum(1 for _, u in calls if "/product/" in u) == 2          # 3 and 1, once each
    assert len(rows[0]["description"]) == 600 and "category" not in rows[0]
    assert [q["n_results"] for q in meta["per_query"]] == [2, 2, 0]
    assert meta["per_query"][2]["relaxations"][0]["count"] == 2
    assert json.loads(out.with_suffix(".meta.json").read_text(encoding="utf-8"))["n_rows"] == 4
    assert all(m in ("GET",) for m, _ in calls)


# ---- cost cap -------------------------------------------------------------------------------

def test_call_cost_counts_cached_and_output_tokens():
    usage = {"input_tokens": 1_000_000, "cached_input_tokens": 200_000, "output_tokens": 100_000}
    assert call_cost(usage) == pytest.approx(0.8 * 1.25 + 0.2 * 0.125 + 1.0)


def test_cap_refuses_a_call_that_could_cross_the_limit():
    cap = CostCap(cap_usd=0.05, reserve_usd=0.02)
    cap.reserve()
    cap.reserve()                          # 0.04 in flight
    with pytest.raises(CapReached):
        cap.reserve()                      # 0.06 > 0.05
    cap.release({"input_tokens": 400, "output_tokens": 300})       # real cost 0.0035
    cap.release({"input_tokens": 400, "output_tokens": 300})
    assert cap.spent_usd == pytest.approx(0.007) and cap.in_flight == pytest.approx(0)
    assert cap.calls == 2 and cap.tokens["output_tokens"] == 600


def test_failed_call_keeps_its_reservation_as_spent():
    cap = CostCap(cap_usd=1.0, reserve_usd=0.02, spent_usd=0.5)
    cap.reserve()
    cap.release(None)
    assert cap.spent_usd == pytest.approx(0.52) and cap.failed_calls == 1


class _Err(Exception):
    def __init__(self, msg, status_code=None, code=None):
        super().__init__(msg)
        self.status_code, self.code = status_code, code


def test_quota_errors_are_recognised():
    assert is_quota_error(_Err("x", status_code=429))
    assert is_quota_error(_Err("You exceeded your current quota", code="insufficient_quota"))
    assert not is_quota_error(_Err("bad request", status_code=400))


def _fake_openai(responder):
    class Responses:
        def create(self, **kw):
            return responder(kw)
    return types.SimpleNamespace(responses=Responses())


def _response(label=2, inp=400, out=300):
    usage = types.SimpleNamespace(input_tokens=inp, output_tokens=out,
                                  input_tokens_details=types.SimpleNamespace(cached_tokens=0),
                                  output_tokens_details=types.SimpleNamespace(reasoning_tokens=out - 20))
    return types.SimpleNamespace(output_text=json.dumps({"label": label, "rationale": "r"}),
                                 model="gpt-5-2025-08-07", usage=usage)


def _topk(n_queries=3, n=4):
    return {"query": {f"q{i}": [{"query": f"q{i}", "rank": r, "product_id": i * 10 + r, "name": f"Item {i} {r}",
                                 "final_price": 100.0 + r} for r in range(1, n + 1)] for i in range(n_queries)}}


def test_label_stops_at_the_cap_and_keeps_what_was_labelled(tmp_path):
    client = _fake_openai(lambda kw: _response())
    cap = CostCap(cap_usd=0.0175 + 3 * 0.0035 + 1e-9, reserve_usd=0.0175)
    judge = LLMJudge(tmp_path / "labels.jsonl", client=client, paid=True, cost_cap=cap)
    run = t18_eval.label(_topk(), judge, workers=1)
    assert run["labelled_now"] == 4 and run["stopped"].startswith("CapReached")
    assert len((tmp_path / "labels.jsonl").read_text(encoding="utf-8").splitlines()) == 4
    assert cap.spent_usd <= cap.cap_usd


def test_label_stops_at_the_first_quota_error_without_retrying(tmp_path):
    seen = []

    def responder(kw):
        seen.append(kw["input"])
        if len(seen) == 2:
            raise _Err("insufficient_quota", status_code=429, code="insufficient_quota")
        return _response()

    judge = LLMJudge(tmp_path / "labels.jsonl", client=_fake_openai(responder), paid=True,
                     cost_cap=CostCap(1.0, 0.0175))
    run = t18_eval.label(_topk(), judge, workers=1)
    assert run["stopped"].startswith("QuotaStop") and run["labelled_now"] == 1
    assert len(seen) == 2                                  # nothing after the refusal
    with pytest.raises(QuotaStop):
        judge.judge("new query", {"name": "x", "final_price": 1})


def test_estimate_refuses_when_over_cap(tmp_path):
    ref_file = tmp_path / "ref.jsonl"
    ref_file.write_text(json.dumps({"usage": {"input_tokens": 400, "output_tokens": 300}}) + "\n", encoding="utf-8")
    judge = LLMJudge(tmp_path / "labels.jsonl", paid=False)
    ref = t18_eval.usage_reference([ref_file])
    est = t18_eval.estimate(_topk(), judge, ref, cap_usd=0.04)        # 12 pairs x 0.0035 = 0.042
    assert est["to_label"] == 12 and est["estimate_usd_mean"] == pytest.approx(0.042) and not est["within_cap"]
    assert t18_eval.estimate(_topk(), judge, ref, cap_usd=0.05)["within_cap"]


def test_read_key_sets_only_the_process_env(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nOPENAI_API_KEY=\"sk-test\"\n", encoding="utf-8")
    t18_eval.read_key(env)
    import os
    assert os.environ["OPENAI_API_KEY"] == "sk-test"


# ---- scoring --------------------------------------------------------------------------------

def test_query_scores_on_a_hand_checked_list():
    s = t18_eval.query_scores([0, 3, 2, 0, 1], [3, 2, 1, 0, 0])
    assert s["p@5"] == pytest.approx(0.4) and s["p@10"] == pytest.approx(0.2) and s["mrr"] == pytest.approx(0.5)
    assert 0 < s["ndcg@10"] < 1
    empty = t18_eval.query_scores([], [3])
    assert empty == {"p@5": 0.0, "p@10": 0.0, "ndcg@10": 0.0, "mrr": 0.0}


def test_score_pools_the_ideal_over_sources_and_splits_scope(tmp_path):
    judge = LLMJudge(tmp_path / "labels.jsonl", paid=False)
    a = {"query": "laptop", "rank": 1, "product_id": 1, "name": "A", "final_price": 1}
    b = {"query": "laptop", "rank": 1, "product_id": 2, "name": "B", "final_price": 1}
    c = {"query": "ssd", "rank": 1, "product_id": 3, "name": "C", "final_price": 1}
    topk = {"query": {"laptop": [a], "ssd": [c]}, "find": {"laptop": [b], "ssd": []}}
    labels = {judge.key("laptop", a): 1, judge.key("laptop", b): 3, judge.key("ssd", c): 0}
    res = t18_eval.score(topk, labels, judge, {"laptop": "laptop", "ssd": "out_of_scope"})
    q = res["query"]["per_query"][0]
    assert q["ndcg@10"] < 0.2                       # ideal includes the label-3 product found by the other source
    assert res["find"]["per_query"][0]["ndcg@10"] == pytest.approx(7 / (7 + 1 / math.log2(3)), abs=1e-4)
    assert res["query"]["in_scope"]["n_queries"] == 1 and res["query"]["out_of_scope"]["n_queries"] == 1
    assert res["find"]["out_of_scope"]["zero_results"] == 1
    assert res["query"]["in_scope"]["zero_relevant_in_top10"] == 1
    assert res["label_distribution"] == {"0": 1, "1": 1, "3": 1}


def test_category_file_covers_the_48_queries():
    cats = t18_eval.load_categories()
    here = Path(t18_eval.__file__).parent
    queries = [q.strip() for f in ("queries_6cat.txt", "queries_out_of_scope.txt")
               for q in (here / f).read_text(encoding="utf-8").splitlines() if q.strip()]
    assert len(queries) == 48 and set(queries) == set(cats)
    assert set(cats.values()) == {"laptop", "monitor", "tablet", "phone", "watch", "headphones", "out_of_scope"}
    assert sum(v == "out_of_scope" for v in cats.values()) == 9


# ---- retraining helpers (train_ranker.py) ---------------------------------------------------

def test_baseline_orders_and_per_query_ndcg(tmp_path):
    from evaluation.llm_judge import _cache_key
    from evaluation.train_ranker import build_matrix, ndcg_by_query, old_model_columns
    import numpy as np
    rows = []
    for i, (deployed, faiss, label) in enumerate([(1, 3, 0), (2, 1, 3), (3, 2, 2)]):
        rows.append({"qid": 1, "query": "laptop", "product_id": i, "name": f"N{i}", "final_price": 1.0,
                     "features": [0.0] * 7, "ranks": {"catboost_rrf": deployed, "faiss": faiss}, "label": label})
    (tmp_path / "c.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (tmp_path / "l.jsonl").write_text("".join(json.dumps({"key": _cache_key("laptop", r), "label": r["label"]}) + "\n"
                                              for r in rows), encoding="utf-8")
    X, y, groups, base = build_matrix(tmp_path / "c.jsonl", tmp_path / "l.jsonl", rank_key="catboost_rrf",
                                      baseline_keys=("catboost_rrf", "faiss"))
    assert list(y) == [0, 3, 2]                                     # kept in deployed order
    faiss = ndcg_by_query(base["faiss"], y, groups)[1]
    deployed = ndcg_by_query(base["catboost_rrf"], y, groups)[1]
    assert faiss == pytest.approx(1.0) and deployed < 1.0          # FAISS puts 3, 2, 0 first here
    assert len(build_matrix(tmp_path / "c.jsonl", tmp_path / "l.jsonl")) == 3     # old call shape unchanged
    assert old_model_columns(types.SimpleNamespace(feature_names_=[str(i) for i in range(11)]), 11) == 11
    assert old_model_columns(types.SimpleNamespace(feature_names_=[str(i) for i in range(7)]), 11) == 7
    assert np.isfinite(X).all()


def test_duplicate_listings_never_push_ndcg_above_one(tmp_path):
    judge = LLMJudge(tmp_path / "labels.jsonl", paid=False)
    a = {"query": "phone", "rank": 1, "product_id": 1, "name": "A", "final_price": 1}
    a2 = {**a, "rank": 2, "product_id": 2}                  # same name + price = same key
    b = {"query": "phone", "rank": 1, "product_id": 3, "name": "B", "final_price": 1}
    topk = {"query": {"phone": [a, a2]}, "find": {"phone": [b]}}
    labels = {judge.key("phone", a): 3, judge.key("phone", b): 2}
    res = t18_eval.score(topk, labels, judge, {"phone": "phone"})
    ideal = 7 + 7 / math.log2(3) + 3 / 2                 # pool: A twice (3, 3), B once (2)
    assert res["query"]["per_query"][0]["ndcg@10"] == pytest.approx((7 + 7 / math.log2(3)) / ideal, abs=1e-4)
    assert res["find"]["per_query"][0]["ndcg@10"] == pytest.approx(3 / ideal, abs=1e-4)
