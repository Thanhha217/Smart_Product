"""Rebuild images.faiss so it holds exactly one vector per row of the `image` table.

Why: the image index is append-only while the crawler runs. Products deleted later (tools.drop_products,
tools.clean_db) keep their vectors, and a picture whose download failed during the crawl never gets one.
On the staging stack (08/12/2026) the file held 986 vectors: 745 of the 1,111 current pictures, 241 of
pictures that no longer exist, and 366 current pictures had none (docs/research/t17-image-search.md).

Index ids are `image.id` (as etl-worker writes them, data_loader.load_image_embeddings); the ranking
service maps them to `image.product_id` when it searches (ranking_system/product_searcher.py).

For every image row, in id order:
  1. the picture's bytes: from --cache-dir if a previous run saved them, otherwise downloaded once
     (robots.txt honoured, at least --delay seconds between two requests to the same shop's hosts)
     and saved to --cache-dir;
  2. its CLIP vector from clip-provider /encode-image-from-base64 (the endpoint a photo search uses,
     so an uploaded copy of the same file gets the same vector);
  3. added under its image id. A picture that cannot be downloaded or decoded is left out and listed.
The new index replaces FAISS_IMAGE_INDEX_PATH in one rename at the end; a manifest CSV records per image
id: product id, URL, sha256 of the bytes, status.

Run inside an etl-worker container on the stack's network, with the faiss volume mounted:
    python -m tools.rebuild_image_index --cache-dir /cache --manifest /cache/manifest.csv
Options: --dry-run (download + encode, do not write the index), --limit N, --delay S (default 5).
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import os
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

USER_AGENT = "CarbonSenseImageIndex/1.0 (research prototype; one request per picture)"
DEFAULT_DELAY_S = 5.0
EMBED_DIM = 512


def shop_key(url: str) -> str:
    """Hosts of one shop share one rate limit: cdn.tgdd.vn and cdnv2.tgdd.vn are the same shop."""
    host = (urlparse(url).hostname or "").lower()
    parts = host.split(".")
    if len(parts) >= 3 and parts[-1] == "vn" and parts[-2] in {"com", "net", "org", "edu"}:
        return ".".join(parts[-3:])          # cdn2.fptshop.com.vn -> fptshop.com.vn
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def cache_name(url: str) -> str:
    """File name of a picture in the cache: stable across runs, independent of the image id."""
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp"}:
        suffix = ".img"
    return hashlib.sha1(url.encode("utf-8")).hexdigest() + suffix


class HostThrottle:
    """At least `delay` seconds between the starts of two requests to the same shop."""

    def __init__(self, delay: float, clock=time.monotonic, sleep=time.sleep):
        self.delay, self.clock, self.sleep = delay, clock, sleep
        self._last: dict[str, float] = {}
        self._locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    def wait(self, key: str) -> None:
        with self._locks[key]:
            last = self._last.get(key)
            if last is not None:
                remaining = self.delay - (self.clock() - last)
                if remaining > 0:
                    self.sleep(remaining)
            self._last[key] = self.clock()


class Robots:
    """robots.txt per host, read once. An unreachable or missing file allows the fetch (RFC 9309 §2.3.1.3)."""

    def __init__(self, get, user_agent: str = USER_AGENT):
        self.get, self.user_agent = get, user_agent
        self._parsers: dict[str, RobotFileParser | None] = {}

    def allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base not in self._parsers:
            parser = None
            try:
                resp = self.get(f"{base}/robots.txt")
                if getattr(resp, "status_code", 404) == 200:
                    parser = RobotFileParser()
                    parser.parse(resp.text.splitlines())
            except Exception:
                parser = None
            self._parsers[base] = parser
        parser = self._parsers[base]
        return True if parser is None else parser.can_fetch(self.user_agent, url)


def fetch_bytes(url: str, cache_dir: Path | None, get, throttle: HostThrottle, robots: Robots) -> tuple[bytes | None, str]:
    """(bytes, status). status: cached | downloaded | robots_disallowed | http_<code> | error_<type>."""
    path = cache_dir / cache_name(url) if cache_dir else None
    if path is not None and path.exists() and path.stat().st_size > 0:
        return path.read_bytes(), "cached"
    if not robots.allowed(url):
        return None, "robots_disallowed"
    throttle.wait(shop_key(url))
    try:
        resp = get(url)
    except Exception as error:   # network error: the picture is listed as missing, the run goes on
        return None, f"error_{type(error).__name__}"
    if resp.status_code != 200 or not resp.content:
        return None, f"http_{resp.status_code}"
    if path is not None:
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(resp.content)
        os.replace(tmp, path)
    return resp.content, "downloaded"


def build_rows(rows, cache_dir, get, encode, throttle, robots, workers: int = 6):
    """rows: (image_id, product_id, url). Returns (results in id order, vectors by image id).

    One worker per shop at a time keeps the per-shop delay meaningful; shops run in parallel."""
    by_shop: dict[str, list] = defaultdict(list)
    for row in rows:
        by_shop[shop_key(row[2])].append(row)

    results: dict[int, dict] = {}
    vectors: dict[int, list[float]] = {}
    lock = threading.Lock()

    def run_shop(shop_rows):
        for image_id, product_id, url in shop_rows:
            data, status = fetch_bytes(url, cache_dir, get, throttle, robots)
            sha = hashlib.sha256(data).hexdigest() if data else ""
            vector = None
            if data:
                try:
                    vector = encode(base64.b64encode(data).decode("ascii"))
                except Exception as error:
                    status = f"encode_failed_{type(error).__name__}"
                if vector is not None and len(vector) != EMBED_DIM:
                    status, vector = "encode_failed_dim", None
            with lock:
                results[image_id] = {"image_id": image_id, "product_id": product_id, "image_url": url,
                                     "sha256": sha, "bytes": len(data) if data else 0,
                                     "status": status,
                                     "indexed": vector is not None}
                if vector is not None:
                    vectors[image_id] = vector

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(by_shop) or 1))) as pool:
        list(pool.map(run_shop, by_shop.values()))
    ordered = [results[r[0]] for r in sorted(rows, key=lambda r: r[0])]
    return ordered, vectors


def write_index(vectors: dict[int, list[float]], path: str, new_index) -> int:
    """Normalised vectors under their image ids, written next to `path` then renamed over it."""
    import faiss
    import numpy as np

    index = new_index()
    if vectors:
        ids = sorted(vectors)
        arr = np.asarray([vectors[i] for i in ids], dtype="float32")
        faiss.normalize_L2(arr)
        index.add_with_ids(arr, np.asarray(ids, dtype=np.int64))
    tmp = f"{path}.rebuild.tmp"
    faiss.write_index(index, tmp)
    os.replace(tmp, path)
    return index.ntotal


def write_manifest(results, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["image_id", "product_id", "image_url", "sha256", "bytes", "status", "indexed"])
        writer.writeheader()
        writer.writerows(results)


def index_ids(path: str) -> set[int]:
    """Ids held by an index file (empty set when the file is missing or unreadable)."""
    try:
        import faiss
        index = faiss.read_index(path)
        return {int(i) for i in faiss.vector_to_array(index.id_map)}
    except Exception:
        return set()


def main() -> None:
    import requests
    from sqlalchemy import text
    from sqlmodel import Session

    from data import engine
    from data.process.data_loader import FAISS_IMAGE_INDEX_PATH, new_index

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache-dir", type=Path, default=None, help="keep downloaded pictures here (reused by the next run)")
    ap.add_argument("--manifest", type=Path, default=None, help="CSV: one line per image row")
    ap.add_argument("--delay", type=float, default=DEFAULT_DELAY_S, help="seconds between two requests to one shop")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true", help="download and encode, keep the current index file")
    args = ap.parse_args()

    clip_url = os.environ.get("OPEN_CLIP_PROVIDER_URL", "http://smartproductfinder-backend-clip-provider:8067")
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    def get(url):
        return session.get(url, timeout=30)

    def encode(image_base64):
        resp = session.post(f"{clip_url}/encode-image-from-base64", json={"image_base64": image_base64}, timeout=120)
        resp.raise_for_status()
        return resp.json()

    with Session(engine) as db:
        rows = [tuple(r) for r in db.exec(text("SELECT id, product_id, image_url FROM image ORDER BY id")).all()]
    before = index_ids(FAISS_IMAGE_INDEX_PATH)
    current = {r[0] for r in rows}
    if args.limit:
        rows = rows[: args.limit]
    if args.cache_dir:
        args.cache_dir.mkdir(parents=True, exist_ok=True)

    print(f"BEFORE {FAISS_IMAGE_INDEX_PATH}: {len(before)} vectors; image rows: {len(current)}; "
          f"rows with a vector: {len(before & current)}; vectors of deleted rows: {len(before - current)}; "
          f"rows without a vector: {len(current - before)}", flush=True)

    started = time.monotonic()
    results, vectors = build_rows(rows, args.cache_dir, get, encode, HostThrottle(args.delay), Robots(get))
    statuses: dict[str, int] = defaultdict(int)
    for r in results:
        statuses[r["status"]] += 1
    print(f"{len(vectors)}/{len(rows)} pictures encoded in {time.monotonic() - started:.0f} s; statuses {dict(statuses)}", flush=True)
    if args.manifest:
        write_manifest(results, args.manifest)
        print(f"manifest: {args.manifest}", flush=True)
    if args.dry_run:
        print("dry run: index file not changed", flush=True)
        return
    total = write_index(vectors, FAISS_IMAGE_INDEX_PATH, new_index)
    print(f"AFTER {FAISS_IMAGE_INDEX_PATH}: {total} vectors (one per encoded image row)", flush=True)


if __name__ == "__main__":
    main()
