"""Backbone evaluation code: offline_rows (--image-only), mean aggregation, the BiRefNet crop box,
paired statistics and diagnostics. The tiny vectors / id lists test arithmetic only; they are not results."""
import sys
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.modules.setdefault("catboost", types.SimpleNamespace())

faiss = pytest.importorskip("faiss")

from evaluation import image_search_eval  # noqa: E402
from evaluation.image_backbone_eval import (  # noqa: E402
    QueryFromOtherSet, check_alignment, collapse_mean_to_products, compare, compare_markdown, compare_pairs,
    compare_pairs_markdown, crop_box, crop_on_white, diagnostics, holm, image_to_product, load_asymmetric, main,
    mcnemar_exact, paired, retained_share, search_rows,
)


def _index(vectors: dict[int, list[float]]):
    ids = np.array(sorted(vectors), dtype="int64")
    mat = np.array([vectors[i] for i in ids], dtype="float32")
    faiss.normalize_L2(mat)
    index = faiss.IndexIDMap2(faiss.IndexFlatIP(mat.shape[1]))
    index.add_with_ids(mat, ids)
    return index


# picture id -> product id; product 10 has two pictures
MAPPING = {1: 10, 2: 10, 3: 20, 4: 30}
VECTORS = {1: [1.0, 0.0, 0.0], 2: [0.0, 0.0, 1.0], 3: [0.9, 0.3, 0.0], 4: [0.6, 0.8, 0.0]}
QUERY = {"query_id": "q30", "query_product_id": "30", "query_image_id": "4", "category": "laptops",
         "query_shop": "FPT", "truth_ids": "20", "exclude_ids": "30"}


def test_offline_rows_image_only_writes_no_both_mode():
    rows = image_search_eval.offline_rows([QUERY], _index(VECTORS), MAPPING, None)
    assert [r["mode"] for r in rows] == ["offline_image"]
    assert rows[0]["rank"] == 1 and rows[0]["hit@1"] == 1      # the query's own product 30 is left out
    assert rows[0]["top5"] == "20;10"


def test_offline_rows_with_text_index_adds_both():
    text = _index({10: [0.6, 0.8, 0.0], 20: [0.0, 0.0, 1.0], 30: [0.6, 0.8, 0.0]})
    rows = image_search_eval.offline_rows([QUERY], _index(VECTORS), MAPPING, text)
    assert [r["mode"] for r in rows] == ["offline_image", "offline_both"]
    assert rows[1]["top5"].split(";")[0] == "10"                # text score of product 10 is 1.0


