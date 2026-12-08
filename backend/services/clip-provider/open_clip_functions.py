import base64
import io
import os
import threading

import open_clip
import requests
import torch
from PIL import Image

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


def preload_in_background() -> None:
    """Start downloading/loading the model at startup instead of on the first request."""
    threading.Thread(target=_load_model, daemon=True).start()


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


def _image_input(raw: bytes):
    try:
        picture = Image.open(io.BytesIO(raw))
        picture.load()
    except Exception as error:
        raise BadImage(f"not a readable image ({type(error).__name__})") from error
    return _preprocess(picture).unsqueeze(0)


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
    if "," in image_base64:
        image_base64 = image_base64.split(",")[1]
    try:
        raw = base64.b64decode(image_base64, validate=False)
    except Exception as error:
        raise BadImage("not base64") from error
    return _model.encode_image(_image_input(raw)).squeeze().tolist()
