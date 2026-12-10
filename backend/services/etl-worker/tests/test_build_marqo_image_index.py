"""tools.build_marqo_image_index + tools.birefnet_crop: the evaluated crop rule, masks cached by sha256,
one vector per image row under its image id, meta that matches the index, images.faiss never
written. No network, no database, no onnxruntime (the mask model is a stand-in)."""
import base64
import io
import json

import numpy as np
import pytest
from PIL import Image

from tools import birefnet_crop as bc
from tools import build_marqo_image_index as bm


def _png_bytes(size=(40, 20), colour=(200, 0, 0)):
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


# ---- crop rule (copied from the evaluation; parameters fixed) ----

def test_crop_parameters_are_the_preregistered_ones():
    assert (bc.MASK_THRESHOLD, bc.CROP_MARGIN, bc.MIN_FOREGROUND) == (128, 0.04, 0.01)
    assert bc.BIREFNET_MD5 == "7a35a0141cbbc80de11d9c9a28f52697"


def test_crop_box_widens_by_margin_and_clips():
    mask = np.zeros((100, 200), dtype=np.uint8)
    mask[20:70, 50:150] = 255                      # box 100 wide, 50 high
    assert bc.crop_box(mask) == (46, 18, 154, 72)   # 4 % of the side on each side
    mask[:, :] = 0
    mask[0:100, 0:10] = 255
    assert bc.crop_box(mask)[0] == 0                # clipped at the border


def test_crop_box_none_below_min_foreground():
    mask = np.zeros((100, 100), dtype=np.uint8)
    mask[0:5, 0:1] = 255                            # 0.05 % of the picture
    assert bc.crop_box(mask) is None


