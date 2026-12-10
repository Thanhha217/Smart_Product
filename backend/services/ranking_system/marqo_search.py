"""Photo search with Marqo-Ecommerce-L (IMAGE_BACKBONE=marqo): the uploaded picture, uncropped, is
encoded by clip-provider /encode-image-marqo and searched in images_marqo.faiss, whose vectors are
the catalogue pictures cropped with BiRefNet (etl-worker tools/build_marqo_image_index.py).
Offline on the 81 T17 queries: top-1 42.0 %, top-5 71.6 % against 21.0 % / 45.7 % for ViT-B-32
(docs/research/image-backbone-eval.md §9; end to end: docs/research/image-search-marqo.md).

Only photo-only queries use it. Text queries keep ViT-B-32 + products.faiss + CatBoost; text + photo
queries keep the ViT-B-32 path too (the two models' vectors and scores are not comparable).

Every way this path can fail -- switch off, index or meta missing or unreadable, index and meta that
do not match, an index built with another model revision than the one clip-provider runs, clip-provider
without the tower (503), timeouts -- raises MarqoUnavailable; ranker.py then logs the reason and
answers with the ViT-B-32 picture path (images.faiss), as before this change.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import numpy as np

MODEL_NAME = "marqo-ecommerce-embeddings-L"
DIM = 1024
BACKBONES = ("b32", "marqo")


class MarqoUnavailable(RuntimeError):
    """The Marqo photo path cannot answer; the caller falls back to ViT-B-32."""


def backbone() -> str:
    """IMAGE_BACKBONE: "marqo" or "b32" (default; anything else counts as b32)."""
    value = os.environ.get("IMAGE_BACKBONE", "b32").strip().lower()
    return value if value in BACKBONES else "b32"


def index_path() -> Path:
    explicit = os.environ.get("FAISS_IMAGE_MARQO_INDEX_PATH", "").strip()
    if explicit:
        return Path(explicit)
    images = os.environ.get("FAISS_IMAGE_INDEX_PATH", "/opt/faiss_index/images.faiss")
    return Path(images).with_name("images_marqo.faiss")


def meta_path(path: Path) -> Path:
    return Path(path).with_suffix(".json")


def validate(index, meta: dict) -> None:
    """MarqoUnavailable unless the index and its meta describe the same Marqo build."""
    if meta.get("model") != MODEL_NAME:
        raise MarqoUnavailable(f"index meta model {meta.get('model')!r} is not {MODEL_NAME}")
    for key in ("revision", "weights_sha256"):
        if not meta.get(key):
            raise MarqoUnavailable(f"index meta has no {key}")
    if int(meta.get("dim", -1)) != DIM or int(index.d) != DIM:
        raise MarqoUnavailable(f"dimension: meta {meta.get('dim')}, index {index.d}, expected {DIM}")
    if int(meta.get("count", -1)) != int(index.ntotal):
        raise MarqoUnavailable(f"index holds {index.ntotal} vectors, its meta says {meta.get('count')}")
    if int(index.ntotal) == 0:
        raise MarqoUnavailable("index is empty")


def check_same_model(meta: dict, answer: dict) -> None:
    """The query vector must come from the model revision the index was built with."""
    for key in ("model", "revision", "weights_sha256"):
        if answer.get(key) != meta.get(key):
            raise MarqoUnavailable(f"clip-provider {key} {answer.get(key)!r} != index {key} {meta.get(key)!r}")


class IndexCache:
    """images_marqo.faiss + meta, read once and again only when either file changes (mtime, size)."""

    def __init__(self, read_index=None):
        self._read_index = read_index
        self._lock = threading.Lock()
        self._key = None
        self._value = None

    def get(self, path: Path):
        meta_file = meta_path(path)
        try:
            key = tuple((p.stat().st_mtime_ns, p.stat().st_size) for p in (path, meta_file))
        except FileNotFoundError as error:
            raise MarqoUnavailable(f"missing: {error.filename}") from error
        with self._lock:
            if key == self._key:
                return self._value
            read_index = self._read_index
            if read_index is None:
                import faiss
                read_index = faiss.read_index
            try:
                index = read_index(str(path))
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception as error:
                raise MarqoUnavailable(f"unreadable index or meta ({type(error).__name__}: {error})") from error
            validate(index, meta)
            self._key, self._value = key, (index, meta)
            print(f"images_marqo.faiss loaded: {index.ntotal} vectors, {meta.get('model')}@"
                  f"{str(meta.get('revision'))[:12]}, built {meta.get('created_at')}", flush=True)
            return self._value


_cache = IndexCache()


def encode_query(image_base64: str, post, clip_url: str, unreadable_error) -> dict:
    """clip-provider answer for the uploaded picture. 400 -> unreadable_error (the same picture is
    unreadable for ViT-B-32 too); any other failure -> MarqoUnavailable."""
    try:
        response = post(f"{clip_url}/encode-image-marqo", json={"image_base64": image_base64}, timeout=60)
    except Exception as error:
        raise MarqoUnavailable(f"clip-provider unreachable ({type(error).__name__})") from error
    if response.status_code == 400:
        try:
            detail = response.json().get("detail", "not a readable image")
        except Exception:
            detail = "not a readable image"
        raise unreadable_error(detail)
    if response.status_code != 200:
        raise MarqoUnavailable(f"clip-provider /encode-image-marqo answered {response.status_code}")
    answer = response.json()
    if len(answer.get("embedding") or []) != DIM:
        raise MarqoUnavailable(f"clip-provider returned {len(answer.get('embedding') or [])} values, expected {DIM}")
    return answer


def query_vector(image_base64: str, post, clip_url: str, unreadable_error, cache: IndexCache | None = None):
    """(index, (1, DIM) float32 query vector) after every check, or MarqoUnavailable."""
    index, meta = (cache or _cache).get(index_path())
    answer = encode_query(image_base64, post, clip_url, unreadable_error)
    check_same_model(meta, answer)
    vector = np.asarray(answer["embedding"], dtype=np.float32).reshape(1, -1)
    return index, vector


def preload() -> None:
    """Read the index at startup (when the switch is on) so the first photo query does not pay for it."""
    if backbone() != "marqo":
        return
    try:
        _cache.get(index_path())
    except MarqoUnavailable as error:
        print(f"IMAGE_BACKBONE=marqo but the Marqo index is unusable ({error}): photo search will use ViT-B-32", flush=True)