def test_image_only_flag_reaches_cmd_offline(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(image_search_eval, "cmd_offline", lambda args: seen.update(image_only=args.image_only))
    image_search_eval.main(["offline", "--queries", str(tmp_path / "q.csv"), "--out", str(tmp_path / "o.csv"),
                            "--image-only"])
    assert seen == {"image_only": True}


def test_mean_aggregation_differs_from_max():
    ids, scores = [1, 3, 2], [0.95, 0.9, 0.1]
    assert collapse_mean_to_products(ids, scores, MAPPING) == [(20, 0.9), (10, pytest.approx(0.525))]
    assert collapse_mean_to_products([-1, 9, 3], [1.0, 1.0, 0.5], MAPPING) == [(20, 0.5)]


def test_search_rows_labels_and_aggregation():
    index = _index(VECTORS)
    q = dict(QUERY, query_image_id="1", query_product_id="10", truth_ids="20", exclude_ids="10")
    rows_max = search_rows([q], index, MAPPING, "A0-none", "max")
    rows_mean = search_rows([q], index, MAPPING, "A0-none", "mean")
    assert rows_max[0]["mode"] == "A0-none-max" and rows_mean[0]["mode"] == "A0-none-mean"
    assert rows_max[0]["hit@1"] == 1


def test_image_to_product_from_manifest():
    assert image_to_product([{"image_id": "5", "product_id": "7"}]) == {5: 7}


def test_crop_box_margin_threshold_and_fallback():
    mask = np.zeros((100, 200), dtype="uint8")
    mask[20:70, 50:150] = 255                      # 100 wide, 50 high
    mask[0, 0] = 127                               # below the threshold
    assert crop_box(mask) == (46, 18, 154, 72)     # 4 % of 100 = 4, 4 % of 50 = 2
    tiny = np.zeros((100, 100), dtype="uint8")
    tiny[0:5, 0:5] = 255                           # 0.25 % of the picture
    assert crop_box(tiny) is None
    edge = np.zeros((10, 10), dtype="uint8")
    edge[:, :] = 200
    assert crop_box(edge) == (0, 0, 10, 10)        # clipped to the picture


def test_crop_on_white_pads_to_a_white_square():
    from PIL import Image
    picture = Image.new("RGB", (200, 100), (0, 0, 255))
    mask = np.zeros((100, 200), dtype="uint8")
    mask[20:70, 50:150] = 255
    out, cropped = crop_on_white(picture, Image.fromarray(mask))
    assert cropped and out.size == (108, 108)
    assert out.getpixel((0, 0)) == (255, 255, 255)          # padding
    assert out.getpixel((54, 54)) == (0, 0, 255)            # the object
    same, cropped = crop_on_white(picture, Image.fromarray(np.zeros((100, 200), dtype="uint8")))
    assert not cropped and same.size == (200, 100)


def test_mcnemar_exact_values():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(3, 3) == 1.0
    assert mcnemar_exact(0, 5) == pytest.approx(0.0625)
    assert mcnemar_exact(1, 9) == pytest.approx(22 / 1024)


def test_holm_adjustment():
    adj = holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adj == {"a": pytest.approx(0.03), "c": pytest.approx(0.06), "b": pytest.approx(0.06)}


def _row(qid, h1, h5, mode, top5="", cat="laptops"):
    return {"query_id": qid, "hit@1": h1, "hit@5": h5, "mode": mode, "top5": top5, "category": cat}


def test_paired_difference_and_discordant_counts():
    base = [_row("a", 1, 1, "A"), _row("b", 0, 1, "A"), _row("c", 0, 0, "A"), _row("d", 0, 0, "A")]
    cand = [_row("a", 1, 1, "B"), _row("b", 1, 1, "B"), _row("c", 1, 1, "B"), _row("d", 0, 1, "B")]
    res = paired(base, cand, 1)
    assert res["diff"] == pytest.approx(0.5)
    assert (res["only_baseline"], res["only_candidate"]) == (0, 2)
    assert res["mcnemar_p"] == pytest.approx(0.5)
    with pytest.raises(ValueError):
        paired(base, cand[:3], 1)


PRODUCTS = [
    {"id": "1", "platform": "Điện Máy Xanh", "category": "laptops", "name": "Laptop Asus Vivobook", "display_name": "Asus Vivobook X"},
    {"id": "2", "platform": "Thế Giới Di Động", "category": "laptops", "name": "Laptop Asus Zenbook", "display_name": "Asus Zenbook Y"},
    {"id": "3", "platform": "FPT Shop", "category": "laptops", "name": "Laptop Lenovo LOQ", "display_name": "Lenovo LOQ Z"},
]
QUERIES = [{"query_id": "q1", "query_product_id": "1"}]


def test_diagnostics_same_shop_counts_mobile_world_as_one_shop():
    d = diagnostics([_row("q1", 0, 0, "A", "2;3")], {"q1": QUERIES[0]}, {int(p["id"]): p for p in PRODUCTS})
    assert d["same_shop_top1_count"] == 1 and d["right_brand_top1_count"] == 1
    d = diagnostics([_row("q1", 0, 0, "A", "3")], {"q1": QUERIES[0]}, {int(p["id"]): p for p in PRODUCTS})
    assert d["same_shop_top1_count"] == 0 and d["right_brand_top1_count"] == 0


def test_compare_adds_paired_stats_and_holm_to_candidates_only():
    rows = [_row("q1", 0, 1, "A0-none-max", "2"), _row("q1", 1, 1, "A1-none-max", "3")]
    meta = {"A1-none": {"ms_per_picture_total": 5.0, "peak_vram_mib": 900.0, "dim": 1024}}
    res = compare(rows, "A0-none-max", QUERIES, PRODUCTS, meta)
    assert "vs_baseline" not in res["configs"]["A0-none-max"]
    cand = res["configs"]["A1-none-max"]
    assert cand["vs_baseline"]["top1"]["diff"] == 1.0
    assert "mcnemar_p_holm" in cand["vs_baseline"]["top5"]
    assert cand["encode"]["peak_vram_mib"] == 900.0
    with pytest.raises(ValueError):
        compare(rows, "missing", QUERIES, PRODUCTS)


def test_compare_markdown_shows_gpu_forward_time_next_to_total():
    rows = [_row("q1", 0, 1, "A0-none-max", "2"), _row("q1", 1, 1, "A1-none-max", "3")]
    meta = {"A1-none": {"ms_per_picture_total": 50.0, "ms_per_picture_forward": 20.0, "peak_vram_mib": 900.0}}
    md = compare_markdown(compare(rows, "A0-none-max", QUERIES, PRODUCTS, meta))
    a1 = next(line for line in md.splitlines() if line.startswith("| A1-none-max |"))
    assert "| 20.0 (50.0) | 900 |" in a1
    a0 = next(line for line in md.splitlines() if line.startswith("| A0-none-max |"))
    assert "baseline" in a0 and a0.endswith("| — | — |")


def test_visual_subset_rebases_offsets_and_needs_a_contiguous_block():
    from evaluation.image_backbone_eval import visual_subset
    header = {"logit_scale": {"dtype": "F32", "shape": [], "data_offsets": [0, 4]},
              "text.w": {"dtype": "F32", "shape": [2], "data_offsets": [4, 12]},
              "visual.b": {"dtype": "F32", "shape": [1], "data_offsets": [20, 24]},
              "visual.a": {"dtype": "F32", "shape": [2], "data_offsets": [12, 20]}}
    new, lo, hi = visual_subset(header)
    assert (lo, hi) == (12, 24)
    assert new == {"visual.a": {"dtype": "F32", "shape": [2], "data_offsets": [0, 8]},
                   "visual.b": {"dtype": "F32", "shape": [1], "data_offsets": [8, 12]}}
    header["visual.b"]["data_offsets"] = [28, 32]
    with pytest.raises(ValueError):
        visual_subset(header)
    with pytest.raises(ValueError):
        visual_subset({"text.w": header["text.w"]})


def test_download_range_writes_chunks_at_their_offsets(monkeypatch, tmp_path):
    from evaluation import image_backbone_eval as ibe
    import io
    source = bytes(range(256)) * 4
    calls = []

    class Flaky(io.BytesIO):
        def read(self, n=-1):                     # the first answer of every chunk drops after 10 bytes
            if self.drop and self.tell() >= 10:
                raise ConnectionResetError
            return super().read(min(n, 10) if self.drop else n)

    def stream(url, a, b, timeout=60):
        calls.append(a)
        r = Flaky(source[a:b + 1])
        r.drop = calls.count(a) == 1 and a % 64 == 36   # chunk starts (100 + k*64) are 36 mod 64
        return r

    monkeypatch.setattr(ibe, "_http_stream", stream)
    monkeypatch.setattr(ibe.time, "sleep", lambda s: None)
    dest = tmp_path / "blob"
    ibe.download_range("http://x", 100, 899, dest, workers=3, chunk=64)
    assert dest.read_bytes() == source[100:900]
    assert not (tmp_path / "blob.parts").exists()
    assert len(calls) > 13                        # 13 chunks, the dropped ones asked again from byte 10


def test_rate_limit_sleeps_when_ahead_of_the_budget(monkeypatch):
    from evaluation import image_backbone_eval as ibe
    clock = {"t": 100.0}
    slept = []
    monkeypatch.setattr(ibe.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(ibe.time, "sleep", lambda s: slept.append(s))
    limit = ibe.RateLimit(1000)                    # 1000 bytes/s
    assert limit.wait(500) == pytest.approx(0.5)   # 500 bytes at t=0 -> half a second early
    clock["t"] += 2.0
    assert limit.wait(500) == 0.0                  # 1000 bytes after 2 s: under the rate
    assert slept == [pytest.approx(0.5)]
    assert ibe.RateLimit(None).wait(10 ** 9) == 0.0


# ---- asymmetric crop (query vectors from one set, index from another) ------------------------------

def _emb_dir(path, vectors: dict[int, list[float]], order=None, meta=None):
    """Write an embedding dir like `embed` does (vectors.npy, ids.npy, index.faiss, embed.json)."""
    import json
    order = order or sorted(vectors)
    path.mkdir(parents=True)
    ids = np.array(order, dtype="int64")
    mat = np.array([vectors[i] for i in order], dtype="float32")
    faiss.normalize_L2(mat)
    index = faiss.IndexIDMap2(faiss.IndexFlatIP(mat.shape[1]))
    index.add_with_ids(mat, ids)
    np.save(path / "vectors.npy", mat)
    np.save(path / "ids.npy", ids)
    faiss.write_index(index, str(path / "index.faiss"))
    (path / "embed.json").write_text(json.dumps(meta or {"model": "m", "pretrained": "p", "weights_sha256": "s"}))
    return path


# "cropped" set: picture 4 (the query) now points at product 10's picture 1, not at product 20
CROPPED = {1: [0.0, 1.0, 0.0], 2: [0.0, 0.0, 1.0], 3: [1.0, 0.0, 0.0], 4: [0.0, 1.0, 0.1]}


def test_asymmetric_query_vector_comes_from_query_set_and_ranking_from_index_set(tmp_path):
    q = _emb_dir(tmp_path / "none", VECTORS)
    x = _emb_dir(tmp_path / "crop", CROPPED)
    index = load_asymmetric(q, x)
    assert isinstance(index, QueryFromOtherSet) and index.ntotal == 4
    expect = np.array(VECTORS[4], dtype="float32") / np.linalg.norm(VECTORS[4])
    assert index.reconstruct(4) == pytest.approx(expect, abs=1e-6)
    # uncropped query [0.6, 0.8, 0] on the cropped index: picture 1 (0.8) > picture 3 (0.6) -> product 10 first
    rows = image_search_eval.offline_rows([QUERY], index, MAPPING, None)
    assert rows[0]["top5"].split(";")[0] == "10"
    # symmetric on the uncropped set: product 20 first (truth)
    rows = image_search_eval.offline_rows([QUERY], _index(VECTORS), MAPPING, None)
    assert rows[0]["top5"].split(";")[0] == "20"


def test_asymmetric_with_the_same_set_on_both_sides_equals_symmetric(tmp_path):
    d = _emb_dir(tmp_path / "a", VECTORS)
    sym = image_search_eval.offline_rows([QUERY], _index(VECTORS), MAPPING, None)
    asym = image_search_eval.offline_rows([QUERY], load_asymmetric(d, d), MAPPING, None)
    assert sym == asym


def test_check_alignment_errors_clearly_on_mismatch():
    check_alignment([1, 2, 3], [1, 2, 3], 4, 4, {"model": "m"}, {"model": "m"})
    with pytest.raises(ValueError, match="id count"):
        check_alignment([1, 2, 3], [1, 2], 4, 4)
    with pytest.raises(ValueError, match="differ at row 1"):
        check_alignment([1, 2, 3], [1, 3, 2], 4, 4)
    with pytest.raises(ValueError, match="duplicate"):
        check_alignment([1, 1, 3], [1, 1, 3], 4, 4)
    with pytest.raises(ValueError, match="dimension"):
        check_alignment([1, 2], [1, 2], 512, 1024)
    with pytest.raises(ValueError, match="model differs"):
        check_alignment([1, 2], [1, 2], 4, 4, {"model": "ViT-B-32"}, {"model": "marqo"})
    with pytest.raises(ValueError, match="weights_sha256"):
        check_alignment([1, 2], [1, 2], 4, 4, {"model": "m", "weights_sha256": "a"}, {"model": "m", "weights_sha256": "b"})


def test_load_asymmetric_refuses_reordered_or_foreign_sets(tmp_path):
    q = _emb_dir(tmp_path / "q", VECTORS)
    with pytest.raises(ValueError, match="differ at row"):
        load_asymmetric(q, _emb_dir(tmp_path / "rev", CROPPED, order=[4, 3, 2, 1]))
    with pytest.raises(ValueError, match="model"):
        load_asymmetric(q, _emb_dir(tmp_path / "other", CROPPED, meta={"model": "x", "pretrained": "p",
                                                                         "weights_sha256": "s"}))
    # ids.npy says one order, the index file holds another
    bad = _emb_dir(tmp_path / "bad", CROPPED)
    np.save(bad / "ids.npy", np.array([1, 2, 3, 4], dtype="int64"))
    np.save(q / "ids.npy", np.array([1, 2, 3, 4], dtype="int64"))
    faiss.write_index(_index({5: [1.0, 0, 0], 6: [0, 1.0, 0], 7: [0, 0, 1.0], 8: [1.0, 1.0, 0]}), str(bad / "index.faiss"))
    with pytest.raises(ValueError, match="index.faiss ids"):
        load_asymmetric(q, bad)


def test_search_cli_asymmetric_writes_labelled_rows_and_needs_all_three_flags(tmp_path):
    import csv
    q = _emb_dir(tmp_path / "none", VECTORS)
    x = _emb_dir(tmp_path / "crop", CROPPED)
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("image_id,product_id\n" + "".join(f"{i},{p}\n" for i, p in MAPPING.items()))
    queries = tmp_path / "queries.csv"
    with queries.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(QUERY))
        w.writeheader()
        w.writerow(QUERY)
    out = tmp_path / "hits.csv"
    main(["search", "--manifest", str(manifest), "--queries", str(queries), "--query-emb", str(q),
          "--index-emb", str(x), "--label", "C0-qnone-ibiref", "--aggregations", "max", "--out", str(out)])
    rows = list(csv.DictReader(out.open()))
    assert [r["mode"] for r in rows] == ["C0-qnone-ibiref-max"] and rows[0]["top5"].startswith("10")
    with pytest.raises(SystemExit):
        main(["search", "--manifest", str(manifest), "--queries", str(queries), "--query-emb", str(q),
              "--out", str(out)])


def test_retained_share():
    assert retained_share(0.6, 0.4, 0.8)["share"] == pytest.approx(0.5)
    assert retained_share(0.9, 0.4, 0.8)["share"] == pytest.approx(1.25)
    assert retained_share(0.5, 0.4, 0.4)["share"] is None
    assert retained_share(0.5, 0.4, 0.3)["share"] is None
    assert retained_share(0.5, 0.40, 0.44, n=100)["unstable"] is True       # 4 queries
    assert retained_share(0.5, 0.40, 0.45, n=100)["unstable"] is False      # 5 queries


def test_compare_pairs_holm_per_family_and_markdown():
    rows = [_row("q1", 0, 1, "A0-none-max", "2"), _row("q1", 1, 1, "B0-birefnet-max", "3"),
            _row("q1", 1, 1, "C0-qnone-ibiref-max", "3")]
    fam = {"primary": [("C0-qnone-ibiref-max", "A0-none-max"), ("C0-qnone-ibiref-max", "B0-birefnet-max")],
           "secondary": [("C0-qnone-ibiref-max", "A0-none-max")]}
    res = compare_pairs(rows, fam, QUERIES, PRODUCTS, [("C0-qnone-ibiref-max", "A0-none-max", "B0-birefnet-max")])
    assert res["families"]["primary"]["holm_over"] == 4 and res["families"]["secondary"]["holm_over"] == 2
    first = res["families"]["primary"]["pairs"][0]
    assert first["top1"]["diff"] == 1.0 and "mcnemar_p_holm" in first["top5"]
    assert res["retention"][0]["top1"]["share"] == pytest.approx(1.0)
    assert res["retention"][0]["top5"]["share"] is None          # no top-5 gap to keep
    assert set(res["configs"]) == {"A0-none-max", "B0-birefnet-max", "C0-qnone-ibiref-max"}
    md = compare_pairs_markdown(res)
    assert "Family `primary` (Holm over 4)" in md and "| C0-qnone-ibiref-max | A0-none-max | B0-birefnet-max | 100 % (gap < 5 queries) | — |" in md
    with pytest.raises(ValueError, match="not in the hits"):
        compare_pairs(rows, {"x": [("missing", "A0-none-max")]}, QUERIES, PRODUCTS)
