"""Build images_marqo.faiss: one Marqo-Ecommerce-L vector per row of the `image` table, from the
catalogue picture cropped with BiRefNet (photo search option (b), docs/research/image-search-marqo.md).

A separate file next to images.faiss (ViT-B-32), which is never written here: the ranking service
reads this one only when IMAGE_BACKBONE=marqo, and falls back to images.faiss when it is missing or
does not match the running model (ranking_system/marqo_search.py).

For every image row, in id order:
  1. the picture's bytes, as tools.rebuild_image_index gets them (cache dir, robots.txt, a delay per shop);
  2. its BiRefNet mask: <mask-dir>/<sha256 of the bytes>.png when a previous run (or the offline
     evaluation) computed it, otherwise computed now on CPU onnxruntime and saved there;
  3. the picture composited on white, cut to the mask's box + 4 % margin, padded to a white square
     (tools/birefnet_crop.py, the evaluated rule), sent as PNG (lossless) to clip-provider
     /encode-image-marqo, the endpoint a photo query uses (the query itself is NOT cropped);
  4. added under its image id to IndexIDMap2(IndexFlatIP(1024)) (exact search, as evaluated).
Pictures shared by several rows are masked and encoded once. A picture that cannot be fetched,
decoded or encoded is left out and listed in the manifest.

Output (written to temporary files, then renamed): the index, a meta JSON next to it (same name,
.json: model, revision, weights sha256, preprocessing, crop model and its sha256, count, ids) and
optionally a manifest CSV (one line per image row).

Run inside an etl-worker container on the stack's network, with the faiss volume, the models
directory (read-only) and a cache directory mounted:
    python -m tools.build_marqo_image_index --cache-dir /cache/pictures --mask-dir /cache/masks \
        --birefnet /models/u2net/birefnet-general.onnx --manifest /cache/marqo_manifest.csv
Options: --out (default images_marqo.faiss next to FAISS_IMAGE_INDEX_PATH), --dry-run, --limit N,
--delay S, --threads N (onnxruntime).
"""
from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import hashlib
import io
import json
import os
import time
from collections import defaultdict
from pathlib import Path

from tools import rebuild_image_index as rb
from tools.birefnet_crop import BIREFNET_URL, CROP_PARAMS, MaskModel, crop_on_white

DIM = 1024
INDEX_NAME = "images_marqo.faiss"
FORMAT = 1


def default_out(image_index_path: str) -> Path:
    return Path(image_index_path).with_name(INDEX_NAME)


def meta_path(index_path: Path) -> Path:
    return Path(index_path).with_suffix(".json")


def check_out_path(out: Path, protected: list[str]) -> None:
    """Refuse to write over the B-32 indexes (images.faiss, products.faiss) or under their names."""
    target = os.path.realpath(out)
    for path in protected:
        if not path:
            continue
        if target == os.path.realpath(path) or Path(out).name == Path(path).name:
            raise SystemExit(f"--out {out} would overwrite {path}: the Marqo index must be a separate file")
    if Path(out).suffix != ".faiss":
        raise SystemExit(f"--out {out}: expected a .faiss file name")


def png_base64(picture) -> str:
    buf = io.BytesIO()
    picture.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def load_mask(sha: str, picture, mask_dir: Path, model: MaskModel):
    """(mask, 'cached' | 'computed'): the cached PNG for these bytes, or a new mask saved there."""
    from PIL import Image
    path = mask_dir / f"{sha}.png"
    if path.exists():
        mask = Image.open(path)
        mask.load()
        return mask, "cached"
    mask = model.mask(picture)
    tmp = path.with_suffix(".png.part")
    mask.save(tmp, format="PNG")
    os.replace(tmp, path)
    return mask, "computed"


