"""Offline text-embedding evaluation: label-free metrics, document template, run helpers.
Tiny synthetic fixtures only (never reported as results). No network, no model, no API key."""
import json
import math
import sys
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.modules.setdefault("catboost", types.SimpleNamespace())

from evaluation import text_embedding_eval as te  # noqa: E402
from evaluation.text_embed_run import top_n  # noqa: E402


def _item(pid, name, price=1_000_000.0, category="Laptops"):
    return {"product_id": pid, "name": name, "final_price": price, "category": category}


def _labels(query, pairs):
    return {te.pair_key(query, it): lab for it, lab in pairs}


# ---- judged@10, lower bound, condensed ------------------------------------------------------

def test_judged_at_k_counts_missing_slots_as_unjudged():
    assert te.judged_at_k([3, None, 0, 2], k=4) == 0.75
    assert te.judged_at_k([3, 2], k=4) == 0.5
    assert te.judged_at_k([], k=10) == 0.0


def test_lower_bound_counts_unlabelled_as_not_relevant():
    assert te.lower_bound([None, 3, None, 1]) == [0, 3, 0, 1]


def test_condensed_drops_unlabelled_and_keeps_order():
    assert te.condensed([None, 3, None, 1, 2]) == [3, 1, 2]


def test_condensed_never_below_lower_bound_on_a_fixture():
    ranked = [None, 3, None, 2, 0, None, 3]
    ideal = [3, 3, 2, 0]
    lb = te.list_scores(te.lower_bound(ranked), ideal)
    cd = te.list_scores(te.condensed(ranked), ideal)
    assert lb["mrr"] == 0.5 and cd["mrr"] == 1.0
    assert lb["p@10"] == cd["p@10"] == 0.3
    assert cd["ndcg@10"] > lb["ndcg@10"]


def test_list_scores_values():
    s = te.list_scores([3, 0, 2], [3, 2, 0])
    assert s["p@10"] == pytest.approx(0.2)
    assert s["mrr"] == 1.0
    ideal = 7 + 3 / math.log2(3)
    assert s["ndcg@10"] == pytest.approx((7 + 3 / math.log2(4)) / ideal)
    assert te.list_scores([], [])["ndcg@10"] == 0.0


def test_ideal_pool_uses_max_copies_in_one_list_and_only_labelled_items():
    q = "laptop gaming"
    a, b, c = _item(1, "A"), _item(2, "B"), _item(3, "C")
    dup = _item(4, "A")                                   # same name and price as a: same label key
    labels = _labels(q, [(a, 3), (b, 1)])
    pools = te.ideal_pools([{q: [a, dup, c]}, {q: [b, a]}], labels)
    assert sorted(pools[q]) == [1, 3, 3]


# ---- category accuracy, budget ---------------------------------------------------------------

def test_category_accuracy_counts_missing_slots_as_wrong():
    items = [_item(1, "x"), _item(2, "y", category="Tablets"), _item(3, "z")]
    assert te.category_accuracy(items, "Laptops", k=4) == 0.5
    assert te.category_accuracy(items, "Laptops", k=10) == pytest.approx(0.2)


def test_every_intended_category_maps_to_a_database_category():
    cats = te.load_categories()
    in_scope = {c for c in cats.values() if c != "out_of_scope"}
    assert in_scope == set(te.QUERY_CATEGORY_TO_DB)
    assert set(te.QUERY_CATEGORY_TO_DB.values()) == set(te.CATEGORY_VI)
    assert all(q in cats for q in te.load_queries())


@pytest.mark.parametrize("query, ceiling", [
    ("điện thoại xiaomi dưới 5 triệu", 5_000_000), ("tai nghe bluetooth nhét tai dưới 1 triệu", 1_000_000),
    ("laptop under 15 million", 15_000_000), ("dưới 2,5 triệu", 2_500_000),
    ("cheap gaming laptop", None), ("máy tính xách tay giá rẻ", None), ("laptop rtx 4060", None),
])
def test_parse_budget(query, ceiling):
    assert te.parse_budget(query) == ceiling


def test_budget_satisfaction_unknown_price_is_not_met():
    items = [_item(1, "a", 900_000), _item(2, "b", None), _item(3, "c", 1_000_000), _item(4, "d", 1_200_000)]
    assert te.budget_satisfaction(items, 1_000_000, k=4) == 0.5


