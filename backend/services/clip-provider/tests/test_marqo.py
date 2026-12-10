"""Marqo-Ecommerce-L picture tower: pinned files checked before loading, 1024-d L2-normalised vectors,
503 when the tower is off, 400 for unreadable pictures, both models warmed up at startup, ViT-B-32
endpoints unchanged. The real-weights test runs only where MARQO_MODEL_DIR holds the files."""
import base64
import hashlib
import io
import json
import os
import sys
import threading
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import marqo_image as mi  # noqa: E402
import open_clip_functions as ocf  # noqa: E402


def _png(colour=(10, 20, 30), size=(8, 8)):
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def fresh_state(monkeypatch):
    monkeypatch.setattr(mi, "_state", {"visual": None, "transform": None, "preprocess_cfg": None, "error": None,
                                       "load_seconds": None, "warmup_ms": None})
    return mi._state


def _model_dir(tmp_path, weights=b"weights", config=b"{}", revision=mi.REVISION, repo=mi.REPO, sha=None):
    (tmp_path / mi.WEIGHTS_FILE).write_bytes(weights)
    (tmp_path / mi.CONFIG_FILE).write_bytes(config)
    prov = {"repo": repo, "revision": revision}
    if sha is not None:
        prov["sha256"] = sha
    (tmp_path / mi.PROVENANCE_FILE).write_text(json.dumps(prov))
    return {"weights_sha256": hashlib.sha256(weights).hexdigest(), "config_sha256": hashlib.sha256(config).hexdigest()}


def test_verify_accepts_pinned_files(tmp_path):
    pins = _model_dir(tmp_path)
    paths = mi.verify_files(tmp_path, **pins)
    assert paths["weights"].name == mi.WEIGHTS_FILE


def test_verify_rejects_wrong_weights_sha(tmp_path):
    pins = _model_dir(tmp_path)
    with pytest.raises(mi.MarqoUnavailable, match="weights sha256"):
        mi.verify_files(tmp_path, weights_sha256="0" * 64, config_sha256=pins["config_sha256"])


def test_verify_rejects_wrong_config_sha(tmp_path):
    pins = _model_dir(tmp_path)
    with pytest.raises(mi.MarqoUnavailable, match="open_clip_config"):
        mi.verify_files(tmp_path, weights_sha256=pins["weights_sha256"], config_sha256="0" * 64)


def test_verify_rejects_other_revision(tmp_path):
    pins = _model_dir(tmp_path, revision="main")
    with pytest.raises(mi.MarqoUnavailable, match="pinned"):
        mi.verify_files(tmp_path, **pins)


def test_verify_rejects_missing_file(tmp_path):
    pins = _model_dir(tmp_path)
    (tmp_path / mi.WEIGHTS_FILE).unlink()
    with pytest.raises(mi.MarqoUnavailable, match="missing"):
        mi.verify_files(tmp_path, **pins)


def test_verify_rejects_provenance_sha_that_differs(tmp_path):
    pins = _model_dir(tmp_path, sha="f" * 64)
    with pytest.raises(mi.MarqoUnavailable, match="provenance sha256"):
        mi.verify_files(tmp_path, **pins)


def test_pinned_constants():
    assert mi.REVISION == "92e3b2606e34fe9a91b732229689e9fb9d422929"
    assert mi.WEIGHTS_SHA256 == "7404549ee3bf8f0f5591af6db09736580d3349e524fb4a6e707ead6814d7c4e0"
    assert mi.DIM == 1024


def test_off_without_model_dir(fresh_state, monkeypatch):
    monkeypatch.delenv("MARQO_MODEL_DIR", raising=False)
    assert mi.load() is False
    assert "MARQO_MODEL_DIR" in mi.status()["error"]
    with pytest.raises(mi.MarqoUnavailable):
        mi.encode_picture(Image.new("RGB", (4, 4)))


def test_off_when_sha_check_fails(fresh_state, monkeypatch, tmp_path):
    _model_dir(tmp_path)                       # files exist but are not the pinned weights
    monkeypatch.setenv("MARQO_MODEL_DIR", str(tmp_path))
    loads = []
    monkeypatch.setattr(mi, "load_picture_tower", lambda *a: loads.append(a))
    assert mi.load() is False
    assert loads == []                          # nothing is loaded from unverified files
    assert "sha256" in mi.status()["error"]