def build_vectors(rows, fetch, encode, mask_dir: Path, mask_model: MaskModel, log_every: int = 100):
    """rows: (image_id, product_id, url). fetch(url) -> (bytes | None, status); encode(png_base64) ->
    clip-provider answer {embedding, revision, weights_sha256, ...}.

    Returns (manifest rows in id order, {image_id: vector}, stats, model answers seen)."""
    from PIL import Image
    by_sha: dict[str, list[float]] = {}
    sha_info: dict[str, dict] = {}
    results, vectors = [], {}
    stats: dict[str, int] = defaultdict(int)
    models_seen: set[tuple] = set()
    for n, (image_id, product_id, url) in enumerate(sorted(rows, key=lambda r: r[0]), 1):
        data, status = fetch(url)
        sha = hashlib.sha256(data).hexdigest() if data else ""
        row = {"image_id": image_id, "product_id": product_id, "image_url": url, "sha256": sha,
               "bytes": len(data) if data else 0, "status": status, "mask": "", "cropped": "", "indexed": False}
        if data and sha not in by_sha and sha not in sha_info:
            try:
                picture = Image.open(io.BytesIO(data))
                picture.load()
                mask, mask_status = load_mask(sha, picture.convert("RGB"), mask_dir, mask_model)
                stats[f"mask_{mask_status}"] += 1
                cropped_picture, cropped = crop_on_white(picture, mask)
                stats["cropped" if cropped else "not_cropped"] += 1
                answer = encode(png_base64(cropped_picture))
                vector = answer["embedding"]
                if len(vector) != DIM:
                    raise ValueError(f"dimension {len(vector)} != {DIM}")
                models_seen.add((answer.get("model"), answer.get("revision"), answer.get("weights_sha256")))
                by_sha[sha] = vector
                sha_info[sha] = {"mask": mask_status, "cropped": cropped}
            except SystemExit:
                raise
            except Exception as error:     # one bad picture is listed, the run goes on
                sha_info[sha] = {"error": f"failed_{type(error).__name__}"}
        if data:
            info = sha_info.get(sha, {})
            if "error" in info:
                row["status"] = info["error"]
            else:
                row.update(mask=info["mask"], cropped=info["cropped"], indexed=True)
                vectors[image_id] = by_sha[sha]
        stats[row["status"]] += 1
        results.append(row)
        if log_every and n % log_every == 0:
            print(f"{n}/{len(rows)} rows, {len(vectors)} vectors, {dict(stats)}", flush=True)
    return results, vectors, dict(stats), models_seen


def write_index(vectors: dict[int, list[float]], path: Path, meta: dict) -> int:
    """IndexIDMap2(IndexFlatIP(DIM)) of the vectors (already L2-normalised by clip-provider, stored as
    returned, as in the evaluation) under their image ids; index then meta written next to their
    final names and renamed. The meta's count lets the ranking service notice a mismatched pair."""
    import faiss
    import numpy as np
    index = faiss.IndexIDMap2(faiss.IndexFlatIP(DIM))
    ids = sorted(vectors)
    if ids:
        index.add_with_ids(np.asarray([vectors[i] for i in ids], dtype="float32"), np.asarray(ids, dtype=np.int64))
    meta = {**meta, "count": int(index.ntotal), "dim": DIM,
            "ids_sha256": hashlib.sha256(np.asarray(ids, dtype=np.int64).tobytes()).hexdigest()}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_index, tmp_meta = Path(f"{path}.build.tmp"), Path(f"{meta_path(path)}.build.tmp")
    faiss.write_index(index, str(tmp_index))
    tmp_meta.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_index, path)
    os.replace(tmp_meta, meta_path(path))
    return index.ntotal


