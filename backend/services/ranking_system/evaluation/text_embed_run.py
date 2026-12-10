"""Offline first-stage retrieval with pretrained text models (no API call, no service touched).

Embeds every product of a read-only catalogue export (text_embedding_products.sql) and every query,
then writes the top-N products per query (exact cosine, ties broken by product id) as JSONL plus a
.meta.json with the model repo, resolved HF commit sha, dtype, max_length, template, seed and timing.

    # dense embedding (sentence-transformers): BAAI/bge-m3, AITeamVN/Vietnamese_Embedding, Qwen/Qwen3-Embedding-0.6B
    python -m evaluation.text_embed_run embed --model BAAI/bge-m3 --products products.jsonl --out run_S2.jsonl
    # current first stage: OpenCLIP ViT-B-32 text tower against an existing products.faiss (read-only copy)
    python -m evaluation.text_embed_run clip --faiss products.faiss --products products.jsonl --out run_S0.jsonl
    # cross-encoder over the top-N of another run
    python -m evaluation.text_embed_run rerank --model BAAI/bge-reranker-v2-m3 --base run_S2.jsonl ...

CPU, float32 and fixed thread count by default so two runs give the same bytes (cmp).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import time
from pathlib import Path

import numpy as np

from evaluation.text_embedding_eval import build_document, load_queries, read_jsonl

SEED = 42


def _setup(threads: int) -> None:
    import torch
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    torch.set_num_threads(threads)
    torch.use_deterministic_algorithms(True)


def resolve_revision(repo: str, revision: str | None) -> str:
    """Commit sha of the HF repo (the given one, or main resolved now)."""
    if revision and len(revision) == 40:
        return revision
    from huggingface_hub import HfApi
    return HfApi().model_info(repo, revision=revision or "main").sha


def top_n(query_vecs: np.ndarray, doc_vecs: np.ndarray, doc_ids: list[int], n: int) -> list[list[tuple[int, float]]]:
    """Exact inner-product top-n per query; ties broken by smaller product id."""
    sims = query_vecs.astype(np.float32) @ doc_vecs.astype(np.float32).T
    ids = np.asarray(doc_ids)
    out = []
    for row in sims:
        order = np.lexsort((ids, -row))[:n]
        out.append([(int(ids[i]), float(row[i])) for i in order])
    return out


def write_run(path: Path, system: str, queries: list[str], hits: list[list[tuple[int, float]]], meta: dict) -> None:
    with path.open("w", encoding="utf-8") as f:
        for q, rows in zip(queries, hits):
            for rank, (pid, score) in enumerate(rows, 1):
                f.write(json.dumps({"system": system, "query": q, "rank": rank, "product_id": pid,
                                    "score": round(score, 6)}, ensure_ascii=False) + "\n")
    path.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def _common_meta(args, products_path: Path) -> dict:
    import torch
    return {"products": str(products_path), "products_sha256": _sha256(products_path),
            "queries_file": "evaluation/queries_6cat.txt", "top_n": args.top, "seed": SEED,
            "device": "cpu", "torch": torch.__version__, "threads": args.threads, "python": platform.python_version()}


def _sha256(path: Path) -> str:
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cmd_embed(args) -> None:
    import sentence_transformers
    import torch
    from sentence_transformers import SentenceTransformer
    _setup(args.threads)
    products = read_jsonl(args.products)
    queries = load_queries()
    docs = [build_document(p, args.template) for p in products]
    revision = resolve_revision(args.model, args.revision)
    model = SentenceTransformer(args.model, revision=revision, device="cpu", cache_folder=args.cache,
                                model_kwargs={"dtype": torch.float32})
    model.max_seq_length = args.max_length
    t0 = time.monotonic()
    doc_vecs = model.encode(docs, batch_size=args.batch, normalize_embeddings=True, convert_to_numpy=True)
    t_docs = time.monotonic() - t0
    q_kwargs = {"prompt_name": args.query_prompt_name} if args.query_prompt_name else {}
    t0 = time.monotonic()
    q_vecs = model.encode(queries, batch_size=args.batch, normalize_embeddings=True, convert_to_numpy=True, **q_kwargs)
    t_q = time.monotonic() - t0
    hits = top_n(q_vecs, doc_vecs, [int(p["product_id"]) for p in products], args.top)
    meta = {**_common_meta(args, args.products), "kind": "dense", "model": args.model, "revision": revision,
            "dtype": "float32", "max_length": args.max_length, "template": args.template,
            "query_prompt_name": args.query_prompt_name,
            "query_prompt": model.prompts.get(args.query_prompt_name) if args.query_prompt_name else None,
            "pooling_normalize": True, "batch_size": args.batch, "dim": int(doc_vecs.shape[1]),
            "sentence_transformers": sentence_transformers.__version__,
            "encode_seconds_docs": round(t_docs, 2), "encode_seconds_queries": round(t_q, 2),
            "n_docs": len(docs), "n_queries": len(queries)}
    write_run(args.out, args.system, queries, hits, meta)
    print(json.dumps({k: v for k, v in meta.items() if "seconds" in k or k in ("model", "revision")}))


def cmd_clip(args) -> None:
    """OpenCLIP ViT-B-32 (laion2b_s34b_b79k) text tower, as clip-provider encodes a query, searched in a
    read-only copy of the stack's products.faiss (same index type and search call as product_searcher.py)."""
    import faiss
    import open_clip
    import torch
    _setup(args.threads)
    queries = load_queries()
    model, _, _ = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
    model.eval()
    tok = open_clip.get_tokenizer("ViT-B-32")
    with torch.inference_mode():
        vecs = model.encode_text(tok(queries)).numpy().astype("float32")
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    index = faiss.read_index(str(args.faiss))
    dist, idx = index.search(vecs, args.top)
    hits = [[(int(i), float(d)) for i, d in zip(ir, dr) if int(i) >= 0] for ir, dr in zip(idx, dist)]
    meta = {**_common_meta(args, args.products), "kind": "clip_faiss", "model": "open_clip ViT-B-32",
            "pretrained": "laion2b_s34b_b79k", "open_clip": open_clip.__version__, "dtype": "float32",
            "max_length": 77, "faiss_index": str(args.faiss), "faiss_sha256": _sha256(args.faiss),
            "faiss_ntotal": int(index.ntotal), "n_queries": len(queries)}
    write_run(args.out, args.system, queries, hits, meta)


