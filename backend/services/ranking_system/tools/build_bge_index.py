"""Build the bge-m3 product index used by RANKER_MODE=bge (bge_retrieval.py).

One normalised BAAI/bge-m3 dense vector per product of the database (all products, as products.faiss;
products without a price are dropped at query time), under its product id, in an exact inner-product
index (faiss IndexIDMap2 over IndexFlatIP). The document of a product is the `full` template of the
offline evaluation (evaluation/text_embedding_eval.build_document).

Next to the index, <index>.meta.json records the model, the Hugging Face revision, dtype, device,
template, max_length, the number of products, the sha256 of the documents and the run time. The ranker
refuses an index whose model / revision / template differ from its own configuration.

The file is written next to the target and renamed over it at the end, so a running ranker never reads
a half-written file (it reloads the index when the file changes).

Run in a container that has the ranking code, torch and sentence-transformers, the Hugging Face cache
with the two models, POSTGRES_URL of the stack, and the stack's faiss volume:
    python -m tools.build_bge_index --out /opt/faiss_index/products_bge_m3.faiss
Options: --products <jsonl> (an export of evaluation/text_embedding_products.sql instead of the
database), --device auto|cuda|cpu, --dtype auto|float16|float32, --batch 16, --dry-run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

import bge_retrieval as br

EMBED_DIM = 1024


def documents_sha256(ids: list[int], docs: list[str]) -> str:
    h = hashlib.sha256()
    for pid, doc in zip(ids, docs):
        h.update(f"{pid}\t{doc}\n".encode("utf-8"))
    return h.hexdigest()


def write_index(ids: list[int], vectors: np.ndarray, out: Path, meta: dict) -> int:
    """Exact IP index of the (already normalised) vectors under the product ids, then its meta; both
    written to temporary files and renamed (meta first, so the index never exists without it)."""
    import faiss

    vectors = np.ascontiguousarray(vectors, dtype=np.float32)
    if vectors.shape[0] != len(ids):
        raise ValueError(f"{vectors.shape[0]} vectors for {len(ids)} ids")
    index = faiss.IndexIDMap2(faiss.IndexFlatIP(vectors.shape[1]))
    if len(ids):
        index.add_with_ids(vectors, np.asarray(ids, dtype=np.int64))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_meta = Path(f"{br.meta_path(out)}.tmp")
    tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp_meta, br.meta_path(out))
    tmp = f"{out}.build.tmp"
    faiss.write_index(index, tmp)
    os.replace(tmp, out)
    return index.ntotal


def build_meta(cfg: br.BgeConfig, device: str, dtype: str, ids: list[int], docs: list[str], seconds: float,
               source: str, versions: dict) -> dict:
    return {"model": cfg.embed_model, "revision": cfg.embed_revision, "template": br.TEMPLATE,
            "max_length": cfg.max_length, "dtype": dtype, "device": device, "normalized": True,
            "metric": "inner_product", "dim": EMBED_DIM, "n_products": len(ids),
            "documents_sha256": documents_sha256(ids, docs), "source": source,
            "encode_seconds": round(seconds, 2), "built_utc": datetime.now(timezone.utc).isoformat(),
            "python": platform.python_version(), **versions}


def load_rows(products: Path | None) -> tuple[list[dict], str]:
    if products is not None:
        rows = [json.loads(line) for line in products.read_text(encoding="utf-8").splitlines() if line.strip()]
        return sorted(rows, key=lambda r: int(r["product_id"])), f"file:{products}"
    from product_searcher import engine   # needs POSTGRES_URL (and FAISS_INDEX_PATH, as the service)
    return br.catalogue_rows(engine), "database"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=None, help="index path (default: BGE_INDEX_PATH or "
                                                           f"{br.DEFAULT_INDEX_PATH})")
    ap.add_argument("--products", type=Path, default=None, help="JSONL export instead of the database")
    ap.add_argument("--device", default=None, help="auto | cuda | cpu (default: BGE_DEVICE or auto)")
    ap.add_argument("--dtype", default=None, help="auto | float16 | float32 (default: BGE_DTYPE or auto)")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--dry-run", action="store_true", help="encode, print the meta, write nothing")
    args = ap.parse_args()

    env = dict(os.environ)
    if args.device:
        env["BGE_DEVICE"] = args.device
    if args.dtype:
        env["BGE_DTYPE"] = args.dtype
    cfg = br.BgeConfig.from_env(env)
    out = args.out or Path(cfg.index_path)

    import sentence_transformers
    import torch
    import transformers
    from sentence_transformers import SentenceTransformer

    torch.manual_seed(42)
    device = br.resolve_device(cfg.device, torch.cuda.is_available())
    dtype = br.resolve_dtype(cfg.dtype, device)
    rows, source = load_rows(args.products)
    ids = [int(r["product_id"]) for r in rows]
    docs = [br.build_document(r, br.TEMPLATE) for r in rows]
    model = SentenceTransformer(cfg.embed_model, revision=cfg.embed_revision, device=device,
                                local_files_only=cfg.local_files_only,
                                model_kwargs={"dtype": getattr(torch, dtype)})
    model.max_seq_length = cfg.max_length
    t0 = time.monotonic()
    vectors = model.encode(docs, batch_size=args.batch, normalize_embeddings=True, convert_to_numpy=True)
    seconds = time.monotonic() - t0
    versions = {"torch": torch.__version__, "transformers": transformers.__version__,
                "sentence_transformers": sentence_transformers.__version__}
    meta = build_meta(cfg, device, dtype, ids, docs, seconds, source, versions)
    print(json.dumps({k: v for k, v in meta.items() if k != "documents_sha256"}, ensure_ascii=False), flush=True)
    if args.dry_run:
        print("dry run: nothing written", flush=True)
        return
    total = write_index(ids, np.asarray(vectors, dtype=np.float32), out, meta)
    print(f"wrote {out} ({total} products) and {br.meta_path(out)}", flush=True)


if __name__ == "__main__":
    main()