def write_manifest(results, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["image_id", "product_id", "image_url", "sha256", "bytes", "status", "mask", "cropped", "indexed"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)


def build_meta(clip_info: dict, mask_model: MaskModel, rows_total: int, stats: dict, seconds: float) -> dict:
    return {
        "format": FORMAT,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "ids": "image.id",
        "index_type": "IndexIDMap2(IndexFlatIP)",
        "metric": "inner_product (vectors L2-normalised)",
        "model": clip_info.get("model"),
        "repo": clip_info.get("repo"),
        "revision": clip_info.get("revision"),
        "weights_sha256": clip_info.get("weights_sha256"),
        "preprocess": {
            "index": "BiRefNet crop on white (tools/birefnet_crop.py), then the model's transform",
            "query": "uncropped, the model's transform",
            "model_transform": clip_info.get("preprocess_cfg"),
            "crop": CROP_PARAMS,
        },
        "crop_model": {"name": "birefnet-general (rembg release v0.0.0 BiRefNet-general-epoch_244.onnx)",
                       "url": BIREFNET_URL, "file": mask_model.model_file.name,
                       "md5": mask_model.md5, "sha256": mask_model.sha256,
                       "onnxruntime": mask_model.onnxruntime_version, "providers": ["CPUExecutionProvider"],
                       "note": "md5/sha256 null = model file absent, every mask came from the cache"},
        "image_rows": rows_total,
        "stats": stats,
        "seconds": round(seconds, 1),
    }


def main() -> None:
    import requests
    from sqlalchemy import text
    from sqlmodel import Session

    from data import engine
    # same defaults as data.process.data_loader, not imported: it opens both B-32 indexes at import
    FAISS_INDEX_PATH = os.environ.get("FAISS_INDEX_PATH", "/opt/faiss_index/products.faiss")
    FAISS_IMAGE_INDEX_PATH = os.environ.get("FAISS_IMAGE_INDEX_PATH", "/opt/faiss_index/images.faiss")

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=None, help=f"default: {INDEX_NAME} next to FAISS_IMAGE_INDEX_PATH")
    ap.add_argument("--cache-dir", type=Path, default=None, help="downloaded pictures (tools.rebuild_image_index cache)")
    ap.add_argument("--mask-dir", type=Path, required=True, help="BiRefNet masks, <sha256>.png (reused, new ones saved)")
    ap.add_argument("--birefnet", type=Path, default=Path(os.environ.get("BIREFNET_ONNX", "/models/u2net/birefnet-general.onnx")))
    ap.add_argument("--threads", type=int, default=int(os.environ.get("BIREFNET_THREADS", "4")))
    ap.add_argument("--manifest", type=Path, default=None)
    ap.add_argument("--delay", type=float, default=rb.DEFAULT_DELAY_S)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true", help="fetch, mask and encode; write no index")
    args = ap.parse_args()

    out = args.out or default_out(FAISS_IMAGE_INDEX_PATH)
    check_out_path(out, [FAISS_IMAGE_INDEX_PATH, FAISS_INDEX_PATH])
    clip_url = os.environ.get("OPEN_CLIP_PROVIDER_URL", "http://smartproductfinder-backend-clip-provider:8067")
    session = requests.Session()
    session.headers["User-Agent"] = rb.USER_AGENT

    clip_info = session.get(f"{clip_url}/marqo", timeout=30).json()
    if not clip_info.get("loaded"):
        raise SystemExit(f"clip-provider at {clip_url}: Marqo picture tower not loaded ({clip_info.get('error')})")

    def get(url):
        return session.get(url, timeout=30)

    throttle, robots = rb.HostThrottle(args.delay), rb.Robots(get)

    def fetch(url):
        return rb.fetch_bytes(url, args.cache_dir, get, throttle, robots)

    def encode(image_base64):
        resp = session.post(f"{clip_url}/encode-image-marqo", json={"image_base64": image_base64}, timeout=300)
        resp.raise_for_status()
        return resp.json()

    with Session(engine) as db:
        rows = [tuple(r) for r in db.exec(text("SELECT id, product_id, image_url FROM image ORDER BY id")).all()]
    total = len(rows)
    if args.limit:
        rows = rows[: args.limit]
    for directory in (args.cache_dir, args.mask_dir):
        if directory:
            directory.mkdir(parents=True, exist_ok=True)
    print(f"image rows: {total}; building {out} from {len(rows)} rows; "
          f"model {clip_info['model']}@{clip_info['revision'][:12]}; {FAISS_IMAGE_INDEX_PATH} is not touched", flush=True)

    mask_model = MaskModel(args.birefnet, threads=args.threads)
    if args.birefnet.is_file():
        mask_model.verify()          # recorded in the meta even when every mask is cached
    started = time.monotonic()
    results, vectors, stats, models_seen = build_vectors(rows, fetch, encode, args.mask_dir, mask_model)
    seconds = time.monotonic() - started
    expected = (clip_info["model"], clip_info["revision"], clip_info["weights_sha256"])
    if models_seen - {expected}:
        raise SystemExit(f"clip-provider answered with another model during the run: {models_seen}")
    print(f"{len(vectors)}/{len(rows)} rows encoded in {seconds:.0f} s; {stats}", flush=True)
    if args.manifest:
        write_manifest(results, args.manifest)
        print(f"manifest: {args.manifest}", flush=True)
    if args.dry_run:
        print("dry run: no index written", flush=True)
        return
    meta = build_meta(clip_info, mask_model, total, stats, seconds)
    count = write_index(vectors, out, meta)
    print(f"AFTER {out}: {count} vectors; meta {meta_path(out)}", flush=True)


if __name__ == "__main__":
    main()
