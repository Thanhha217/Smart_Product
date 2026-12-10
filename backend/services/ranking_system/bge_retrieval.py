"""Text first stage for RANKER_MODE=bge: BAAI/bge-m3 dense retrieval, then BAAI/bge-reranker-v2-m3.

Chosen from the offline evaluation docs/research/text-embedding-eval.md (S3: NDCG@10 0.755 vs 0.616 for
the current /query on the 39 T18 queries) and measured end to end with the CO2 RRF in
docs/research/text-retrieval-integration.md.

    text query --bge-m3--> exact cosine over products_bge_m3.faiss (built by tools.build_bge_index)
               --> products from the database (price > 0, as the FAISS path) --> first BGE_RERANK_TOP_N
               --bge-reranker-v2-m3--> relevance order --> CO2 RRF (rrf.py, unchanged) --> ids

Product documents use the template of the offline evaluation (evaluation/text_embedding_eval.py,
build_document "full": name, display name, category, price, up to 10 key specs). The index side is
written once by the build tool; the reranker side is rebuilt from the database for every query, so a
price change is seen at once. CO2 never comes from here: the ranker reads product.co2e_kg from the
rows of product_searcher.get_products_from_ids, as in the other modes.

Models load from the local Hugging Face cache only (BGE_LOCAL_FILES_ONLY=1 by default): a missing
model is an error at start, never a download while serving. The index file carries a .meta.json with
model, revision, dtype and template; a mismatch with this configuration is refused. Every failure
leaves the ranker on the FAISS path (ranker.py logs it).
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from evaluation.text_embedding_eval import build_document

log = logging.getLogger(__name__)

# Revisions pinned in docs/research/text-embedding-eval.md §7 (Hugging Face commits, read 10/12/2026).
EMBED_MODEL = "BAAI/bge-m3"
EMBED_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"
RERANK_REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
TEMPLATE = "full"
MAX_LENGTH = 512
DEFAULT_TOP_N = 50                 # top-50 was the reranked pool of the offline evaluation
DEFAULT_INDEX_PATH = "/opt/faiss_index/products_bge_m3.faiss"
OVERFETCH = 2                      # dense hits fetched per kept candidate (products without a price are dropped)

# One row per product with what build_document needs. Same columns as evaluation/text_embedding_products.sql.
CATALOGUE_SQL = """
SELECT p.id AS product_id, p.name, p.display_name, p.final_price, c.name AS category,
       COALESCE((SELECT json_agg(json_build_array(s.spec_key, s.spec_value) ORDER BY s.id)
                 FROM product_spec s WHERE s.product_id = p.id), '[]'::json) AS specs