# ---- per-query record, pairs to label, paired test --------------------------------------------

def test_query_record_on_a_fixture():
    q = "tai nghe bluetooth nhét tai dưới 1 triệu"
    good = _item(1, "Tai nghe A", 800_000, "Headphones & Earbuds")
    bad = _item(2, "Đồng hồ B", 500_000, "Smartwatches")
    new = _item(3, "Tai nghe C", 1_500_000, "Headphones & Earbuds")
    labels = _labels(q, [(good, 3), (bad, 0)])
    rec = te.query_record(q, [new, good, bad], labels, [3, 0], "headphones")
    assert rec["judged@10"] == pytest.approx(0.2)
    assert rec["lb_mrr"] == 0.5 and rec["cond_mrr"] == 1.0
    assert rec["cat_acc@10"] == pytest.approx(0.2)
    assert rec["first_right_category_rank"] == 1 and rec["right_category_in_top10"] == 2
    assert rec["first_known_relevant_rank"] == 2
    assert rec["budget@10"] == pytest.approx(0.2)
    assert rec["budget_and_category@10"] == pytest.approx(0.1)
    assert rec["unlabelled_keys@10"] == [te.pair_key(q, new)]


def test_pairs_to_label_dedupes_by_name_and_price_and_cuts_at_k():
    q = "ipad pro m4"
    a, a2, b, c = _item(1, "iPad"), _item(2, "iPad"), _item(3, "iPad Pro"), _item(4, "iPad Mini")
    todo = te.pairs_to_label({q: [a, a2, b, c]}, _labels(q, [(b, 3)]), [q], k=3)
    assert len(todo) == 1 and next(iter(todo.values()))["product_id"] == 1


def test_paired_difference_and_counts():
    a = [{"query": str(i), "m": 1.0} for i in range(6)]
    b = [{"query": str(i), "m": 0.0 if i < 4 else 1.0} for i in range(6)]
    r = te.paired(a, b, "m")
    assert r["n"] == 6 and r["wins"] == 4 and r["ties"] == 2 and r["losses"] == 0
    assert r["mean_diff"] == pytest.approx(4 / 6, abs=1e-4)
    assert r["p_permutation"] < 0.2


# ---- document template and run helpers -----------------------------------------------------------

def test_full_template_is_fixed_and_ordered():
    p = {"name": "Laptop ASUS TUF A15", "display_name": "ASUS TUF A15", "final_price": 19990000.0,
         "category": "Laptops", "specs": [["Màu sắc", "Đen"], ["RAM", "16 GB"], ["Loại CPU", "Ryzen 7"],
                                          ["RAM", "32 GB"], ["Card màn hình", ""]]}
    assert te.build_document(p, "full") == ("Laptop ASUS TUF A15\nASUS TUF A15\nDanh mục: Laptops (Laptop)\n"
                                            "Giá: 19.990.000 đồng\nLoại CPU: Ryzen 7\nRAM: 16 GB")
    assert te.build_document(p, "name") == "Laptop ASUS TUF A15"


def test_full_template_skips_missing_fields_and_caps_specs():
    specs = [[k, "x" * 200] for k in te.KEY_SPECS]
    doc = te.build_document({"name": "N", "display_name": "n", "final_price": None, "category": None,
                             "specs": specs}, "full")
    lines = doc.split("\n")
    assert lines[0] == "N" and not any(l.startswith(("Giá", "Danh mục")) for l in lines)
    assert len(lines) == 1 + te.MAX_SPECS
    assert all(len(l.split(": ", 1)[1]) == te.MAX_SPEC_VALUE_CHARS for l in lines[1:])
    with pytest.raises(ValueError):
        te.build_document({"name": "N"}, "other")


def test_top_n_is_exact_and_breaks_ties_by_product_id():
    docs = np.array([[1.0, 0.0], [0.0, 1.0], [1.0, 0.0]], dtype=np.float32)
    hits = top_n(np.array([[1.0, 0.0]], dtype=np.float32), docs, [30, 20, 10], 2)
    assert [pid for pid, _ in hits[0]] == [10, 30]


