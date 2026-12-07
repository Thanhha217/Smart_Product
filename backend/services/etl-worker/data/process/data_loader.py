import os
from pathlib import Path
import threading

import faiss
import numpy as np

from sqlalchemy.exc import IntegrityError
from sqlalchemy import delete
from sqlmodel import Session, select

from data import engine
from datetime import datetime
from data.schemes.product import Product
from data.schemes.image import Image
from data.schemes.product_spec import ProductSpec

_faiss_lock = threading.Lock()

EMBED_DIM = 512
FAISS_INDEX_PATH = os.environ.get("FAISS_INDEX_PATH", "/opt/faiss_index/products.faiss")
FAISS_IMAGE_INDEX_PATH = os.environ.get("FAISS_IMAGE_INDEX_PATH", "/opt/faiss_index/images.faiss")

def new_index():
    return faiss.IndexIDMap2(faiss.IndexHNSWFlat(EMBED_DIM, 32, faiss.METRIC_INNER_PRODUCT))


def _open_index(path: Path):
    """Continue the index on disk. Starting from an empty one would overwrite every
    product indexed before this worker (re)started at the next write."""
    if path.exists():
        try:
            loaded = faiss.read_index(str(path))
            print(f"FAISS index {path} loaded ({loaded.ntotal} vectors).", flush=True)
            return loaded
        except Exception as error:
            print(f"FAISS index {path} unreadable ({error}); starting a new one.", flush=True)
    return new_index()


index_path = Path(FAISS_INDEX_PATH)
index_path.parent.mkdir(parents=True, exist_ok=True)

image_index_path = Path(FAISS_IMAGE_INDEX_PATH)
image_index_path.parent.mkdir(parents=True, exist_ok=True)

index = _open_index(index_path)
image_index = _open_index(image_index_path)

# The five shop threads create platform / seller / category / return-policy rows. On an empty
# database two of them created "smartphones" at the same moment: the second hit the unique index
# ix_category_slug and its message was lost (staging run 07/12/2026). One lock serialises these
# small look-ups inside the worker; the IntegrityError branch covers a second worker process.
_lookup_lock = threading.Lock()


def get_or_create(session: Session, instance, unique_column="name"):
    model_class = type(instance)
    columns = unique_column if isinstance(unique_column, list) else [unique_column]
    statement = select(model_class).where(*[getattr(model_class, c) == getattr(instance, c) for c in columns])

    with _lookup_lock:
        existing_instance = session.exec(statement).first()
        if existing_instance:
            return existing_instance
        session.add(instance)
        try:
            session.commit()
        except IntegrityError:
            # created by another process between our SELECT and INSERT: use that row
            session.rollback()
            existing_instance = session.exec(statement).first()
            if existing_instance is None:
                raise
            return existing_instance
        session.refresh(instance)
        return instance


def get_or_create_product(session: Session, product, platform_id):
    """(product row, created). One row per (product_url, platform_id): a page crawled again updates
    its row (unique index ux_product_url_platform, tools/clean_db.py)."""
    model_class = type(product)

    statement = select(model_class).where(
        (model_class.product_url == product.product_url) &
        (model_class.platform_id == platform_id)
    )

    existing_product = session.exec(statement).first()

    if existing_product:
        
        existing_product.original_price = product.original_price
        existing_product.final_price = product.final_price
        existing_product.description = product.description
        existing_product.display_name = product.display_name
        existing_product.product_rating = product.product_rating
        existing_product.review_count = product.review_count
        existing_product.seller_id = product.seller_id
        existing_product.return_policy_id = product.return_policy_id
        existing_product.scraped_at = datetime.now().timestamp()

        # Carry over a fresh CO2e estimate. The estimator leaves these as None when
        # the row already had a value, so copying unconditionally would wipe it.
        if product.co2e_kg is not None:
            existing_product.co2e_kg = product.co2e_kg
            existing_product.co2e_source = product.co2e_source
            existing_product.co2e_confidence = product.co2e_confidence
            existing_product.co2e_explanation = product.co2e_explanation
            existing_product.co2e_explanation_vi = product.co2e_explanation_vi
            existing_product.co2e_category = getattr(product, "co2e_category", None)
            existing_product.co2e_references = getattr(product, "co2e_references", None)

        session.add(existing_product)
        session.commit()
        session.refresh(existing_product)
        return existing_product, False

    session.add(product)
    try:
        session.commit()
    except IntegrityError:
        # another worker stored the same page between our SELECT and INSERT: update that row
        session.rollback()
        return get_or_create_product(session, product, platform_id)
    session.refresh(product)
    return product, True


