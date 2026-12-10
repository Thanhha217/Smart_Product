import os
import faiss
from sqlmodel import Session, create_engine, text
from product_embeddings import create_text_embedding
import numpy as np

from image_hits import collapse_to_products, image_search_k, merge_text_and_image
import marqo_search

POSTGRES_URL = os.environ.get("POSTGRES_URL")
FAISS_INDEX_PATH = os.environ.get("FAISS_INDEX_PATH")
FAISS_IMAGE_INDEX_PATH = os.environ.get("FAISS_IMAGE_INDEX_PATH")

_TEXT_INDEX = None
_IMAGE_INDEX = None

if not POSTGRES_URL:
    raise ValueError("POSTGRES_URL environment variable is not set")
if not FAISS_INDEX_PATH:
    raise ValueError("FAISS_INDEX_PATH environment variable is not set")

engine = create_engine(POSTGRES_URL, pool_pre_ping=True)  # survive a database restart: test a pooled connection before use

# print(f"Loading FAISS Index from {FAISS_INDEX_PATH}...")
# index = faiss.read_index(FAISS_INDEX_PATH)
# print(f"Index loaded successfully. Total text vectors: {index.ntotal}")

def _load_faiss():
    global _TEXT_INDEX, _IMAGE_INDEX
    _TEXT_INDEX = faiss.read_index(FAISS_INDEX_PATH)
    _IMAGE_INDEX = faiss.read_index(FAISS_IMAGE_INDEX_PATH)

    return _TEXT_INDEX, _IMAGE_INDEX

def image_product_map(image_ids):
    """image.id -> image.product_id for the given picture ids (rows deleted since are absent)."""
    ids = [int(i) for i in image_ids if int(i) >= 0]
    if not ids:
        return {}
    with Session(engine) as session:
        rows = session.exec(text("SELECT id, product_id FROM image WHERE id = ANY(CAST(:ids AS integer[]))"),
                            params={"ids": ids}).all()
    return {int(r[0]): int(r[1]) for r in rows}


def _image_hits(image_index, query_embedding, n):
    """Products of the pictures nearest to the query: [(product_id, cosine)], best first."""
    k = image_search_k(n, image_index.ntotal)
    if k == 0:
        return []
    dist_img, idx_img = image_index.search(query_embedding, k)
    mapping = image_product_map(idx_img[0].tolist())
    return collapse_to_products(idx_img[0].tolist(), dist_img[0].tolist(), mapping, n)


def get_similar_products_indices(query_embedding, n, index_type='text'):
    """(product ids [[...]], scores in [0, 1] [[...]]) of the n nearest products.

    text: products.faiss (ids are product ids). image: images.faiss, whose ids are image ids, mapped
    to products (image_hits.py). both: the higher of the two scores per product."""
    text_index, image_index = _load_faiss()

    query_embedding = np.asarray(query_embedding, dtype=np.float32)
    if(len(query_embedding.shape) == 1):
        query_embedding = np.expand_dims(query_embedding, axis=0)

    if index_type == 'text':
        distances, indices = text_index.search(query_embedding, n)
        return indices, (distances + 1) / 2

    image_hits = _image_hits(image_index, query_embedding, n)
    if index_type == "both":
        dist_text, idx_text = text_index.search(query_embedding, n)
        text_hits = [(int(i), float(d)) for i, d in zip(idx_text[0], dist_text[0]) if int(i) >= 0]
        pairs = merge_text_and_image(text_hits, image_hits, n)
    else:
        pairs = image_hits

    indices = np.array([[p[0] for p in pairs]], dtype=np.int64)
    distances = np.array([[p[1] for p in pairs]], dtype=np.float32)
    return indices, (distances + 1) / 2

def get_similar_products_marqo(image_base64, n):
    """Photo-only query, IMAGE_BACKBONE=marqo: (product ids [[...]], scores in [0, 1] [[...]]) from the
    uncropped picture's Marqo-Ecommerce-L vector in images_marqo.faiss (ids = image ids, mapped to
    products like images.faiss). Raises marqo_search.MarqoUnavailable when this path cannot answer."""
    from product_embeddings import OPEN_CLIP_PROVIDER, UnreadableImage, _session
    index, query_embedding = marqo_search.query_vector(image_base64, _session.post, OPEN_CLIP_PROVIDER, UnreadableImage)
    pairs = _image_hits(index, query_embedding, n)
    indices = np.array([[p[0] for p in pairs]], dtype=np.int64)
    distances = np.array([[p[1] for p in pairs]], dtype=np.float32)
    return indices, (distances + 1) / 2


def get_products_from_ids(product_ids):
    product_ids = [int(product_id) for product_id in product_ids if int(product_id) >= 0]

    with Session(engine) as session:
        query = """
            SELECT
                *, 
                product.id AS product_id,
                product.name AS product_name,
                seller.name AS seller_name,
                platform.name AS platform_name
            FROM product
            INNER JOIN seller ON product.seller_id = seller.id
            INNER JOIN return_policy ON product.return_policy_id = return_policy.id
            INNER JOIN platform ON product.platform_id = platform.id
            WHERE product.id = ANY(CAST(:product_ids AS integer[]))
            ORDER BY array_position(CAST(:product_ids AS integer[]), product.id)
        """
        
        # 2. Execute the string wrapped in text()
        return session.exec(text(query), params={"product_ids": product_ids}).all()
    
    return []

def get_product_embedings_from_ids(product_ids):
    index = _load_faiss()
    return index.reconstruct(product_ids).reshape(1, -1)
    