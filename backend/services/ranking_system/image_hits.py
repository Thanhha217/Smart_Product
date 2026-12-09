"""Image-index hits -> products.

images.faiss stores one vector per row of the `image` table, under `image.id` (etl-worker
data_loader.load_image_embeddings, tools/rebuild_image_index.py). Before 09/12/2026 the ranking service
read those ids as product ids, so a photo search returned whichever products happened to share the
numbers. A product has 1-2 pictures, so the hits are collapsed to products here: a product's score is
its best picture's score, products in order of that score.

Pure functions (no faiss, no database): product_searcher.py and the offline evaluation
(evaluation/image_search_eval.py) share them.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping

# FAISS hits fetched per product wanted: products have 1-2 pictures, and some hits may belong to
# products without a price that the ranker drops later.
OVERFETCH = 4


def image_search_k(n: int, ntotal: int) -> int:
    """How many picture hits to ask FAISS for when n products are wanted."""
    return max(0, min(int(ntotal), max(int(n), 1) * OVERFETCH))


def collapse_to_products(image_ids: Iterable[int], scores: Iterable[float],
                         image_to_product: Mapping[int, int], n: int | None = None) -> list[tuple[int, float]]:
    """[(product_id, best score)] best first; ids FAISS pads with (-1) and pictures no longer in the
    `image` table are skipped. Ties keep the FAISS order."""
    best: dict[int, float] = {}
    order: list[int] = []
    for image_id, score in zip(image_ids, scores):
        image_id = int(image_id)
        if image_id < 0:
            continue
        product_id = image_to_product.get(image_id)
        if product_id is None:
            continue
        product_id = int(product_id)
        score = float(score)
        if product_id not in best:
            best[product_id] = score
            order.append(product_id)
        elif score > best[product_id]:
            best[product_id] = score
    position = {pid: i for i, pid in enumerate(order)}
    ranked = sorted(order, key=lambda pid: (-best[pid], position[pid]))
    if n is not None:
        ranked = ranked[:n]
    return [(pid, best[pid]) for pid in ranked]


def merge_text_and_image(text_hits: Iterable[tuple[int, float]], image_hits: Iterable[tuple[int, float]],
                         n: int) -> list[tuple[int, float]]:
    """index_type "both": a product's score is the higher of its text and picture scores (both are
    cosine similarities of the same CLIP query vector), best first."""
    best: dict[int, float] = {}
    order: list[int] = []
    for pid, score in list(text_hits) + list(image_hits):
        pid, score = int(pid), float(score)
        if pid < 0:
            continue
        if pid not in best:
            best[pid] = score
            order.append(pid)
        elif score > best[pid]:
            best[pid] = score
    position = {pid: i for i, pid in enumerate(order)}
    ranked = sorted(order, key=lambda pid: (-best[pid], position[pid]))[:n]
    return [(pid, best[pid]) for pid in ranked]
