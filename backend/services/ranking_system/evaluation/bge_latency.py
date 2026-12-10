"""Per-query latency and memory of the RANKER_MODE=bge first stage (bge_retrieval.BgeRetriever).

For each of the 39 T18 queries (evaluation/queries_6cat.txt), after --warmup untimed queries:
    encode   bge-m3 query vector (batch of 1)
    search   exact cosine over the bge index (bge_retrieval.exact_top_n)
    rerank@N bge-reranker-v2-m3 over the first N dense hits, one batch, for every N in --tops
Documents come from a catalogue export (evaluation/text_embedding_products.sql), so no database is
needed; the database read of the live path is timed by evaluation/bge_e2e_run.py.
Times are wall clock around the call, with torch.cuda.synchronize() on GPU.

    python -m evaluation.bge_latency --index <dir>/products_bge_m3.faiss --products products.jsonl \
        --device cuda --dtype float16 --tops 20,30,50 --out latency_cuda_fp16.json
"""

from __future__ import annotations

import argparse
import json
import platform
import resource
import time
from pathlib import Path

import numpy as np

import bge_retrieval as br
from evaluation.text_embedding_eval import load_queries, read_jsonl


def percentiles(values: list[float]) -> dict:
    a = np.asarray(values, dtype=float)
    return {"p50": round(float(np.percentile(a, 50)), 1), "p95": round(float(np.percentile(a, 95)), 1),
            "mean": round(float(a.mean()), 1), "max": round(float(a.max()), 1), "n": int(a.size)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", required=True)
    ap.add_argument("--products", type=Path, required=True)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--dtype", default="auto")
    ap.add_argument("--tops", default="20,30,50")
    ap.add_argument("--threads", type=int, default=0, help="torch CPU threads (0 = torch default)")
    ap.add_argument("--warmup", type=int, default=3)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    import torch
    if args.threads:
        torch.set_num_threads(args.threads)
    torch.manual_seed(42)
    tops = [int(x) for x in args.tops.split(",")]
    cfg = br.BgeConfig(index_path=args.index, top_n=max(tops), device=args.device, dtype=args.dtype)
    cuda = args.device == "cuda"
    if cuda:
        torch.cuda.reset_peak_memory_stats()
        free0, total = torch.cuda.mem_get_info()
    t0 = time.monotonic()
    retr = br.BgeRetriever(cfg).load()
    load_s = time.monotonic() - t0
    if cuda:
        free_loaded, _ = torch.cuda.mem_get_info()
    docs = br.documents_for(read_jsonl(args.products))
    queries = load_queries()

    def sync():
        if cuda:
            torch.cuda.synchronize()

    def one(q: str) -> dict:
        rec = {"query": q}
        sync(); t = time.perf_counter()
        vec = retr.encode_query(q)
        sync(); rec["encode_ms"] = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        hits = br.exact_top_n(vec, retr.matrix, retr.ids, max(tops))
        rec["search_ms"] = (time.perf_counter() - t) * 1000
        ids = [pid for pid, _ in hits]
        for n in tops:
            sync(); t = time.perf_counter()
            scores = retr.rerank_scores(q, [docs[i] for i in ids[:n]])
            sync(); rec[f"rerank{n}_ms"] = (time.perf_counter() - t) * 1000
            if n == max(tops):
                order = br.rerank_order(ids[:n], scores, n)
                rec["top10_reranked"] = [ids[i] for i in order[:10]]
        rec["top10_dense"] = ids[:10]
        return rec

    for q in queries[: args.warmup]:
        one(q)
    rows = [one(q) for q in queries]
    summary = {"encode_ms": percentiles([r["encode_ms"] for r in rows]),
               "search_ms": percentiles([r["search_ms"] for r in rows])}
    for n in tops:
        summary[f"rerank{n}_ms"] = percentiles([r[f"rerank{n}_ms"] for r in rows])
        summary[f"total{n}_ms"] = percentiles([r["encode_ms"] + r["search_ms"] + r[f"rerank{n}_ms"] for r in rows])
    out = {"device": retr.device, "dtype": retr.dtype, "tops": tops, "warmup": args.warmup,
           "threads": torch.get_num_threads(), "n_queries": len(rows), "load_seconds": round(load_s, 1),
           "index": args.index, "index_meta": {k: retr.meta.get(k) for k in ("model", "revision", "template",
                                                                              "dtype", "n_products")},
           "embed": f"{cfg.embed_model}@{cfg.embed_revision}", "rerank": f"{cfg.rerank_model}@{cfg.rerank_revision}",
           "torch": torch.__version__, "python": platform.python_version(),
           "max_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
           "summary": summary, "per_query": rows}
    if cuda:
        free_end, _ = torch.cuda.mem_get_info()
        out["gpu"] = {"name": torch.cuda.get_device_name(0), "capability": list(torch.cuda.get_device_capability(0)),
                      "total_mb": round(total / 2**20), "max_allocated_mb": round(torch.cuda.max_memory_allocated() / 2**20),
                      "max_reserved_mb": round(torch.cuda.max_memory_reserved() / 2**20),
                      "device_used_after_load_mb": round((free0 - free_loaded) / 2**20),
                      "device_used_at_end_mb": round((free0 - free_end) / 2**20)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "per_query"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
