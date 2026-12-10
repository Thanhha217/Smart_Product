"""Marqo-Ecommerce-L picture tower for photo search (image -> 1024-d vector), next to the ViT-B-32 model.

Only the picture tower is loaded: the weights file holds the `visual.*` tensors of
Marqo/marqo-ecommerce-embeddings-L `open_clip_model.safetensors` at a pinned Hugging Face revision
(Apache-2.0, https://huggingface.co/Marqo/marqo-ecommerce-embeddings-L). The architecture and the
preprocessing (256 px, bicubic, squash, mean/std 0.5) come from the repo's `open_clip_config.json`
at the same revision. Loading, preprocessing and normalisation are copied from the offline
evaluation that measured this model (ranking_system/evaluation/image_backbone_eval.py
load_picture_tower / cmd_embed, branch feature/image-crop-index-only; docs/research/image-backbone-eval.md),
so production vectors are the measured ones.

Files are read from a read-only models directory (MARQO_MODEL_DIR, e.g. /models/visual):
    marqo-ecommerce-embeddings-L.safetensors          picture-tower weights (sha256 checked at startup)
    marqo-ecommerce-embeddings-L.open_clip_config.json architecture + preprocessing (sha256 checked)
    marqo-ecommerce-embeddings-L.json                 provenance written when the tower was fetched
                                                      (repo, revision, sha256): revision checked
Nothing is downloaded. Missing directory or a check that fails: the tower stays off, the reason is in
status(), /encode-image-marqo answers 503 and the ranking service falls back to ViT-B-32.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

MODEL_NAME = "marqo-ecommerce-embeddings-L"
REPO = "Marqo/marqo-ecommerce-embeddings-L"
REVISION = "92e3b2606e34fe9a91b732229689e9fb9d422929"
WEIGHTS_SHA256 = "7404549ee3bf8f0f5591af6db09736580d3349e524fb4a6e707ead6814d7c4e0"
CONFIG_SHA256 = "1a38e4ec799700285402bf84ce0eae6a7ac91ce1707b491c66f9ac1c92d3eb1d"
DIM = 1024

WEIGHTS_FILE = f"{MODEL_NAME}.safetensors"
CONFIG_FILE = f"{MODEL_NAME}.open_clip_config.json"
PROVENANCE_FILE = f"{MODEL_NAME}.json"


class MarqoUnavailable(RuntimeError):
    """The tower is off (not configured, files missing, a check failed, or still loading failed)."""


_lock = threading.Lock()
_state: dict = {"visual": None, "transform": None, "preprocess_cfg": None, "error": None,
                "load_seconds": None, "warmup_ms": None}


def model_dir() -> Path | None:
    value = os.environ.get("MARQO_MODEL_DIR", "").strip()
    return Path(value) if value else None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_files(directory: Path, weights_sha256: str = WEIGHTS_SHA256, config_sha256: str = CONFIG_SHA256,
                 revision: str = REVISION) -> dict:
    """Paths of the three files after the checks; raises MarqoUnavailable naming the first failed check."""
    paths = {"weights": directory / WEIGHTS_FILE, "config": directory / CONFIG_FILE,
             "provenance": directory / PROVENANCE_FILE}
    for key, path in paths.items():
        if not path.is_file():
            raise MarqoUnavailable(f"{key} file missing: {path}")
    try:
        provenance = json.loads(paths["provenance"].read_text(encoding="utf-8"))
    except Exception as error:
        raise MarqoUnavailable(f"provenance file unreadable: {paths['provenance']} ({type(error).__name__})") from error
    if provenance.get("repo") != REPO or provenance.get("revision") != revision:
        raise MarqoUnavailable(f"provenance {provenance.get('repo')}@{provenance.get('revision')} "
                               f"is not the pinned {REPO}@{revision}")
    got = sha256_file(paths["config"])
    if got != config_sha256:
        raise MarqoUnavailable(f"open_clip_config.json sha256 {got} != pinned {config_sha256}")
    got = sha256_file(paths["weights"])
    if got != weights_sha256:
        raise MarqoUnavailable(f"weights sha256 {got} != pinned {weights_sha256}")
    if provenance.get("sha256") not in (None, got):
        raise MarqoUnavailable(f"provenance sha256 {provenance.get('sha256')} != file sha256 {got}")
    return paths


# What the offline evaluation used (embed.json of B4-birefnet / A4-none, 10/12/2026): the tower is
# refused if this open_clip build would preprocess differently.
EXPECTED_PREPROCESS_CFG = {"size": [256, 256], "mode": "RGB", "mean": [0.5, 0.5, 0.5], "std": [0.5, 0.5, 0.5],
                           "interpolation": "bicubic", "resize_mode": "squash", "fill_color": 0}
EXPECTED_TRANSFORM = ("Compose(\n    Resize(size=(256, 256), interpolation=bicubic, max_size=None, antialias=True)\n"
                      "    MaybeConvertMode()\n    MaybeToTensor()\n    Normalize(mean=(0.5, 0.5, 0.5), std=(0.5, 0.5, 0.5))\n)")


def load_picture_tower(weights: Path, config_json: Path):
    """(picture tower in eval mode, inference transform, preprocessing cfg).

    Same tower and transform as image_backbone_eval.load_picture_tower --config-json, built without the
    text tower: open_clip's own _build_vision_tower on the config's model_cfg (what CustomTextCLIP
    does for `.visual`), `visual.*` tensors loaded with strict=True, and open_clip's inference
    transform for the config's preprocess_cfg with the tower's input size (what create_model sets).
    The evaluation built the whole model then kept `.visual`: ~4.1 GB peak RSS against ~1.5 GB here,
    same vectors (cosine 1.0000 on catalogue pictures, tests/test_marqo.py and the report)."""
    from dataclasses import asdict

    from open_clip.model import _build_vision_tower
    from open_clip.transform import PreprocessCfg, image_transform_v2
    from safetensors.torch import load_file
    cfg = json.loads(Path(config_json).read_text(encoding="utf-8"))
    model_cfg, prep = cfg["model_cfg"], cfg.get("preprocess_cfg", {})
    visual = _build_vision_tower(model_cfg["embed_dim"], model_cfg["vision_cfg"],
                                 quick_gelu=bool(prep.get("quick_gelu", False)), cast_dtype=None)
    state = {k[len("visual."):]: v for k, v in load_file(str(weights)).items() if k.startswith("visual.")}
    visual.load_state_dict(state, strict=True, assign=True)   # assign: no second copy of the weights
    del state
    used = asdict(PreprocessCfg())
    used.update({k: (tuple(v) if isinstance(v, list) else v) for k, v in prep.items() if k in used})
    used["size"] = visual.image_size
    transform = image_transform_v2(PreprocessCfg(**used), is_train=False)
    used = {k: (list(v) if isinstance(v, tuple) else v) for k, v in used.items()}
    if used != EXPECTED_PREPROCESS_CFG or str(transform) != EXPECTED_TRANSFORM:
        raise MarqoUnavailable(f"preprocessing differs from the evaluated one: {used} / {transform}")
    return visual.eval(), transform, used


def load() -> bool:
    """Load once (thread-safe). True when the tower is ready; the reason is kept in status() otherwise."""
    if _state["visual"] is not None:
        return True
    with _lock:
        if _state["visual"] is not None:
            return True
        if _state["error"] is not None:
            return False
        directory = model_dir()
        if directory is None:
            _state["error"] = "MARQO_MODEL_DIR is not set"
            return False
        started = time.perf_counter()
        try:
            paths = verify_files(directory)
            visual, transform, used = load_picture_tower(paths["weights"], paths["config"])
        except MarqoUnavailable as error:
            _state["error"] = str(error)
        except Exception as error:     # a broken file must not take the B-32 endpoints down
            _state["error"] = f"load failed: {type(error).__name__}: {error}"
        else:
            _state.update(transform=transform, preprocess_cfg=used, load_seconds=time.perf_counter() - started)
            _state["visual"] = visual      # set last: non-None means ready
        if _state["error"]:
            print(f"Marqo-Ecommerce-L picture tower OFF: {_state['error']}", flush=True)
            return False
        print(f"Marqo-Ecommerce-L picture tower loaded in {_state['load_seconds']:.1f} s "
              f"({REPO}@{REVISION[:12]}, weights sha256 {WEIGHTS_SHA256[:12]}...)", flush=True)
        return True


def loaded() -> bool:
    return _state["visual"] is not None


def status() -> dict:
    return {"model": MODEL_NAME, "repo": REPO, "revision": REVISION, "weights_sha256": WEIGHTS_SHA256,
            "dim": DIM, "configured": model_dir() is not None, "loaded": loaded(), "error": _state["error"],
            "preprocess_cfg": _state["preprocess_cfg"], "load_seconds": _state["load_seconds"],
            "warmup_ms": _state["warmup_ms"]}


def encode_picture(picture) -> list[float]:
    """L2-normalised 1024-d vector of a PIL picture (the picture is NOT cropped here: queries are
    embedded as uploaded; the index tool crops catalogue pictures before calling this)."""
    import torch
    if not load():
        raise MarqoUnavailable(_state["error"] or "not loaded")
    with torch.inference_mode():
        out = _state["visual"](torch.stack([_state["transform"](picture)]))
        if isinstance(out, (tuple, list)):
            out = out[0]
        out = torch.nn.functional.normalize(out.float(), dim=-1)
    return out[0].tolist()


def warm_up() -> None:
    """One forward pass on a blank picture so the first real request does not pay kernel set-up."""
    from PIL import Image
    if not load():
        return
    started = time.perf_counter()
    encode_picture(Image.new("RGB", (300, 300), (255, 255, 255)))
    _state["warmup_ms"] = 1000 * (time.perf_counter() - started)
    print(f"Marqo-Ecommerce-L warm-up forward pass: {_state['warmup_ms']:.0f} ms", flush=True)
