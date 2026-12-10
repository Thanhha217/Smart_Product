"""ViT-B-32 weights come from the read-only models mount when the pinned file is there (no 605 MB download
when the container is recreated); anything else falls back to the HF Hub tag, as before."""
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import open_clip_functions as ocf  # noqa: E402


def _pin(monkeypatch, data: bytes):
    monkeypatch.setattr(ocf, "B32_WEIGHTS_SHA256", hashlib.sha256(data).hexdigest())


def test_no_env_uses_the_hub_tag(monkeypatch):
    monkeypatch.delenv("OPENCLIP_B32_WEIGHTS", raising=False)
    assert ocf.b32_pretrained() == ocf.B32_HUB_TAG == "laion2b_s34b_b79k"


def test_missing_file_falls_back_to_the_hub(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENCLIP_B32_WEIGHTS", str(tmp_path / "absent.safetensors"))
    assert ocf.b32_pretrained() == ocf.B32_HUB_TAG


def test_pinned_file_is_used(monkeypatch, tmp_path):
    f = tmp_path / "w.safetensors"
    f.write_bytes(b"weights")
    _pin(monkeypatch, b"weights")
    monkeypatch.setenv("OPENCLIP_B32_WEIGHTS", str(f))
    assert ocf.b32_pretrained() == str(f)


def test_wrong_sha256_is_refused(monkeypatch, tmp_path):
    f = tmp_path / "w.safetensors"
    f.write_bytes(b"other weights")
    _pin(monkeypatch, b"weights")
    monkeypatch.setenv("OPENCLIP_B32_WEIGHTS", str(f))
    assert ocf.b32_pretrained() == ocf.B32_HUB_TAG


def test_load_passes_the_local_path_and_records_the_source(monkeypatch, tmp_path):
    f = tmp_path / "w.safetensors"
    f.write_bytes(b"weights")
    _pin(monkeypatch, b"weights")
    monkeypatch.setenv("OPENCLIP_B32_WEIGHTS", str(f))
    seen = {}

    def fake_create(name, pretrained):
        seen["args"] = (name, pretrained)
        return type("M", (), {"eval": lambda self: self})(), None, "preprocess"

    monkeypatch.setattr(ocf, "_model", None)
    monkeypatch.setattr(ocf.open_clip, "create_model_and_transforms", fake_create)
    monkeypatch.setattr(ocf.open_clip, "get_tokenizer", lambda name: "tok")
    ocf._load_model()
    assert seen["args"] == ("ViT-B-32", str(f)) and ocf.b32_source() == "local"


def test_pinned_hash_is_the_hf_blob():
    # blob id of open_clip_model.safetensors in laion/CLIP-ViT-B-32-laion2B-s34B-b79K (checked 10/12/2026)
    assert ocf.B32_WEIGHTS_SHA256 == "ac4f8c4b88af6d963118cbf40ad93176d092abbedfcb752601ae1866352656e6"
