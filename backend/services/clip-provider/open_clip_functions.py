import base64
import io
import os
import threading
import time

import open_clip
import requests
import torch
from PIL import Image

import marqo_image

_model = None
_preprocess = None
_tokenizer = None
# Requests arriving while the model downloads must wait for that one download, not start their own.
_load_lock = threading.Lock()

# Fewer threads than cores: several requests run at once, and 8 threads per call on
# an 8-core machine thrash (measured: 6-12 s per sentence instead of milliseconds).
torch.set_num_threads(int(os.environ.get("TORCH_NUM_THREADS", "4")))


def _load_model():
    global _model, _preprocess, _tokenizer
    if _model is not None:
        return
    with _load_lock:
        if _model is not None:
            return
        print("Loading OpenCLIP model...", flush=True)
        model, _, preprocess = open_clip.create_model_and_transforms('ViT-B-32', pretrained='laion2b_s34b_b79k')
        model.eval()  # create_model_and_transforms returns the model in training mode
        _tokenizer = open_clip.get_tokenizer('ViT-B-32')
        _preprocess = preprocess
        _model = model  # set last: a non-None model means everything is ready
        print("OpenCLIP loaded!", flush=True)


def model_loaded() -> bool:
    return _model is not None


_warm = {"b32_ms": None}


def warm_up_b32() -> None:
    """Load ViT-B-32, then one text and one picture forward pass, so the first request after a restart
    does not pay model loading and kernel set-up (a cold photo search took 4.7 s before 10/12/2026)."""
    _load_model()
    started = time.perf_counter()
    encode_text("warm up")
    with torch.inference_mode():
        _model.encode_image(_preprocess(Image.new("RGB", (300, 300), (255, 255, 255))).unsqueeze(0))
    _warm["b32_ms"] = 1000 * (time.perf_counter() - started)
    print(f"OpenCLIP ViT-B-32 warm-up forward passes: {_warm['b32_ms']:.0f} ms", flush=True)


def _warm_all() -> None:
    try:
        warm_up_b32()
    except Exception as error:    # the request path still loads lazily
        print(f"ViT-B-32 warm-up failed: {type(error).__name__}: {error}", flush=True)
    try:
        marqo_image.warm_up()
    except Exception as error:
        print(f"Marqo warm-up failed: {type(error).__name__}: {error}", flush=True)


def b32_warmup_ms():
    return _warm["b32_ms"]


def preload_in_background() -> None:
    """Load and warm up both models at startup instead of on the first request: ViT-B-32 first (text
    search and the default picture path), then the Marqo-Ecommerce-L picture tower when MARQO_MODEL_DIR
    is set (marqo_image.py)."""
    threading.Thread(target=_warm_all, daemon=True).start()


@torch.inference_mode()
def encode_text(text):
    _load_model()
    return _model.encode_text(_tokenizer([text])).squeeze().tolist()


@torch.inference_mode()
def encode_texts(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    """Many texts in one call: batching is ~20x faster per text than one request each."""
    _load_model()
    out: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        out.extend(_model.encode_text(_tokenizer(texts[start:start + batch_size])).tolist())
    return out


class BadImage(ValueError):
    """The bytes sent are not a picture PIL can open (answered with HTTP 400, not 500)."""


def open_picture(raw: bytes):
    """PIL picture of the bytes (decoded now), or BadImage."""
    try:
        picture = Image.open(io.BytesIO(raw))
        picture.load()
    except Exception as error:
        raise BadImage(f"not a readable image ({type(error).__name__})") from error
    return picture


def _image_input(raw: bytes):
    return _preprocess(open_picture(raw)).unsqueeze(0)


def decode_base64(image_base64: str) -> bytes:
    if "," in image_base64:
        image_base64 = image_base64.split(",")[1]
    try:
        return base64.b64decode(image_base64, validate=False)
    except Exception as error:
        raise BadImage("not base64") from error


@torch.inference_mode()
def encode_image_from_url(image_url: str):
    """Vector of the picture at image_url, or None when it cannot be downloaded or opened."""
    _load_model()
    try:
        image_source = requests.get(image_url, timeout=30)
        if image_source.status_code >= 400 or not image_source.content:
            return None
        return _model.encode_image(_image_input(image_source.content)).squeeze().tolist()
    except Exception as error:   # one bad picture must not fail the product's other pictures
        print(f"encode_image_from_url failed for {image_url}: {type(error).__name__}", flush=True)
        return None


def encode_images_from_urls(image_urls: list[str]):
    """One entry per URL, in order; None where a picture failed. etl-worker pairs entry i with
    picture i (data_loader.load_data_into_database), so a failure must not shift the others: before
    09/12/2026 failed pictures were dropped and a later picture's vector went to the wrong image row."""
    return [encode_image_from_url(image_url) for image_url in image_urls]


@torch.inference_mode()
def encode_image_from_base64(image_base64: str):
    _load_model()
    return _model.encode_image(_image_input(decode_base64(image_base64))).squeeze().tolist()


def encode_image_marqo_from_base64(image_base64: str) -> list[float]:
    """Marqo-Ecommerce-L vector (1024, L2-normalised) of the uploaded picture, uncropped.
    BadImage for unreadable bytes, marqo_image.MarqoUnavailable when the tower is off."""
    return marqo_image.encode_picture(open_picture(decode_base64(image_base64)))