def test_load_run_attaches_name_price_category(tmp_path):
    path = tmp_path / "run.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in [
        {"query": "q", "rank": 2, "product_id": 5}, {"query": "q", "rank": 1, "product_id": 7}]), encoding="utf-8")
    products = {5: {"product_id": 5, "name": "five", "final_price": 1.0, "category": "Tablets"},
                7: {"product_id": 7, "name": "seven", "final_price": 2.0, "category": "Laptops"}}
    run = te.load_run(path, products)
    assert [r["name"] for r in run["q"]] == ["seven", "five"]
    assert run["q"][1]["category"] == "Tablets"


def test_pair_key_same_for_int_and_float_price():
    assert te.pair_key("q", {"name": "A", "final_price": 4990000}) == te.pair_key("q", {"name": "A", "final_price": 4990000.0})
    assert te.pair_key("q", {"name": "A", "final_price": None}) != te.pair_key("q", {"name": "A", "final_price": 0})


def test_markdown_tables_from_a_tiny_result():
    cell = {"mean": 0.5, "ci95": [0.4, 0.6]}
    rec = {"query": "q", "category": "laptop", "cat_acc@10": 0.5, "right_category_in_top10": 5,
           "right_category_in_top50": 9, "first_right_category_rank": 2}
    res = {"systems": {"S": {"summary": {**{m: cell for m in te.SUMMARY_METRICS},
                                         "zero_known_relevant_in_top10": 1},
                             "per_query": [rec]}},
           "paired": {"S_vs_S0": {"lb_p@10": {"mean_diff": 0.1, "ci95": [0.0, 0.2], "p_permutation": 0.04,
                                              "wins": 3, "losses": 1, "ties": 0}}},
           "pairs_to_label": {"S": {"distinct_pairs": 7, "cost_usd_at_t18_rate": 0.03}, "cost_per_pair_usd": 0.004},
           "failing_queries_s0": ["q"]}
    md = te.markdown_tables(res)
    assert "| S | 0.500 (0.40–0.60)" in md
    assert "| S_vs_S0 | lb_p@10 | +0.100 (+0.00 to +0.20) | 0.0400 | 3/1/0 |" in md
    assert "laptop 0.50 (n=1)" in md and "| S | 7 | 0.03 |" in md and "| q | 5/10 · 9 · #2 |" in md


# ---- rows to judge, label merge ---------------------------------------------------------------

from evaluation import text_embedding_judge_rows as jr  # noqa: E402


def test_judge_rows_have_the_t18_judge_fields_and_dedupe():
    details = {5: {"product_id": 5, "name": "Laptop A", "platform": "FPT Shop", "final_price": 9990000,
                   "product_rating": 0.9, "review_count": 3, "description": "d" * 900, "category_name": "Laptops",
                   "product_url": "u"}}
    pairs = [{"query": "q", "product_id": 5, "name": "Laptop A", "final_price": 9990000},
             {"query": "q", "product_id": 5, "name": "Laptop A", "final_price": 9990000.0}]
    rows = jr.judge_rows(pairs, details)
    assert len(rows) == 1
    r = rows[0]
    assert r["final_price"] == 9990000.0 and isinstance(r["final_price"], float)
    assert len(r["description"]) == 600 and r["platform"] == "FPT Shop" and r["review_count"] == 3
    assert te.pair_key("q", r) == te.pair_key("q", pairs[0])


def test_judge_rows_refuse_a_changed_product():
    details = {5: {"product_id": 5, "name": "Laptop B", "final_price": 1.0}}
    with pytest.raises(ValueError):
        jr.judge_rows([{"query": "q", "product_id": 5, "name": "Laptop A", "final_price": 1.0}], details)


def test_merge_labels_keeps_the_first_file_on_duplicates(tmp_path):
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    a.write_text(json.dumps({"key": "k1", "label": 3}) + "\n", encoding="utf-8")
    b.write_text("\n".join(json.dumps(r) for r in [{"key": "k1", "label": 0}, {"key": "k2", "label": 2}]),
                 encoding="utf-8")
    merged = jr.merge_labels([a, b])
    assert [(r["key"], r["label"]) for r in merged] == [("k1", 3), ("k2", 2)]