def test_crop_on_white_gives_white_square_and_keeps_object():
    picture = Image.new("RGB", (200, 100), (0, 0, 255))       # blue background
    mask = np.zeros((100, 200), dtype=np.uint8)
    mask[40:60, 20:180] = 255                                  # wide object
    out, cropped = bc.crop_on_white(picture, Image.fromarray(mask))
    assert cropped and out.size[0] == out.size[1]
    px = np.asarray(out)
    assert tuple(px[0, 0]) == (255, 255, 255)                  # padding and removed background are white
    assert tuple(px[px.shape[0] // 2, px.shape[1] // 2]) == (0, 0, 255)   # the object stays


def test_crop_on_white_keeps_original_when_no_foreground():
    picture = Image.new("RGB", (30, 30), (1, 2, 3))
    out, cropped = bc.crop_on_white(picture, Image.new("L", (30, 30), 0))
    assert not cropped and out.size == (30, 30)


def test_mask_model_refuses_other_file(tmp_path):
    f = tmp_path / "other.onnx"
    f.write_bytes(b"not birefnet")
    with pytest.raises(SystemExit, match="birefnet-general"):
        bc.MaskModel(f, session_factory=lambda p: None).mask(Image.new("RGB", (4, 4)))


# ---- index build ----

class _FakeMaskModel:
    """Foreground = the left half of the picture; counts calls."""
    model_file = bc.Path("birefnet-general.onnx")
    md5 = sha256 = onnxruntime_version = None

    def __init__(self):
        self.calls = 0

    def mask(self, picture):
        self.calls += 1
        w, h = picture.size
        m = np.zeros((h, w), dtype=np.uint8)
        m[:, : w // 2] = 255
        return Image.fromarray(m)


def _encoder(seen):
    def encode(png_b64):
        picture = Image.open(io.BytesIO(base64.b64decode(png_b64)))
        seen.append(picture.size)
        vec = np.zeros(bm.DIM, dtype=np.float32)
        vec[len(seen) % bm.DIM] = 1.0
        return {"embedding": vec.tolist(), "model": "marqo-ecommerce-embeddings-L", "revision": "r", "weights_sha256": "w"}
    return encode


def test_build_crops_masks_once_per_picture_and_keeps_image_ids(tmp_path):
    pics = {"u1": _png_bytes((40, 20)), "u2": _png_bytes((40, 20), (0, 200, 0)), "bad": b"not a picture"}
    fetch = lambda url: (pics.get(url), "cached") if url in pics else (None, "http_404")
    seen, model = [], _FakeMaskModel()
    rows = [(5, 50, "u2"), (1, 10, "u1"), (2, 10, "u1"), (3, 30, "missing"), (4, 40, "bad")]
    results, vectors, stats, models = bm.build_vectors(rows, fetch, _encoder(seen), tmp_path, model, log_every=0)
    assert [r["image_id"] for r in results] == [1, 2, 3, 4, 5]
    assert sorted(vectors) == [1, 2, 5]
    assert vectors[1] == vectors[2]                  # same bytes: one mask, one encode
    assert model.calls == 2 and len(seen) == 2
    assert seen[0] == (21, 21)                       # left half 20x20 + 4 % margin (1 px) clipped, white square
    assert {r["image_id"]: r["status"] for r in results}[3] == "http_404"
    assert {r["image_id"]: r["status"] for r in results}[4].startswith("failed_")
    assert all(r["cropped"] is True for r in results if r["indexed"])
    assert models == {("marqo-ecommerce-embeddings-L", "r", "w")}
    assert sorted(p.name for p in tmp_path.glob("*.png")) == sorted(
        f"{bm.hashlib.sha256(pics[u]).hexdigest()}.png" for u in ("u1", "u2"))


def test_cached_mask_is_reused_not_recomputed(tmp_path):
    data = _png_bytes((40, 20))
    sha = bm.hashlib.sha256(data).hexdigest()
    full = Image.new("L", (40, 20), 255)              # cached mask: whole picture is foreground
    full.save(tmp_path / f"{sha}.png")
    seen, model = [], _FakeMaskModel()
    results, _, stats, _ = bm.build_vectors([(1, 1, "u")], lambda u: (data, "cached"), _encoder(seen), tmp_path, model, log_every=0)
    assert model.calls == 0 and stats["mask_cached"] == 1 and results[0]["mask"] == "cached"
    assert seen == [(40, 40)]                        # whole 40x20 picture (margin clipped), padded to a square


def test_out_path_never_the_b32_indexes(tmp_path):
    images, products = str(tmp_path / "images.faiss"), str(tmp_path / "products.faiss")
    for bad in (tmp_path / "images.faiss", tmp_path / "other" / "images.faiss", tmp_path / "products.faiss"):
        with pytest.raises(SystemExit, match="separate file"):
            bm.check_out_path(bad, [images, products])
    with pytest.raises(SystemExit, match=".faiss"):
        bm.check_out_path(tmp_path / "images_marqo.json", [images, products])
    bm.check_out_path(tmp_path / "images_marqo.faiss", [images, products])
    assert bm.default_out("/opt/faiss_index/images.faiss") == bc.Path("/opt/faiss_index/images_marqo.faiss")


def test_write_index_ids_meta_and_images_faiss_untouched(tmp_path):
    import faiss
    images = tmp_path / "images.faiss"
    images.write_bytes(b"B-32 index bytes")
    vectors = {}
    for image_id in (30, 10, 20):
        v = np.zeros(bm.DIM, dtype=np.float32)
        v[image_id] = 1.0
        vectors[image_id] = v.tolist()
    out = bm.default_out(str(images))
    count = bm.write_index(vectors, out, {"model": "marqo-ecommerce-embeddings-L", "revision": "r", "weights_sha256": "w"})
    assert count == 3 and images.read_bytes() == b"B-32 index bytes"
    index = faiss.read_index(str(out))
    assert index.d == bm.DIM and index.ntotal == 3
    assert sorted(int(i) for i in faiss.vector_to_array(index.id_map)) == [10, 20, 30]
    scores, ids = index.search(np.asarray([vectors[20]], dtype=np.float32), 1)
    assert int(ids[0][0]) == 20 and scores[0][0] == pytest.approx(1.0)
    meta = json.loads(bm.meta_path(out).read_text())
    assert meta["count"] == 3 and meta["dim"] == 1024 and meta["revision"] == "r"
    assert not list(tmp_path.glob("*.tmp"))


def test_meta_records_model_crop_and_counts(tmp_path):
    model = _FakeMaskModel()
    meta = bm.build_meta({"model": "marqo-ecommerce-embeddings-L", "repo": "Marqo/marqo-ecommerce-embeddings-L",
                          "revision": "92e3b26", "weights_sha256": "abc", "preprocess_cfg": {"size": [256, 256]}},
                         model, 1111, {"cropped": 983}, 12.0)
    assert meta["ids"] == "image.id" and meta["image_rows"] == 1111
    assert meta["preprocess"]["query"].startswith("uncropped")
    assert meta["preprocess"]["crop"]["crop_margin"] == 0.04
    assert meta["crop_model"]["url"] == bc.BIREFNET_URL
    assert meta["weights_sha256"] == "abc" and meta["revision"] == "92e3b26"
