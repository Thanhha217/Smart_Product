
import os

import catboost
import numpy as np
import re
import requests
import unicodedata


from product_embeddings import create_text_embedding, create_image_embedding
from product_featurer import compute_features
from product_searcher import _load_faiss, get_products_from_ids, get_similar_products_indices, get_similar_products_marqo
from product_embeddings import UnreadableImage
import marqo_search
from explanation_generator import generate_ranking_explanations
import hybrid_retrieval

MAX_RELEVANT_PRODUCTS = 20
from rrf import CARBON_RRF_WEIGHT, RRF_K, _ranks_from_scores, _rrf_fuse  # noqa: F401 (re-exported)

new_ranker = catboost.CatBoostRanker()
new_ranker.load_model('models/catboost_ranker_model.txt')
print("Model loaded from 'catboost_ranker_model.txt'")

# RANKER_MODE=faiss (default) keeps the ranker above unchanged; hybrid needs its own model file.
HYBRID_MODEL_PATH = os.environ.get("HYBRID_MODEL_PATH", "models/catboost_ranker_hybrid.txt")
RANKER_MODE = hybrid_retrieval.ranker_mode()
hybrid_ranker = None
if RANKER_MODE == "hybrid":
    if os.path.exists(HYBRID_MODEL_PATH):
        hybrid_ranker = catboost.CatBoostRanker()
        hybrid_ranker.load_model(HYBRID_MODEL_PATH)
        print(f"RANKER_MODE=hybrid, model loaded from '{HYBRID_MODEL_PATH}'")
    else:
        RANKER_MODE = "faiss"
        print(f"RANKER_MODE=hybrid but '{HYBRID_MODEL_PATH}' is missing: using the FAISS ranker")


def _normalize_text(value):
    normalized = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", normalized.lower()).strip()


def _build_name_boosts(query, product_list):
    normalized_query = _normalize_text(query)
    query_tokens = [token for token in normalized_query.split(" ") if token]

    boosts = []
    for product in product_list:
        normalized_name = _normalize_text(product.product_name)

        if normalized_query and normalized_query == normalized_name:
            boosts.append(2.0)
            continue

        if normalized_query and normalized_query in normalized_name:
            boosts.append(1.5)
            continue

        if not query_tokens:
            boosts.append(0.0)
            continue

        matched_tokens = sum(1 for token in query_tokens if token in normalized_name)

        if matched_tokens == len(query_tokens):
            boosts.append(1.0)
        else:
            boosts.append(0.25 * (matched_tokens / len(query_tokens)))

    return np.array(boosts, dtype=float)


def _query_hybrid(query, limit):
    """Text query, RANKER_MODE=hybrid: FAISS + db-search candidates (RRF), 11-feature model, CO2 RRF."""
    pool = max(limit, hybrid_retrieval.HYBRID_POOL)
    query_vec = create_text_embedding(query)
    indices, _ = get_similar_products_indices(query_vec, pool)
    sem_ids = [int(i) for i in indices[0].tolist() if int(i) >= 0]
    lex_ids, lex_mode = hybrid_retrieval.safe_lexical_ids(query, pool, requests.get)
    fused = hybrid_retrieval.fuse(sem_ids, lex_ids, pool)
    by_id = {int(p.product_id): p for p in get_products_from_ids(fused)}
    product_list = [by_id[i] for i in fused if i in by_id and by_id[i].final_price and by_id[i].final_price > 0]
    print(f"hybrid: faiss {len(sem_ids)}, lexical {len(lex_ids)} ({lex_mode}), pool {len(product_list)}")
    if not product_list:
        return [], []

    text_index, _ = _load_faiss()
    similarity = np.array([hybrid_retrieval.cosine(text_index, query_vec, int(p.product_id)) for p in product_list])
    base = compute_features(product_list, np.nan_to_num(similarity, nan=0.0))
    features = hybrid_retrieval.hybrid_features(query, product_list, base, similarity)
    scores = hybrid_ranker.predict(features)

    co2e_values = np.array([p.co2e_kg if p.co2e_kg is not None else np.nan for p in product_list], dtype=float)
    fused_order = list(_rrf_fuse(scores, co2e_values))[:limit]
    product_ids = [product_list[i].product_id for i in fused_order]
    reasons = generate_ranking_explanations(query, [product_list[i] for i in fused_order[:4]])
    return product_ids, reasons


def _relevance(query, image_base64, product_list, query_distance):
    """Relevance score per candidate, before the CO2 RRF.

    Photo only (no words): the picture similarity itself. The CatBoost model was trained on text
    queries; on the 81 cross-shop photo queries of 09/12/2026 its order put a right answer first for
    3/81 queries against 16/81 for similarity + CO2 RRF (docs/research/t17-image-search.md §6).
    Words (with or without a photo): CatBoost on the 7 features + name match boosts, as before."""
    if image_base64 and not query:
        return np.asarray(query_distance, dtype=float).reshape(-1)
    features = compute_features(product_list, query_distance)
    name_boosts = _build_name_boosts(query, product_list) if query else np.zeros(len(product_list))
    return new_ranker.predict(features) + name_boosts