def load_data_into_database(obj: dict, embeddings: tuple):
    
    with Session(engine) as session:
        platform = get_or_create(session, obj["platform"])
        seller = get_or_create(session, obj["seller"])
        return_policy = get_or_create(session, obj["return_policy"], unique_column=["days_for_return", "free_delivery", "warranty_duration"])
        # Deduped on the taxonomy slug, not the display name, so every source's
        # wording for the same category collapses onto one row.
        category = get_or_create(session, obj["category"], unique_column="slug")

        product = obj["product"]
        product.platform_id = platform.id
        product.seller_id = seller.id
        product.return_policy_id = return_policy.id
        product.category_id = category.id

        product, created = get_or_create_product(session, product, platform.id)

        images = []
        image_embeddings = embeddings[1] if len(embeddings) > 1 else []
        known_urls = set(session.exec(select(Image.image_url).where(Image.product_id == product.id)).all())

        # Persist new images first, even when one or more embeddings are missing. A picture the
        # product already has is skipped (unique index ux_image_product_url).
        for idx, image in enumerate(obj["images"]):
            if image.image_url in known_urls:
                continue
            known_urls.add(image.image_url)
            image.product_id = product.id
            session.add(image)

            embedding = image_embeddings[idx] if idx < len(image_embeddings) else None
            images.append((image, embedding))

        # specs: the page as it is now replaces what an earlier crawl stored; a crawl that found no
        # table (old crawler, page changed) keeps the earlier rows instead of erasing them
        specs = obj.get("specs") or []
        if specs:
            session.execute(delete(ProductSpec).where(ProductSpec.product_id == product.id))
            for spec in specs:
                spec.product_id = product.id
                session.add(spec)

        session.commit()

        load_image_embeddings(
            [image.id for image, image_embedding in images if image_embedding is not None],
            [image_embedding for _, image_embedding in images if image_embedding is not None],
        )
        # The HNSW index cannot replace a vector: adding it again for a re-crawled product stored a
        # second copy under the same id (the same product twice in search results). A changed name
        # or description is picked up by the next rebuild (tools.backfill --keep-co2).
        if created:
            load_embedding(product.id, embeddings[0])

    with _faiss_lock:
        faiss.write_index(index, FAISS_INDEX_PATH)
        faiss.write_index(image_index, FAISS_IMAGE_INDEX_PATH)


def load_embedding(id: int, embedding: list[float]):
    
    np_embedding = np.array(embedding)
    np_embedding = np_embedding.astype("float32")
    np_embedding = np_embedding.reshape(1, -1)

    ids = np.array([id], dtype=np.int64)

    # the variable index is a global variable containing the faiss index
    faiss.normalize_L2(np_embedding)
    with _faiss_lock:
        index.add_with_ids(np_embedding, ids)

def load_embeddings(ids: list[int], embeddings: list[list[float]], index=index):
    if not ids:
        return
    try:
        np_embeddings = np.asarray(embeddings, dtype="float32")
        ids_array = np.asarray(ids, dtype=np.int64)
    except Exception as e:
        print(f"Error converting embeddings to numpy arrays: {e}", flush=True)
        return

    faiss.normalize_L2(np_embeddings)
    with _faiss_lock:
        index.add_with_ids(np_embeddings, ids_array)
    
def load_image_embeddings(image_ids: list[int], image_embeddings: list[list[float]]):
    if not image_embeddings or is_list_of_lists_empty(image_embeddings):
        return
    load_embeddings(image_ids, image_embeddings, index=image_index)

def is_list_of_lists_empty(lst):
    if not lst:
        return True
    for sublist in lst:
        if sublist:
            return False
    return True