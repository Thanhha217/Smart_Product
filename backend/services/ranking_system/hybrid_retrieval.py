"""Hybrid candidate retrieval for the live ranker (RANKER_MODE=hybrid).

Measured offline in docs/research/hybrid-retrieval.md (evaluation/export_hybrid.py is the same
logic run over the evaluation queries):

  semantic  FAISS top-`pool` on the CLIP text embedding (price > 0)
  lexical   db-search /search (category / brand / budget understood from the text, remaining
            words in the name), has_price=true, relevance order. If that returns nothing, the
            same search with only the understood category / brand / budget.
  hybrid    reciprocal rank fusion (k = 60) of the two lists, top `pool`.

The model then scores 7 production features + 4 query-match features (evaluation/query_features.py).
If db-search cannot be reached the ranker keeps the FAISS list alone (logged), so search never
fails because of it.
"""

from __future__ import annotations

import logging
import os

import numpy as np

from evaluation.fusion import rrf
from evaluation.query_features import query_features

log = logging.getLogger(__name__)

MODES = ("faiss", "hybrid", "bge")      # bge: bge_retrieval.py (text queries only)
DEFAULT_MODE = "faiss"
HYBRID_POOL = 50                     # pool size used in the offline measurement
PAGE_SIZE = 48                       # db-search maximum page size
DB_SEARCH_URL = os.environ.get("DB_SEARCH_URL", "http://smartproductfinder-db-search:8061")


def ranker_mode(env: dict | None = None) -> str:
    """RANKER_MODE from the environment; anything unknown falls back to the current FAISS ranker."""
    value = ((env if env is not None else os.environ).get("RANKER_MODE") or DEFAULT_MODE).strip().lower()
    if value not in MODES:
        log.warning("unknown RANKER_MODE=%r, using %s", value, DEFAULT_MODE)
        return DEFAULT_MODE
    return value


def lexical_ids(query: str, n: int, get, url: str = DB_SEARCH_URL, timeout: float = 10.0) -> tuple[list[int], str]:
    """Product ids from the db-search keyword/category search. `get` is requests.get (injected for tests)."""
    def fetch(params: dict) -> list[int]:
        ids: list[int] = []
        page = 1
        while len(ids) < n:
            data = get(f"{url}/search", params={**params, "has_price": "true", "page": page,
                                                 "page_size": PAGE_SIZE}, timeout=timeout).json()
            items = data.get("items") or []
            ids += [int(it["product_id"]) for it in items]
            if len(items) < PAGE_SIZE:
                break
            page += 1
        return ids[:n]

    ids = fetch({"q": query})
    if ids:
        return ids, "query"
    understood = get(f"{url}/search", params={"q": query, "page_size": 1},
                     timeout=timeout).json().get("understood") or {}
    params = {k: understood[k] for k in ("category", "brand", "min_price", "max_price") if understood.get(k)}
    return (fetch(params), "understood_only") if params else ([], "none")


def safe_lexical_ids(query: str, n: int, get, url: str = DB_SEARCH_URL) -> tuple[list[int], str]:
    try:
        return lexical_ids(query, n, get, url)
    except Exception as exc:  # network / JSON errors: keep serving FAISS results
        log.warning("db-search unavailable, hybrid falls back to FAISS only: %s", exc)
        return [], "error"


def fuse(semantic: list[int], lexical: list[int], pool: int = HYBRID_POOL) -> list[int]:
    return rrf([semantic, lexical])[:pool]


def cosine(index, query_vec, pid: int) -> float:
    """Cosine of the query to a product's stored vector; NaN when the product has none."""
    try:
        vec = index.reconstruct(int(pid))
    except Exception:
        return float("nan")
    vec = np.asarray(vec, dtype=float)
    vec = vec / (np.linalg.norm(vec) or 1.0)
    return float(np.dot(np.asarray(query_vec, dtype=float).reshape(-1), vec))


def hybrid_features(query: str, products, base_features: np.ndarray, similarity: np.ndarray) -> np.ndarray:
    """7 production features (similarity kept NaN when missing) + 4 query-match features."""
    base = np.array(base_features, dtype=float)
    base[:, 0] = similarity
    qf = np.array([query_features(query, p.product_name, p.final_price) for p in products], dtype=float)
    return np.hstack([base, qf.reshape(len(products), 4)])