def _marqo_candidates(image_base64, limit):
    """Photo-only query with IMAGE_BACKBONE=marqo: (indices, distances) from images_marqo.faiss, or None
    after logging why the ViT-B-32 picture path answers instead (index/meta missing or mismatched,
    clip-provider without the tower, any other error). An unreadable picture stays a 400."""
    try:
        return get_similar_products_marqo(image_base64, limit)
    except UnreadableImage:
        raise
    except Exception as error:
        print(f"IMAGE_BACKBONE=marqo fallback to ViT-B-32: {type(error).__name__}: {error}", flush=True)
        return None


def query_ranking_system(query, limit, image_base64=None, info=None):
    """Ranked product ids and reasons. `info` (optional dict) receives "image_backbone": the picture
    model used ("marqo" / "b32"; None for a text-only query)."""
    info = info if info is not None else {}
    info["image_backbone"] = None

    if not query and not image_base64:
        raise ValueError("Either query or image_base64 must be provided")

    if RANKER_MODE == "hybrid" and query and not image_base64:
        return _query_hybrid(query, limit)

    # Photo only + IMAGE_BACKBONE=marqo: Marqo-Ecommerce-L candidates, then the same product mapping,
    # price filter, similarity relevance and CO2 RRF as the ViT-B-32 photo path below.
    marqo_hits = None
    if image_base64 and not query and marqo_search.backbone() == "marqo":
        marqo_hits = _marqo_candidates(image_base64, limit)

    text_embedding = None
    image_embedding = None
    index_type = 'text'

    if query:
        text_embedding = create_text_embedding(query)

    if image_base64 and marqo_hits is None:
        image_embedding = create_image_embedding(image_base64)

    if text_embedding is not None and image_embedding is not None:
      text_embedding = text_embedding / np.linalg.norm(text_embedding)
      image_embedding = image_embedding / np.linalg.norm(image_embedding)
      query_embedding = (text_embedding + image_embedding) / 2.0
      query_embedding = query_embedding / np.linalg.norm(query_embedding)
      index_type = (
          "image"  
      )

    elif text_embedding is not None:
      query_embedding = text_embedding
      index_type = "text"

    elif image_embedding is not None:
      query_embedding = image_embedding
      index_type = "image"

    if marqo_hits is not None:
        indices, distances = marqo_hits
        info["image_backbone"] = "marqo"
    else:
        indices, distances = get_similar_products_indices(query_embedding, limit, index_type=index_type)
        info["image_backbone"] = "b32" if image_base64 else None
    print(f"Indices: {indices}, Distances: {distances}")
    ranked_pairs = [
        (int(product_id), similarity)
        for product_id, similarity in zip(indices[0].tolist(), distances[0])
        if int(product_id) >= 0
    ]
    ranked_ids = [product_id for product_id, _ in ranked_pairs]
    query_distance = np.array([similarity for _, similarity in ranked_pairs])
    product_list = get_products_from_ids(ranked_ids)

    if len(product_list) != len(ranked_ids):
        available_ids = {int(product.product_id) for product in product_list}
        ranked_pairs = [(product_id, similarity) for product_id, similarity in ranked_pairs if product_id in available_ids]
        ranked_ids = [product_id for product_id, _ in ranked_pairs]
        query_distance = np.array([similarity for _, similarity in ranked_pairs])

    offset = 0
    for i in range(len(product_list)):     
        if not (product_list[i-offset].final_price and product_list[i-offset].final_price > 0):   # 0 or NULL: no price
            product_list.pop(i-offset)
            query_distance = np.delete(query_distance, (i-offset))
            ranked_ids.pop(i-offset)
            offset += 1

    query_distance = np.asarray(query_distance).reshape(-1)

    if len(product_list) != len(query_distance):
        aligned_length = min(len(product_list), len(query_distance))
        product_list = product_list[:aligned_length]
        ranked_ids = ranked_ids[:aligned_length]
        query_distance = query_distance[:aligned_length]

    new_predictions = _relevance(query, image_base64, product_list, query_distance)

    # Sort items by ranking score (highest first)
    # ranked_indices = np.argsort(-new_predictions)  # Negative for descending order

    # Carbon footprint per candidate (NaN when not estimated -> middle carbon rank).
    co2e_values = np.array(
        [p.co2e_kg if p.co2e_kg is not None else np.nan for p in product_list],
        dtype=float,
    )

    # Fuse relevance + carbon rankings with RRF (carbon weight CARBON_RRF_WEIGHT).
    fused_order = _rrf_fuse(new_predictions, co2e_values)

    product_ids = [product_list[i].product_id for i in fused_order]

    # Generate brief LLM recommendation explanations for top 4 ranked products
    top_4_products = [product_list[i] for i in fused_order[:4]]
    reasons = generate_ranking_explanations(query, top_4_products)

    return product_ids, reasons