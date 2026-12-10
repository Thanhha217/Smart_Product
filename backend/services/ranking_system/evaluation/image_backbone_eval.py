"""Offline comparison of pretrained image backbones for photo search (picture -> same product).

Same 81 cross-shop queries, truth and leave-out as T17 (evaluation/image_search_eval.py,
evaluation/image_queries/catalogue_cross_shop_queries.csv). Only the picture vectors change:
every picture of the T17 rebuild manifest (1,111 rows, id = image.id) is encoded again from the
rebuild cache with the backbone under test, put in an exact IndexIDMap2(IndexFlatIP), and the
queries are run through image_search_eval.offline_rows (query vector = the stored vector of the
query picture, collapse to products, hits after the leave-out). No database is needed: picture ->
product comes from the manifest, shop / brand of a product from a products CSV export.

Sub-commands (run in a throwaway GPU container or venv; nothing here touches a running service):
  masks    BiRefNet (MIT; rembg's `birefnet-general` ONNX) soft mask of every cached picture -> PNG per sha256
  embed    backbone + preprocessing (none | birefnet) -> vectors.npy, ids.npy, index.faiss, embed.json
  search   embedding dir(s) -> per-query hits CSV, aggregation max (production) and mean;
           --query-emb / --index-emb: query vectors from one set, index from another (asymmetric crop)
  compare  hits CSVs -> summarize() per config, paired bootstrap + exact McNemar vs the baseline,
           same-shop top-1 rate, right-brand rate, encode time, peak VRAM -> JSON + Markdown
  compare-pairs  hits CSVs + explicit (candidate, reference) pairs, Holm per family, share of gain kept

The grid of configurations is fixed before any run (see docs/research/image-backbone-eval.md).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation.image_search_eval import (  # noqa: E402
    KS, N_BOOT, SEED, _cache_file, _read_csv, _write_csv, brand_word, offline_rows, parse_ids, shop_group,
    summarize,
)
from evaluation.metrics import bootstrap_ci  # noqa: E402

_HERE = Path(__file__).resolve()
# the committed T17 query set (repo root evaluation/image_queries/); None when only backend/services is mounted
DEFAULT_QUERIES = (_HERE.parents[4] / "evaluation" / "image_queries" / "catalogue_cross_shop_queries.csv"
                   if len(_HERE.parents) > 4 else None)

# crop parameters, fixed before the first run (pre-registration)
MASK_THRESHOLD = 128          # mask byte value counted as foreground (0.5)
CROP_MARGIN = 0.04            # of the box side, each side
MIN_FOREGROUND = 0.01         # below this share of the picture the original picture is used


# ---- pure helpers (tested) -----------------------------------------------------------------------

def image_to_product(manifest: list[dict]) -> dict[int, int]:
    return {int(r["image_id"]): int(r["product_id"]) for r in manifest}


def collapse_mean_to_products(image_ids, scores, image_to_product: dict, n: int | None = None):
    """[(product_id, mean score of its pictures)] best first. Needs the scores of every picture of a
    product (search the whole index); ids < 0 and unknown pictures are skipped; ties keep the order
    in which products first appear."""
    total: dict[int, float] = defaultdict(float)
    count: dict[int, int] = defaultdict(int)
    order: list[int] = []
    for image_id, score in zip(image_ids, scores):
        image_id = int(image_id)
        if image_id < 0 or image_id not in image_to_product:
            continue
        pid = int(image_to_product[image_id])
        if pid not in count:
            order.append(pid)
        total[pid] += float(score)
        count[pid] += 1
    position = {pid: i for i, pid in enumerate(order)}
    ranked = sorted(order, key=lambda pid: (-total[pid] / count[pid], position[pid]))
    if n is not None:
        ranked = ranked[:n]
    return [(pid, total[pid] / count[pid]) for pid in ranked]


def crop_box(mask, threshold: int = MASK_THRESHOLD, margin: float = CROP_MARGIN,
             min_foreground: float = MIN_FOREGROUND):
    """(left, top, right, bottom) of the foreground of a 2-D uint8 mask, widened by `margin` of the
    box side on each side and clipped to the picture; None when the foreground covers less than
    `min_foreground` of the picture (the caller then keeps the original picture)."""
    import numpy as np
    m = np.asarray(mask) >= threshold
    h, w = m.shape
    if m.sum() < min_foreground * h * w:
        return None
    rows, cols = np.where(m.any(axis=1))[0], np.where(m.any(axis=0))[0]
    top, bottom, left, right = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    dx, dy = round((right - left) * margin), round((bottom - top) * margin)
    return max(0, left - dx), max(0, top - dy), min(w, right + dx), min(h, bottom + dy)


def crop_on_white(picture, mask):
    """Picture composited over white with the soft mask, cut to crop_box, padded to a white square.
    Returns (PIL RGB picture, cropped: bool)."""
    from PIL import Image
    rgb = picture.convert("RGB")
    box = crop_box(mask)
    if box is None:
        return rgb, False
    alpha = mask if isinstance(mask, Image.Image) else Image.fromarray(mask)
    white = Image.new("RGB", rgb.size, (255, 255, 255))
    comp = Image.composite(rgb, white, alpha.convert("L").resize(rgb.size)).crop(box)
    side = max(comp.size)
    square = Image.new("RGB", (side, side), (255, 255, 255))
    square.paste(comp, ((side - comp.size[0]) // 2, (side - comp.size[1]) // 2))
    return square, True


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p: b, c = discordant pairs (only A right, only B right)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm step-down adjusted p-values."""
    items = sorted(pvalues.items(), key=lambda kv: kv[1])
    m = len(items)
    adjusted, running = {}, 0.0
    for i, (key, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        adjusted[key] = running
    return adjusted


def paired(rows_a: list[dict], rows_b: list[dict], k: int, n_boot: int = N_BOOT, seed: int = SEED) -> dict:
    """B minus A on the same queries: accuracy difference with a paired percentile bootstrap CI
    (resampling queries, evaluation.metrics.bootstrap_ci) and exact McNemar."""
    a = {r["query_id"]: int(r[f"hit@{k}"]) for r in rows_a}
    b = {r["query_id"]: int(r[f"hit@{k}"]) for r in rows_b}
    if set(a) != set(b):
        raise ValueError("the two runs do not cover the same queries")
    ids = sorted(a)
    diffs = [float(b[q] - a[q]) for q in ids]
    mean, lo, hi = bootstrap_ci(diffs, n_boot=n_boot, seed=seed)
    only_a = sum(1 for q in ids if a[q] and not b[q])
    only_b = sum(1 for q in ids if b[q] and not a[q])
    return {"diff": mean, "ci95": [lo, hi], "only_baseline": only_a, "only_candidate": only_b,
            "mcnemar_p": mcnemar_exact(only_a, only_b)}


def diagnostics(rows: list[dict], queries: dict[str, dict], products: dict[int, dict]) -> dict:
    """Share of queries whose top-1 (after leave-out) is from the query's own shop (MW = DMX + TGDD),
    and whose top-1 has the query product's brand."""
    same_shop = right_brand = n = 0
    for r in rows:
        top = parse_ids(r["top5"])
        if not top:
            continue
        q = products[int(queries[r["query_id"]]["query_product_id"])]
        t = products[top[0]]
        n += 1
        same_shop += shop_group(t["platform"]) == shop_group(q["platform"])
        right_brand += brand_word(t["display_name"]) == brand_word(q["display_name"])
    return {"n": n, "same_shop_top1": same_shop / n if n else None, "same_shop_top1_count": same_shop,
            "right_brand_top1": right_brand / n if n else None, "right_brand_top1_count": right_brand}


# ---- masks ----------------------------------------------------------------------------------------

def _unique_files(manifest, cache_dir: Path) -> dict[str, Path]:
    """sha256 -> cached file (several rows share one picture)."""
    import hashlib
    files = {}
    for r in manifest:
        if r["sha256"] in files:
            continue
        path = _cache_file(cache_dir, r["image_url"])
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != r["sha256"]:
            raise SystemExit(f"{path}: sha256 differs from the manifest (image {r['image_id']})")
        files[r["sha256"]] = path
    return files


# rembg 2.0.67 sessions/birefnet_general.py + sessions/base.py::normalize, re-implemented on onnxruntime
# alone (rembg pulls numba / scikit-image / opencv, not needed here). Same ONNX file as rembg's
# `birefnet-general` (release v0.0.0 BiRefNet-general-epoch_244.onnx, md5 7a35a0141cbbc80de11d9c9a28f52697).
BIREFNET_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-epoch_244.onnx"
BIREFNET_MD5 = "7a35a0141cbbc80de11d9c9a28f52697"


def birefnet_input(picture, size=(1024, 1024), mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225)):
    """rembg BaseSession.normalize: RGB, Lanczos resize, divide by the picture's max, ImageNet mean/std, NCHW."""
    import numpy as np
    from PIL import Image
    im = np.array(picture.convert("RGB").resize(size, Image.Resampling.LANCZOS)).astype("float64")
    im = im / max(np.max(im), 1e-6)
    im = (im - np.array(mean)) / np.array(std)
    return np.expand_dims(im.transpose((2, 0, 1)), 0).astype(np.float32)