FROM product p JOIN category c ON c.id = p.category_id
{where}
ORDER BY p.id
"""


def _truthy(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


@dataclass(frozen=True)
class BgeConfig:
    index_path: str = DEFAULT_INDEX_PATH
    top_n: int = DEFAULT_TOP_N
    device: str = "auto"           # auto | cuda | cpu
    dtype: str = "auto"            # auto (float16 on cuda, float32 on cpu) | float16 | float32
    embed_model: str = EMBED_MODEL
    embed_revision: str = EMBED_REVISION
    rerank_model: str = RERANK_MODEL
    rerank_revision: str = RERANK_REVISION
    max_length: int = MAX_LENGTH
    local_files_only: bool = True

    @classmethod
    def from_env(cls, env: dict | None = None) -> "BgeConfig":
        env = env if env is not None else os.environ
        top_n = int(env.get("BGE_RERANK_TOP_N") or DEFAULT_TOP_N)
        if top_n < 1:
            raise ValueError(f"BGE_RERANK_TOP_N must be >= 1, got {top_n}")
        return cls(index_path=env.get("BGE_INDEX_PATH") or DEFAULT_INDEX_PATH,
                   top_n=top_n,
                   device=(env.get("BGE_DEVICE") or "auto").strip().lower(),
                   dtype=(env.get("BGE_DTYPE") or "auto").strip().lower(),
                   embed_revision=env.get("BGE_EMBED_REVISION") or EMBED_REVISION,
                   rerank_revision=env.get("BGE_RERANK_REVISION") or RERANK_REVISION,
                   local_files_only=_truthy(env.get("BGE_LOCAL_FILES_ONLY"), True))


def resolve_device(device: str, cuda_available: bool) -> str:
    if device == "auto":
        return "cuda" if cuda_available else "cpu"
    if device not in ("cuda", "cpu"):
        raise ValueError(f"BGE_DEVICE must be auto, cuda or cpu, got {device!r}")
    if device == "cuda" and not cuda_available:
        raise RuntimeError("BGE_DEVICE=cuda but torch sees no GPU")
    return device


def resolve_dtype(dtype: str, device: str) -> str:
    if dtype == "auto":
        return "float16" if device == "cuda" else "float32"
    if dtype not in ("float16", "float32"):
        raise ValueError(f"BGE_DTYPE must be auto, float16 or float32, got {dtype!r}")
    if dtype == "float16" and device == "cpu":
        raise ValueError("float16 is only supported on cuda here")
    return dtype


def meta_path(index_path: str | Path) -> Path:
    return Path(f"{index_path}.meta.json")


def index_meta_problems(meta: dict, cfg: BgeConfig) -> list[str]:
    """Why an index cannot serve this configuration (empty list = it can)."""
    problems = []
    for key, want in (("model", cfg.embed_model), ("revision", cfg.embed_revision), ("template", TEMPLATE)):
        if meta.get(key) != want:
            problems.append(f"{key}: index has {meta.get(key)!r}, service expects {want!r}")
    if not meta.get("n_products"):
        problems.append("index holds no product")
    return problems


def exact_top_n(query_vec: np.ndarray, matrix: np.ndarray, ids: np.ndarray, n: int) -> list[tuple[int, float]]:
    """Exact inner-product top-n; ties broken by smaller product id (as evaluation/text_embed_run.top_n)."""
    sims = matrix.astype(np.float32) @ np.asarray(query_vec, dtype=np.float32).reshape(-1)
    order = np.lexsort((ids, -sims))[:n]
    return [(int(ids[i]), float(sims[i])) for i in order]


def rerank_order(candidate_ids: list[int], scores, top_n: int) -> list[int]:
    """Positions of the candidates in relevance order: the first top_n by reranker score (ties: smaller
    product id, as the offline run), then any remaining candidates in their dense order."""
    head = list(range(min(top_n, len(candidate_ids))))
    if len(scores) != len(head):
        raise ValueError(f"{len(scores)} reranker scores for {len(head)} candidates")
    head.sort(key=lambda i: (-float(scores[i]), int(candidate_ids[i])))
    return head + list(range(len(head), len(candidate_ids)))


def relevance_from_order(order: list[int]) -> np.ndarray:
    """Relevance score per candidate position from an order (best first): only its rank is used by the
    RRF (rrf._rrf_fuse ranks the scores), so a strictly decreasing score keeps the order exactly."""
    scores = np.zeros(len(order), dtype=float)
    for rank, pos in enumerate(order):
        scores[pos] = float(len(order) - rank)
    return scores


def priced_in_order(dense_ids: list[int], rows: list, limit: int) -> list:
    """Product rows in dense order, without products whose price is 0 or NULL (as the FAISS path)."""
    by_id = {int(r.product_id): r for r in rows}
    kept = [by_id[i] for i in dense_ids if i in by_id and by_id[i].final_price and by_id[i].final_price > 0]
    return kept[:limit]


class BgeRetriever:
    """bge-m3 query encoder + exact search over the bge index + bge-reranker-v2-m3.

    `embedder`, `reranker` and `load_index` can be injected (tests); otherwise load() builds them."""

    def __init__(self, cfg: BgeConfig, embedder=None, reranker=None, matrix=None, ids=None, meta=None):
        self.cfg = cfg
        self.embedder, self.reranker = embedder, reranker
        self.matrix, self.ids, self.meta = matrix, ids, meta
        self._index_mtime = None
        self.device = self.dtype = None

    # ------------------------------------------------------------------ loading
    def load(self) -> "BgeRetriever":
        import torch
        from sentence_transformers import CrossEncoder, SentenceTransformer

        self.device = resolve_device(self.cfg.device, torch.cuda.is_available())
        self.dtype = resolve_dtype(self.cfg.dtype, self.device)
        torch_dtype = getattr(torch, self.dtype)
        self.load_index()
        self.embedder = SentenceTransformer(self.cfg.embed_model, revision=self.cfg.embed_revision,
                                            device=self.device, local_files_only=self.cfg.local_files_only,
                                            model_kwargs={"dtype": torch_dtype})
        self.embedder.max_seq_length = self.cfg.max_length
        self.reranker = CrossEncoder(self.cfg.rerank_model, revision=self.cfg.rerank_revision,
                                     device=self.device, max_length=self.cfg.max_length,
                                     local_files_only=self.cfg.local_files_only,
                                     model_kwargs={"dtype": torch_dtype})
        log.info("bge: %s@%s + %s@%s on %s %s, index %s (%d products), rerank top-%d",
                 self.cfg.embed_model, self.cfg.embed_revision[:8], self.cfg.rerank_model,
                 self.cfg.rerank_revision[:8], self.device, self.dtype, self.cfg.index_path,
                 len(self.ids), self.cfg.top_n)
        return self

    def load_index(self) -> None:
        import faiss

        meta = json.loads(meta_path(self.cfg.index_path).read_text(encoding="utf-8"))
        problems = index_meta_problems(meta, self.cfg)
        if problems:
            raise ValueError(f"bge index {self.cfg.index_path} does not match: " + "; ".join(problems))
        index = faiss.read_index(self.cfg.index_path)
        ids = faiss.vector_to_array(index.id_map).astype(np.int64)
        matrix = index.index.reconstruct_n(0, index.ntotal).astype(np.float32)
        if len(ids) != meta["n_products"]:
            raise ValueError(f"bge index holds {len(ids)} vectors, its meta says {meta['n_products']}")
        self.matrix, self.ids, self.meta = matrix, ids, meta
        self._index_mtime = os.path.getmtime(self.cfg.index_path)

    def refresh_index(self) -> None:
        """Re-read the index when the build tool replaced the file (one stat per query)."""
        try:
            mtime = os.path.getmtime(self.cfg.index_path)
        except OSError:
            return
        if self._index_mtime is not None and mtime != self._index_mtime:
            self.load_index()
            log.info("bge: index reloaded (%d products)", len(self.ids))

    # ------------------------------------------------------------------ query time
    def encode_query(self, query: str) -> np.ndarray:
        vec = self.embedder.encode([query], batch_size=1, normalize_embeddings=True, convert_to_numpy=True)
        return np.asarray(vec, dtype=np.float32).reshape(-1)

    def dense(self, query: str, n: int) -> list[tuple[int, float]]:
        return exact_top_n(self.encode_query(query), self.matrix, self.ids, min(n, len(self.ids)))

    def rerank_scores(self, query: str, documents: list[str]) -> np.ndarray:
        if not documents:
            return np.zeros(0, dtype=float)
        scores = self.reranker.predict([(query, d) for d in documents], batch_size=len(documents),
                                       convert_to_numpy=True, show_progress_bar=False)
        return np.asarray(scores, dtype=float).reshape(-1)


def documents_for(rows: list[dict]) -> dict[int, str]:
    """product id -> document text (template `full`) from CATALOGUE_SQL rows."""
    return {int(r["product_id"]): build_document(r, TEMPLATE) for r in rows}


def catalogue_rows(engine, product_ids: list[int] | None = None) -> list[dict]:
    """CATALOGUE_SQL rows as dicts (all products, or the given ids)."""
    from sqlmodel import Session, text

    where = "" if product_ids is None else "WHERE p.id = ANY(CAST(:ids AS integer[]))"
    params = {} if product_ids is None else {"ids": [int(i) for i in product_ids]}
    with Session(engine) as session:
        rows = session.exec(text(CATALOGUE_SQL.format(where=where)), params=params).mappings().all()
    out = []
    for r in rows:
        specs = r["specs"]
        if isinstance(specs, str):
            specs = json.loads(specs)
        price = r["final_price"]
        out.append({"product_id": int(r["product_id"]), "name": r["name"], "display_name": r["display_name"],
                    "final_price": None if price is None else float(price), "category": r["category"],
                    "specs": specs or []})
    return out


def rank_text_query(retriever: BgeRetriever, query: str, limit: int, get_products, get_documents):
    """Candidates and their relevance scores for one text query (no CO2 here).

    get_products(ids) -> product rows (product_searcher.get_products_from_ids);
    get_documents(ids) -> {product id: document text}.
    Returns (the first `limit` product rows in relevance order, a strictly decreasing relevance score
    for them, info dict). The pool is max(limit, top_n) priced products; the first top_n are reranked,
    any others keep their dense order behind them."""
    retriever.refresh_index()
    pool = max(int(limit), retriever.cfg.top_n)
    hits = retriever.dense(query, pool * OVERFETCH)
    dense_ids = [pid for pid, _ in hits]
    products = priced_in_order(dense_ids, list(get_products(dense_ids)), pool)
    if not products:
        return [], np.zeros(0), {"dense": len(dense_ids), "pool": 0, "reranked": 0}
    ids = [int(p.product_id) for p in products]
    head = ids[: retriever.cfg.top_n]
    docs = get_documents(head)
    missing = [i for i in head if i not in docs]
    if missing:
        raise LookupError(f"no document for products {missing[:5]}")
    scores = retriever.rerank_scores(query, [docs[i] for i in head])
    order = rerank_order(ids, scores, retriever.cfg.top_n)[: int(limit)]
    selected = [products[i] for i in order]
    dense_score = dict(hits)
    info = {"dense": len(dense_ids), "pool": len(products), "reranked": len(head),
            "rerank_scores": [float(scores[i]) if i < len(head) else None for i in order],
            "dense_scores": [dense_score[int(products[i].product_id)] for i in order]}
    return selected, relevance_from_order(list(range(len(selected)))), info