def cmd_rerank(args) -> None:
    import sentence_transformers
    import torch
    from sentence_transformers import CrossEncoder
    _setup(args.threads)
    products = {int(p["product_id"]): p for p in read_jsonl(args.products)}
    queries = load_queries()
    base: dict[str, list[int]] = {}
    for row in sorted(read_jsonl(args.base), key=lambda r: (r["query"], r["rank"])):
        base.setdefault(row["query"], []).append(int(row["product_id"]))
    revision = resolve_revision(args.model, args.revision)
    model = CrossEncoder(args.model, revision=revision, device="cpu", max_length=args.max_length,
                         cache_folder=args.cache, model_kwargs={"dtype": torch.float32})
    hits, t0 = [], time.monotonic()
    for q in queries:
        cands = base.get(q, [])[: args.top]
        scores = model.predict([(q, build_document(products[pid], args.template)) for pid in cands],
                               batch_size=args.batch, convert_to_numpy=True)
        order = sorted(range(len(cands)), key=lambda i: (-float(scores[i]), cands[i]))
        hits.append([(cands[i], float(scores[i])) for i in order])
    meta = {**_common_meta(args, args.products), "kind": "cross_encoder", "model": args.model, "revision": revision,
            "dtype": "float32", "max_length": args.max_length, "template": args.template,
            "base_run": str(args.base), "base_run_sha256": _sha256(args.base), "batch_size": args.batch,
            "sentence_transformers": sentence_transformers.__version__,
            "rerank_seconds_total": round(time.monotonic() - t0, 2), "n_queries": len(queries)}
    write_run(args.out, args.system, queries, hits, meta)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("embed", "clip", "rerank"))
    ap.add_argument("--model")
    ap.add_argument("--revision", help="HF commit sha (default: resolve main now and record it)")
    ap.add_argument("--products", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--system", required=True, help="system name written in the run file")
    ap.add_argument("--template", default="full")
    ap.add_argument("--max-length", type=int, default=512)
    ap.add_argument("--query-prompt-name", help="sentence-transformers prompt for queries (Qwen3: query)")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--faiss", type=Path)
    ap.add_argument("--base", type=Path, help="run file to rerank")
    ap.add_argument("--cache", default=None, help="HF hub cache dir (default: HF_HOME/hub)")
    args = ap.parse_args()
    {"embed": cmd_embed, "clip": cmd_clip, "rerank": cmd_rerank}[args.cmd](args)


if __name__ == "__main__":
    main()