def birefnet_mask(output, picture_size):
    """rembg BiRefNetSessionGeneral.predict: sigmoid, min-max to 0..255, Lanczos resize to the picture."""
    import numpy as np
    from PIL import Image
    pred = 1 / (1 + np.exp(-output[:, 0, :, :]))
    pred = (pred - pred.min()) / max(pred.max() - pred.min(), 1e-12)
    mask = Image.fromarray((np.squeeze(pred) * 255).astype("uint8"), mode="L")
    return mask.resize(picture_size, Image.Resampling.LANCZOS)


def cmd_masks(args):
    import hashlib
    import onnxruntime as ort
    from PIL import Image
    manifest = _read_csv(args.manifest)
    files = _unique_files(manifest, args.cache_dir)
    md5 = hashlib.md5(args.model_file.read_bytes()).hexdigest()
    if md5 != BIREFNET_MD5:
        raise SystemExit(f"{args.model_file}: md5 {md5} is not rembg's birefnet-general {BIREFNET_MD5}")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    session = ort.InferenceSession(str(args.model_file), providers=args.providers.split(","))
    name = session.get_inputs()[0].name
    t0 = time.perf_counter()
    done = 0
    for sha, path in sorted(files.items()):
        out = args.out_dir / f"{sha}.png"
        if out.exists():
            continue
        picture = Image.open(path)
        picture.load()
        picture = picture.convert("RGB")
        birefnet_mask(session.run(None, {name: birefnet_input(picture)})[0], picture.size).save(out)
        done += 1
    seconds = time.perf_counter() - t0
    meta = {"model": "birefnet-general (rembg 2.0.67 release file)", "url": BIREFNET_URL, "md5": md5,
            "sha256": _sha256(args.model_file), "onnxruntime": ort.__version__, "providers": session.get_providers(),
            "pictures": len(files), "computed_now": done, "seconds": seconds,
            "ms_per_picture": 1000 * seconds / done if done else None}
    (args.out_dir / "masks.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))


def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- downloads (the GPU host's link is slow: only the picture tower is fetched) ----------------------

def _http_stream(url: str, start: int, end: int, timeout: int = 60):
    """Response of a Range request for bytes start..end (inclusive), redirects followed."""
    import urllib.request
    req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}", "User-Agent": "image-backbone-eval"})
    resp = urllib.request.urlopen(req, timeout=timeout)
    if resp.status != 206:
        resp.close()
        raise IOError(f"{url}: HTTP {resp.status} to a Range request")
    return resp


def _http_range(url: str, start: int, end: int) -> bytes:
    with _http_stream(url, start, end) as resp:
        data = resp.read()
    if len(data) != end - start + 1:
        raise IOError(f"{url}: got {len(data)} bytes for range {start}-{end}")
    return data


class RateLimit:
    """Shared byte budget for all download threads (the GPU host's link also carries the live site)."""

    def __init__(self, bytes_per_second: float | None):
        import threading
        self.rate = bytes_per_second
        self.lock = threading.Lock()
        self.t0 = time.monotonic()
        self.total = 0

    def wait(self, n: int) -> float:
        """Count n bytes; sleep until the average since the start is back under the rate. Returns the sleep."""
        if not self.rate:
            return 0.0
        with self.lock:
            self.total += n
            ahead = self.total / self.rate - (time.monotonic() - self.t0)
        if ahead > 0:
            time.sleep(ahead)
            return ahead
        return 0.0


def download_range(url: str, start: int, end: int, dest: Path, workers: int = 2, chunk: int = 4 << 20,
                   max_kbps: float | None = 400) -> None:
    """Bytes start..end (inclusive) of url into dest, in parallel chunks. Each chunk is streamed to its
    offset; a dropped connection resumes from the last byte written (the link of the GPU host is slow
    and drops). Finished chunks are listed in dest.parts, so a new run skips them."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    size = end - start + 1
    parts_file = dest.with_suffix(dest.suffix + ".parts")
    done = set(json.loads(parts_file.read_text())) if parts_file.exists() and dest.exists() else set()
    if not dest.exists() or dest.stat().st_size != size:
        with open(dest, "wb") as fh:
            fh.truncate(size)
        done = set()
    chunks = [(i, min(i + chunk, size) - 1) for i in range(0, size, chunk) if i not in done]
    fd = os.open(dest, os.O_RDWR)
    limit = RateLimit(max_kbps * 1024 if max_kbps else None)

    def fetch(c):
        pos, failures = c[0], 0
        while pos <= c[1]:
            try:
                with _http_stream(url, start + pos, start + c[1]) as resp:
                    while pos <= c[1]:
                        block = resp.read(min(64 << 10, c[1] - pos + 1))
                        if not block:
                            raise IOError("connection closed early")
                        os.pwrite(fd, block, pos)
                        pos += len(block)
                        limit.wait(len(block))
            except Exception:                                     # resume this chunk where it stopped
                failures += 1
                if failures > 50:
                    raise
                time.sleep(min(30, 2 * failures))
        return c

    try:
        with ThreadPoolExecutor(workers) as pool:
            for future in as_completed([pool.submit(fetch, c) for c in chunks]):
                done.add(future.result()[0])
                parts_file.write_text(json.dumps(sorted(done)))
    finally:
        os.close(fd)
    parts_file.unlink(missing_ok=True)


def visual_subset(header: dict, prefix: str = "visual.") -> tuple[dict, int, int]:
    """From a safetensors header: (new header of the tensors under prefix, with offsets relative to
    the first of them, data start, data end exclusive). The tensors must be one contiguous block."""
    keys = sorted((k for k in header if k.startswith(prefix)), key=lambda k: header[k]["data_offsets"][0])
    if not keys:
        raise ValueError(f"no tensor under {prefix!r}")
    lo, hi = header[keys[0]]["data_offsets"][0], header[keys[-1]]["data_offsets"][1]
    if sum(header[k]["data_offsets"][1] - header[k]["data_offsets"][0] for k in keys) != hi - lo:
        raise ValueError("picture-tower tensors are not contiguous in the file")
    new = {k: {**header[k], "data_offsets": [header[k]["data_offsets"][0] - lo, header[k]["data_offsets"][1] - lo]}
           for k in keys}
    return new, lo, hi


def cmd_fetch_visual(args):
    """open_clip_model.safetensors of an HF repo at a pinned revision -> a safetensors file holding only
    the picture tower (visual.*), fetched with HTTP ranges. The text tower is not needed to embed pictures."""
    import struct
    url = f"https://huggingface.co/{args.repo}/resolve/{args.revision}/{args.file}"
    n = struct.unpack("<Q", _http_range(url, 0, 7))[0]
    header = json.loads(_http_range(url, 8, 8 + n - 1))
    header.pop("__metadata__", None)
    new, lo, hi = visual_subset(header)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    blob = args.out.with_suffix(".part")
    t0 = time.perf_counter()
    download_range(url, 8 + n + lo, 8 + n + hi - 1, blob, workers=args.workers, chunk=args.chunk_mib << 20,
                   max_kbps=args.max_kbps)
    head = json.dumps(new, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 8)
    with open(args.out, "wb") as out, open(blob, "rb") as src:
        out.write(struct.pack("<Q", len(head)) + head)
        while chunk := src.read(1 << 24):
            out.write(chunk)
    blob.unlink()
    meta = {"repo": args.repo, "revision": args.revision, "file": args.file, "url": url, "tensors": len(new),
            "bytes": hi - lo, "seconds": time.perf_counter() - t0, "sha256": _sha256(args.out)}
    args.out.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))


def cmd_fetch(args):
    """A whole file (e.g. the rembg BiRefNet ONNX) with parallel ranges; sha256 printed."""
    import urllib.request
    req = urllib.request.Request(args.url, method="HEAD", headers={"User-Agent": "image-backbone-eval"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        size = int(resp.headers["Content-Length"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    download_range(args.url, 0, size - 1, args.out, workers=args.workers, chunk=args.chunk_mib << 20,
                   max_kbps=args.max_kbps)
    print(json.dumps({"url": args.url, "bytes": size, "sha256": _sha256(args.out)}, indent=2))


# ---- embed ----------------------------------------------------------------------------------------

def load_picture_tower(model: str, pretrained: str, weights: Path, config_json: Path | None = None):
    """(picture tower in eval mode, inference transform, preprocessing cfg). The architecture is built
    without weights; the preprocessing (mean, std, interpolation, resize mode) is the one open_clip
    registers for (model, pretrained tag), or the preprocess_cfg of an HF open_clip_config.json; the
    tower's tensors (`visual.*`) are loaded from a safetensors file with strict=True, so a missing or
    extra tensor stops the run."""
    import open_clip
    from open_clip import factory
    from safetensors.torch import load_file
    if config_json:
        cfg = json.loads(Path(config_json).read_text(encoding="utf-8"))
        factory._MODEL_CONFIGS[model] = cfg["model_cfg"]
        prep = cfg.get("preprocess_cfg", {})
    else:
        prep = open_clip.get_pretrained_cfg(model, pretrained)
        if not prep:
            raise SystemExit(f"open_clip has no pretrained cfg for {model} / {pretrained}")
    net, _, transform = open_clip.create_model_and_transforms(
        model, pretrained=None, load_weights=False, precision="fp32", pretrained_text=False,
        force_quick_gelu=bool(prep.get("quick_gelu", False)),
        image_mean=tuple(prep["mean"]), image_std=tuple(prep["std"]),
        image_interpolation=prep.get("interpolation"), image_resize_mode=prep.get("resize_mode"))
    state = {k[len("visual."):]: v for k, v in load_file(str(weights)).items() if k.startswith("visual.")}
    net.visual.load_state_dict(state, strict=True)
    visual = net.visual.eval()
    used = {k: (list(v) if isinstance(v, tuple) else v) for k, v in net.visual.preprocess_cfg.items()}
    return visual, transform, used


def cmd_embed(args):
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    import faiss
    import numpy as np
    import open_clip
    import torch
    from PIL import Image

    torch.manual_seed(SEED)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.use_deterministic_algorithms(True)
    device = args.device
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()

    visual, preprocess, prep_cfg = load_picture_tower(args.model, args.pretrained, args.weights, args.config_json)
    visual = visual.to(device)

    manifest = _read_csv(args.manifest)
    files = _unique_files(manifest, args.cache_dir)
    cropped = 0

    def load(sha):
        nonlocal cropped
        picture = Image.open(files[sha])
        picture.load()
        if args.preprocess == "birefnet":
            mask = Image.open(args.mask_dir / f"{sha}.png")
            picture, was_cropped = crop_on_white(picture, mask)
            cropped += was_cropped
        return preprocess(picture)

    shas = sorted(files)
    vectors: dict[str, np.ndarray] = {}
    with torch.inference_mode():
        warm = torch.stack([load(shas[0])]).to(device)       # warm-up (kernels, allocator) before timing
        visual(warm)
        if device == "cuda":
            torch.cuda.synchronize()
        cropped = 0
        t0 = time.perf_counter()
        forward = 0.0
        for start in range(0, len(shas), args.batch_size):
            chunk = shas[start:start + args.batch_size]
            batch = torch.stack([load(s) for s in chunk]).to(device)
            if device == "cuda":
                torch.cuda.synchronize()
            f0 = time.perf_counter()
            out = visual(batch)
            if isinstance(out, (tuple, list)):
                out = out[0]
            out = torch.nn.functional.normalize(out.float(), dim=-1).cpu().numpy()
            forward += time.perf_counter() - f0
            for s, v in zip(chunk, out):
                vectors[s] = v
        total = time.perf_counter() - t0

    ids = np.array([int(r["image_id"]) for r in manifest], dtype="int64")
    mat = np.stack([vectors[r["sha256"]] for r in manifest]).astype("float32")
    index = faiss.IndexIDMap2(faiss.IndexFlatIP(mat.shape[1]))
    index.add_with_ids(mat, ids)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    np.save(args.out_dir / "vectors.npy", mat)
    np.save(args.out_dir / "ids.npy", ids)
    faiss.write_index(index, str(args.out_dir / "index.faiss"))
    meta = {
        "model": args.model, "pretrained": args.pretrained, "preprocess": args.preprocess,
        "weights_file": str(args.weights), "weights_sha256": _sha256(args.weights),
        "config_json": str(args.config_json) if args.config_json else None,
        "preprocess_cfg": prep_cfg, "open_clip_transform": str(preprocess), "precision": "fp32", "tf32": False, "seed": SEED,
        "device": torch.cuda.get_device_name(0) if device == "cuda" else "cpu", "batch_size": args.batch_size,
        "rows": len(manifest), "unique_pictures": len(shas), "dim": int(mat.shape[1]),
        "cropped_pictures": cropped if args.preprocess == "birefnet" else None,
        "seconds_total": total, "seconds_forward": forward,
        "ms_per_picture_total": 1000 * total / len(shas), "ms_per_picture_forward": 1000 * forward / len(shas),
        "peak_vram_mib": torch.cuda.max_memory_allocated() / 2 ** 20 if device == "cuda" else None,
        "params_visual_m": sum(p.numel() for p in visual.parameters()) / 1e6,
        "versions": {"torch": torch.__version__, "cuda": torch.version.cuda, "open_clip": open_clip.__version__,
                     "faiss": faiss.__version__, "numpy": np.__version__},
        "weights_meta": (json.loads(args.weights.with_suffix(".json").read_text(encoding="utf-8"))
                         if args.weights.with_suffix(".json").exists() else None),
    }
    (args.out_dir / "embed.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps({k: meta[k] for k in ("model", "preprocess", "dim", "cropped_pictures", "ms_per_picture_total",
                                           "ms_per_picture_forward", "peak_vram_mib")}, indent=2))


# ---- search ---------------------------------------------------------------------------------------

AGGREGATIONS = ("max", "mean")


def search_rows(queries, index, mapping, label: str, aggregation: str) -> list[dict]:
    from image_hits import collapse_to_products
    collapse = collapse_to_products if aggregation == "max" else collapse_mean_to_products
    rows = offline_rows(queries, index, mapping, None, collapse=collapse)
    for r in rows:
        r["mode"] = f"{label}-{aggregation}"
    return rows


class QueryFromOtherSet:
    """Index whose `reconstruct` returns the query picture's vector from another embedding set of the
    same model (e.g. uncropped query vs cropped index); `search` / `ntotal` are the index set's.
    Lets image_search_eval.offline_rows run unchanged."""

    def __init__(self, index, query_vectors, query_ids):
        import numpy as np
        self.index = index
        self.vectors = np.asarray(query_vectors, dtype="float32")
        self.row = {int(i): n for n, i in enumerate(query_ids)}

    @property
    def ntotal(self):
        return self.index.ntotal

    def reconstruct(self, image_id: int):
        return self.vectors[self.row[int(image_id)]].copy()

    def search(self, x, k):
        return self.index.search(x, k)


SAME_MODEL_KEYS = ("model", "pretrained", "weights_sha256")


def check_alignment(query_ids, index_ids, query_dim: int, index_dim: int,
                    query_meta: dict | None = None, index_meta: dict | None = None) -> None:
    """Raise ValueError unless the two embedding sets cover the same picture ids in the same order (no
    duplicate), have the same dimension and (when embed.json is given) come from the same model."""
    q = [int(i) for i in query_ids]
    x = [int(i) for i in index_ids]
    if len(q) != len(x):
        raise ValueError(f"id count differs: query set {len(q)}, index set {len(x)}")
    if len(set(q)) != len(q):
        raise ValueError("duplicate picture id in the query set")
    if q != x:
        first = next(n for n, (a, b) in enumerate(zip(q, x)) if a != b)
        raise ValueError(f"picture ids differ at row {first}: query {q[first]}, index {x[first]}")
    if query_dim != index_dim:
        raise ValueError(f"dimension differs: query {query_dim}, index {index_dim}")
    if query_meta is not None and index_meta is not None:
        for key in SAME_MODEL_KEYS:
            if query_meta.get(key) != index_meta.get(key):
                raise ValueError(f"embed.json {key} differs: query {query_meta.get(key)!r}, "
                                 f"index {index_meta.get(key)!r} (not the same vector space)")


def load_asymmetric(query_dir: Path, index_dir: Path):
    """QueryFromOtherSet over index_dir/index.faiss with query vectors from query_dir, after
    check_alignment (ids.npy, the index's own id map, dimension, embed.json model)."""
    import faiss
    import numpy as np
    query_dir, index_dir = Path(query_dir), Path(index_dir)
    q_ids, x_ids = np.load(query_dir / "ids.npy"), np.load(index_dir / "ids.npy")
    q_vec = np.load(query_dir / "vectors.npy")
    index = faiss.read_index(str(index_dir / "index.faiss"))
    meta = lambda d: json.loads((d / "embed.json").read_text(encoding="utf-8")) if (d / "embed.json").exists() else None
    check_alignment(q_ids, x_ids, q_vec.shape[1], index.d, meta(query_dir), meta(index_dir))
    if len(q_vec) != len(q_ids):
        raise ValueError(f"{query_dir}: {len(q_vec)} vectors for {len(q_ids)} ids")
    stored = faiss.vector_to_array(index.id_map) if hasattr(index, "id_map") else None
    if stored is None or [int(i) for i in stored] != [int(i) for i in x_ids]:
        raise ValueError(f"{index_dir}: index.faiss ids differ from ids.npy")
    return QueryFromOtherSet(index, q_vec, q_ids)


def cmd_search(args):
    import faiss
    mapping = image_to_product(_read_csv(args.manifest))
    queries = _read_csv(args.queries)
    rows = []
    if args.query_emb or args.index_emb:
        index = load_asymmetric(args.query_emb, args.index_emb)
        for aggregation in args.aggregations.split(","):
            rows.extend(search_rows(queries, index, mapping, args.label, aggregation))
    for spec in args.embeddings or []:
        label, _, directory = spec.partition("=")
        index = faiss.read_index(str(Path(directory) / "index.faiss"))
        for aggregation in args.aggregations.split(","):
            rows.extend(search_rows(queries, index, mapping, label, aggregation))
    _write_csv(args.out, rows)
    print(f"{len(rows)} rows -> {args.out}")


# ---- compare --------------------------------------------------------------------------------------

def compare(rows: list[dict], baseline: str, queries: list[dict], products: list[dict],
            embed_meta: dict[str, dict] | None = None) -> dict:
    by_mode: dict[str, list] = defaultdict(list)
    for r in rows:
        by_mode[r["mode"]].append(r)
    if baseline not in by_mode:
        raise ValueError(f"baseline {baseline!r} not among {sorted(by_mode)}")
    qmap = {q["query_id"]: q for q in queries}
    pmap = {int(p["id"]): p for p in products}
    result = {"seed": SEED, "n_boot": N_BOOT, "baseline": baseline, "configs": {}}
    raw_p = {}
    for mode, rs in sorted(by_mode.items()):
        entry = {"summary": summarize(rs), "diagnostics": diagnostics(rs, qmap, pmap)}
        if mode != baseline:
            entry["vs_baseline"] = {f"top{k}": paired(by_mode[baseline], rs, k) for k in KS}
            for k in KS:
                raw_p[f"{mode}|top{k}"] = entry["vs_baseline"][f"top{k}"]["mcnemar_p"]
        label = mode.rsplit("-", 1)[0]
        if embed_meta and label in embed_meta:
            meta = embed_meta[label]
            entry["encode"] = {key: meta.get(key) for key in ("ms_per_picture_total", "ms_per_picture_forward",
                                                              "peak_vram_mib", "dim", "params_visual_m",
                                                              "cropped_pictures")}
        result["configs"][mode] = entry
    for key, p in holm(raw_p).items():
        mode, k = key.split("|")
        result["configs"][mode]["vs_baseline"][k]["mcnemar_p_holm"] = p
    return result


def _pct(x):
    return f"{x * 100:.1f}"


def compare_markdown(result: dict, categories=("laptops", "tablets")) -> str:
    lines = ["| config | top-1 (95 % CI) | top-5 (95 % CI) | Δtop-1 vs baseline (95 % CI), McNemar p / Holm | "
             "Δtop-5 vs baseline (95 % CI), McNemar p / Holm | same-shop top-1 | right-brand top-1 | "
             "ms/picture GPU forward (total) | peak VRAM MiB |", "|---|---|---|---|---|---|---|---|---|"]
    for mode, e in result["configs"].items():
        o = e["summary"]["overall"]
        cell = lambda k: (f"{_pct(o[f'top{k}']['acc'])} % ({_pct(o[f'top{k}']['ci95'][0])}–{_pct(o[f'top{k}']['ci95'][1])})"
                          f" [{o[f'top{k}']['hits']}/{o['n']}]")
        def delta(k):
            if "vs_baseline" not in e:
                return "baseline"
            v = e["vs_baseline"][f"top{k}"]
            return (f"{v['diff'] * 100:+.1f} ({v['ci95'][0] * 100:+.1f}…{v['ci95'][1] * 100:+.1f}), "
                    f"p {v['mcnemar_p']:.3f} / {v['mcnemar_p_holm']:.3f}")
        d = e["diagnostics"]
        enc = e.get("encode") or {}
        ms = (f"{enc['ms_per_picture_forward']:.1f} ({enc['ms_per_picture_total']:.1f})"
              if enc.get("ms_per_picture_forward") is not None else "—")
        vram = f"{enc['peak_vram_mib']:.0f}" if enc.get("peak_vram_mib") is not None else "—"
        lines.append(f"| {mode} | {cell(1)} | {cell(5)} | {delta(1)} | {delta(5)} | "
                     f"{d['same_shop_top1_count']}/{d['n']} | {d['right_brand_top1_count']}/{d['n']} | {ms} | {vram} |")
    lines += ["", "| config | category | n | top-1 (95 % CI) | top-5 (95 % CI) |", "|---|---|---|---|---|"]
    for mode, e in result["configs"].items():
        for cat, blk in e["summary"]["per_category"].items():
            if categories and cat not in categories:
                continue
            c = lambda k: (f"{_pct(blk[f'top{k}']['acc'])} % ({_pct(blk[f'top{k}']['ci95'][0])}–"
                           f"{_pct(blk[f'top{k}']['ci95'][1])}) [{blk[f'top{k}']['hits']}/{blk['n']}]")
            lines.append(f"| {mode} | {cat} | {blk['n']} | {c(1)} | {c(5)} |")
    return "\n".join(lines) + "\n"


def retained_share(asym: float, none: float, crop: float, n: int | None = None, min_gap: int = 5) -> dict:
    """Share of the symmetric-crop gain kept by an asymmetric config: (asym - none) / (crop - none).
    share None when crop <= none; unstable when the gap is below min_gap queries (n given)."""
    gap = crop - none
    if gap <= 0:
        return {"share": None, "gap": gap, "unstable": True}
    return {"share": (asym - none) / gap, "gap": gap,
            "unstable": bool(n is not None and round(gap * n) < min_gap)}


def compare_pairs(rows: list[dict], families: dict[str, list[tuple[str, str]]], queries: list[dict],
                  products: list[dict], retention: list[tuple[str, str, str]] = ()) -> dict:
    """summarize() + diagnostics() of every mode named in a pair; paired() for every (candidate,
    reference) pair; Holm within each family (top-1 and top-5 of every pair of the family);
    retained_share() for each (asymmetric, uncropped symmetric, cropped symmetric) triple."""
    by_mode: dict[str, list] = defaultdict(list)
    for r in rows:
        by_mode[r["mode"]].append(r)
    named = {m for pairs in families.values() for pair in pairs for m in pair} | {m for t in retention for m in t}
    missing = sorted(named - set(by_mode))
    if missing:
        raise ValueError(f"modes not in the hits files: {missing}")
    qmap = {q["query_id"]: q for q in queries}
    pmap = {int(p["id"]): p for p in products}
    result = {"seed": SEED, "n_boot": N_BOOT, "configs": {}, "families": {}, "retention": []}
    for mode in sorted(named):
        result["configs"][mode] = {"summary": summarize(by_mode[mode]),
                                   "diagnostics": diagnostics(by_mode[mode], qmap, pmap)}
    for family, pairs in families.items():
        entries, raw = [], {}
        for cand, ref in pairs:
            e = {"candidate": cand, "reference": ref}
            for k in KS:
                e[f"top{k}"] = paired(by_mode[ref], by_mode[cand], k)
                raw[f"{len(entries)}|top{k}"] = e[f"top{k}"]["mcnemar_p"]
            entries.append(e)
        for key, p in holm(raw).items():
            i, k = key.split("|")
            entries[int(i)][k]["mcnemar_p_holm"] = p
        result["families"][family] = {"holm_over": len(raw), "pairs": entries}
    for asym, none, crop in retention:
        o = {m: result["configs"][m]["summary"]["overall"] for m in (asym, none, crop)}
        result["retention"].append({"asymmetric": asym, "none": none, "crop": crop, **{
            f"top{k}": retained_share(o[asym][f"top{k}"]["acc"], o[none][f"top{k}"]["acc"],
                                      o[crop][f"top{k}"]["acc"], o[asym]["n"]) for k in KS}})
    return result


def compare_pairs_markdown(result: dict, categories=("laptops", "tablets")) -> str:
    def cell(blk, k):
        t = blk[f"top{k}"]
        return f"{_pct(t['acc'])} % ({_pct(t['ci95'][0])}–{_pct(t['ci95'][1])}) [{t['hits']}/{blk['n']}]"
    lines = ["| config | top-1 (95 % CI) | top-5 (95 % CI) | same-shop top-1 | right-brand top-1 |",
             "|---|---|---|---|---|"]
    for mode, e in result["configs"].items():
        o, d = e["summary"]["overall"], e["diagnostics"]
        lines.append(f"| {mode} | {cell(o, 1)} | {cell(o, 5)} | {d['same_shop_top1_count']}/{d['n']} | "
                     f"{d['right_brand_top1_count']}/{d['n']} |")
    for family, f in result["families"].items():
        lines += ["", f"Family `{family}` (Holm over {f['holm_over']}):", "",
                  "| candidate | reference | Δtop-1 (95 % CI), McNemar p / Holm | Δtop-5 (95 % CI), McNemar p / Holm |",
                  "|---|---|---|---|"]
        for e in f["pairs"]:
            d = lambda k: (f"{e[f'top{k}']['diff'] * 100:+.1f} ({e[f'top{k}']['ci95'][0] * 100:+.1f}…"
                           f"{e[f'top{k}']['ci95'][1] * 100:+.1f}), p {e[f'top{k}']['mcnemar_p']:.3f} / "
                           f"{e[f'top{k}']['mcnemar_p_holm']:.3f}")
            lines.append(f"| {e['candidate']} | {e['reference']} | {d(1)} | {d(5)} |")
    if result["retention"]:
        lines += ["", "| asymmetric | none | crop | top-1 share kept | top-5 share kept |", "|---|---|---|---|---|"]
        for r in result["retention"]:
            s = lambda k: ("—" if r[f"top{k}"]["share"] is None else
                           f"{r[f'top{k}']['share'] * 100:.0f} %" + (" (gap < 5 queries)" if r[f"top{k}"]["unstable"] else ""))
            lines.append(f"| {r['asymmetric']} | {r['none']} | {r['crop']} | {s(1)} | {s(5)} |")
    lines += ["", "| config | category | n | top-1 (95 % CI) | top-5 (95 % CI) |", "|---|---|---|---|---|"]
    for mode, e in result["configs"].items():
        for cat, blk in e["summary"]["per_category"].items():
            if categories and cat not in categories:
                continue
            lines.append(f"| {mode} | {cat} | {blk['n']} | {cell(blk, 1)} | {cell(blk, 5)} |")
    return "\n".join(lines) + "\n"


def _parse_pair(spec: str) -> tuple[str, str]:
    cand, sep, ref = spec.partition(":")
    if not sep or not cand or not ref:
        raise argparse.ArgumentTypeError(f"{spec!r}: expected CANDIDATE:REFERENCE")
    return cand, ref


def _parse_triple(spec: str) -> tuple[str, str, str]:
    parts = spec.split(":")
    if len(parts) != 3 or not all(parts):
        raise argparse.ArgumentTypeError(f"{spec!r}: expected ASYMMETRIC:NONE:CROP")
    return tuple(parts)


def cmd_compare_pairs(args):
    rows = []
    for path in args.hits:
        rows.extend(_read_csv(path))
    families = {}
    for spec in args.family:
        name, _, pairs = spec.partition("=")
        families[name] = [_parse_pair(p) for p in pairs.split(",") if p]
    result = compare_pairs(rows, families, _read_csv(args.queries), _read_csv(args.products),
                           [_parse_triple(t) for t in args.retention or []])
    result["run_date"] = args.run_date
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    md = compare_pairs_markdown(result, categories=None if args.all_categories else ("laptops", "tablets"))
    args.out.with_suffix(".md").write_text(md, encoding="utf-8")
    print(md)


def cmd_compare(args):
    rows = []
    for path in args.hits:
        rows.extend(_read_csv(path))
    embed_meta = {}
    for spec in args.embeddings or []:
        label, _, directory = spec.partition("=")
        embed_meta[label] = json.loads((Path(directory) / "embed.json").read_text(encoding="utf-8"))
    result = compare(rows, args.baseline, _read_csv(args.queries), _read_csv(args.products), embed_meta)
    result["run_date"] = args.run_date
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    md = compare_markdown(result, categories=None if args.all_categories else ("laptops", "tablets"))
    args.out.with_suffix(".md").write_text(md, encoding="utf-8")
    print(md)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Offline image-backbone comparison on the T17 query set")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("masks")
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--cache-dir", required=True, type=Path)
    p.add_argument("--out-dir", required=True, type=Path)
    p.add_argument("--model-file", required=True, type=Path, help="BiRefNet-general ONNX (`fetch --url` BIREFNET_URL)")
    p.add_argument("--providers", default="CUDAExecutionProvider,CPUExecutionProvider")
    p.set_defaults(func=cmd_masks)
    p = sub.add_parser("fetch-visual")
    p.add_argument("--repo", required=True)
    p.add_argument("--revision", required=True, help="commit sha (pinned)")
    p.add_argument("--file", default="open_clip_model.safetensors")
    p.add_argument("--workers", type=int, default=2, help="connections (keep 1-2: the link carries the live site)")
    p.add_argument("--max-kbps", type=float, default=400, help="total rate cap in KiB/s (0 = none)")
    p.add_argument("--chunk-mib", type=int, default=4, help="resume unit; keep it when resuming a download")
    p.add_argument("--out", required=True, type=Path)
    p.set_defaults(func=cmd_fetch_visual)
    p = sub.add_parser("fetch")
    p.add_argument("--url", required=True)
    p.add_argument("--workers", type=int, default=2, help="connections (keep 1-2: the link carries the live site)")
    p.add_argument("--max-kbps", type=float, default=400, help="total rate cap in KiB/s (0 = none)")
    p.add_argument("--chunk-mib", type=int, default=4, help="resume unit; keep it when resuming a download")
    p.add_argument("--out", required=True, type=Path)
    p.set_defaults(func=cmd_fetch)
    p = sub.add_parser("embed")
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--cache-dir", required=True, type=Path)
    p.add_argument("--model", required=True, help="open_clip model name (or a new name with --config-json)")
    p.add_argument("--pretrained", default="", help="open_clip pretrained tag: gives the preprocessing")
    p.add_argument("--weights", required=True, type=Path,
                   help="safetensors with the visual.* tensors (full open_clip file or `fetch-visual` output)")
    p.add_argument("--config-json", type=Path, help="HF open_clip_config.json for a model open_clip does not list")
    p.add_argument("--preprocess", choices=("none", "birefnet"), default="none")
    p.add_argument("--mask-dir", type=Path, help="output of `masks` (needed for --preprocess birefnet)")
    p.add_argument("--batch-size", type=int, default=16)
    p.add_argument("--device", default="cuda")
    p.add_argument("--out-dir", required=True, type=Path)
    p.set_defaults(func=cmd_embed)
    p = sub.add_parser("search")
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--queries", type=Path, default=DEFAULT_QUERIES, required=DEFAULT_QUERIES is None)
    p.add_argument("--embeddings", nargs="+", help="LABEL=embedding dir")
    p.add_argument("--query-emb", type=Path, help="asymmetric: embedding dir giving the query vectors")
    p.add_argument("--index-emb", type=Path, help="asymmetric: embedding dir giving the index (same model, same ids)")
    p.add_argument("--label", help="asymmetric: config label, e.g. C0-qnone-ibiref")
    p.add_argument("--aggregations", default="max,mean")
    p.add_argument("--out", required=True, type=Path)
    p.set_defaults(func=cmd_search)
    p = sub.add_parser("compare-pairs")
    p.add_argument("hits", nargs="+", type=Path)
    p.add_argument("--family", action="append", required=True,
                   help="NAME=CAND:REF,CAND:REF,... (Holm within the family); repeat for more families")
    p.add_argument("--retention", nargs="*", help="ASYMMETRIC:NONE:CROP modes -> share of the crop gain kept")
    p.add_argument("--queries", type=Path, default=DEFAULT_QUERIES, required=DEFAULT_QUERIES is None)
    p.add_argument("--products", required=True, type=Path, help="CSV id, platform, category, name, display_name")
    p.add_argument("--all-categories", action="store_true")
    p.add_argument("--run-date", default=None)
    p.add_argument("--out", required=True, type=Path)
    p.set_defaults(func=cmd_compare_pairs)
    p = sub.add_parser("compare")
    p.add_argument("hits", nargs="+", type=Path)
    p.add_argument("--baseline", required=True, help="mode of the baseline rows, e.g. A0-none-max")
    p.add_argument("--queries", type=Path, default=DEFAULT_QUERIES, required=DEFAULT_QUERIES is None)
    p.add_argument("--products", required=True, type=Path, help="CSV id, platform, category, name, display_name")
    p.add_argument("--embeddings", nargs="*", help="LABEL=embedding dir (encode time / VRAM)")
    p.add_argument("--all-categories", action="store_true")
    p.add_argument("--run-date", default=None)
    p.add_argument("--out", required=True, type=Path)
    p.set_defaults(func=cmd_compare)
    args = ap.parse_args(argv)
    if getattr(args, "preprocess", None) == "birefnet" and not args.mask_dir:
        ap.error("--preprocess birefnet needs --mask-dir")
    if args.cmd == "search":
        asym = (args.query_emb, args.index_emb, args.label)
        if any(asym) and not all(asym):
            ap.error("--query-emb, --index-emb and --label go together")
        if not any(asym) and not args.embeddings:
            ap.error("search needs --embeddings or --query-emb/--index-emb/--label")
    args.func(args)


if __name__ == "__main__":
    main()