class _FakeVisual:
    """Stands in for the tower: a 1024-d vector of 3s (norm 96), not normalised."""

    def __call__(self, batch):
        import torch
        return torch.full((batch.shape[0], mi.DIM), 3.0)


@pytest.fixture()
def fake_tower(fresh_state):
    import torch
    fresh_state.update(visual=_FakeVisual(), transform=lambda picture: torch.zeros(3, 4, 4),
                       preprocess_cfg=dict(mi.EXPECTED_PREPROCESS_CFG))
    return fresh_state


def test_vector_is_1024_and_normalised(fake_tower):
    vec = mi.encode_picture(Image.new("RGB", (4, 4)))
    assert len(vec) == 1024
    assert sum(v * v for v in vec) == pytest.approx(1.0, abs=1e-5)


def test_endpoint_returns_embedding_with_model_identity(fake_tower):
    import main
    body = main.EncodeImageFromBase64DTO(image_base64=base64.b64encode(_png()).decode())
    out = main.encode_image_marqo_endpoint(body)
    assert out["dim"] == 1024 and len(out["embedding"]) == 1024
    assert out["revision"] == mi.REVISION and out["weights_sha256"] == mi.WEIGHTS_SHA256
    assert out["model"] == "marqo-ecommerce-embeddings-L"


def test_endpoint_503_when_tower_off(fresh_state, monkeypatch):
    import main
    from fastapi import HTTPException
    monkeypatch.delenv("MARQO_MODEL_DIR", raising=False)
    body = main.EncodeImageFromBase64DTO(image_base64=base64.b64encode(_png()).decode())
    with pytest.raises(HTTPException) as err:
        main.encode_image_marqo_endpoint(body)
    assert err.value.status_code == 503


def test_endpoint_400_for_unreadable_picture(fake_tower):
    import main
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as err:
        main.encode_image_marqo_endpoint(main.EncodeImageFromBase64DTO(image_base64=base64.b64encode(b"hello").decode()))
    assert err.value.status_code == 400


def test_query_picture_is_not_cropped(fake_tower, monkeypatch):
    """The uploaded picture reaches the transform at its own size (no crop, no resize before it)."""
    seen = []
    transform = fake_tower["transform"]
    fake_tower["transform"] = lambda picture: (seen.append(picture.size), transform(picture))[1]
    ocf.encode_image_marqo_from_base64(base64.b64encode(_png(size=(37, 21))).decode())
    assert seen == [(37, 21)]


def test_preload_warms_up_both_models(monkeypatch):
    calls = []
    done = threading.Event()
    monkeypatch.setattr(ocf, "warm_up_b32", lambda: calls.append("b32"))
    monkeypatch.setattr(mi, "warm_up", lambda: (calls.append("marqo"), done.set()))
    ocf.preload_in_background()
    assert done.wait(2)
    assert calls == ["b32", "marqo"]


def test_b32_warm_up_runs_text_and_picture_passes(monkeypatch):
    calls = []

    class _M:
        def encode_text(self, tokens):
            calls.append("text")
            return type("V", (), {"squeeze": lambda s: s, "tolist": lambda s: [0.0]})()

        def encode_image(self, x):
            calls.append("image")

    monkeypatch.setattr(ocf, "_model", _M())
    monkeypatch.setattr(ocf, "_tokenizer", lambda texts: texts)
    monkeypatch.setattr(ocf, "_preprocess", lambda picture: type("T", (), {"unsqueeze": lambda s, d: s})())
    monkeypatch.setattr(ocf, "_load_model", lambda: None)
    ocf.warm_up_b32()
    assert calls == ["text", "image"] and ocf.b32_warmup_ms() is not None


@pytest.mark.skipif(not os.environ.get("MARQO_MODEL_DIR") or not (Path(os.environ.get("MARQO_MODEL_DIR", "/nonexistent")) / mi.WEIGHTS_FILE).is_file(),
                    reason="needs the Marqo-Ecommerce-L files in MARQO_MODEL_DIR")
def test_real_weights_load_verified_and_encode(fresh_state):
    assert mi.load(), mi.status()["error"]
    assert mi.status()["preprocess_cfg"] == mi.EXPECTED_PREPROCESS_CFG
    vec = mi.encode_picture(Image.new("RGB", (300, 200), (200, 30, 30)))
    assert len(vec) == 1024
    assert sum(v * v for v in vec) == pytest.approx(1.0, abs=1e-5)
