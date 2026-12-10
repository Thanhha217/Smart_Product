from fastapi import FastAPI, HTTPException
from ranker import query_ranking_system
from product_embeddings import UnreadableImage
from dto.ranking_system_dto import QueryWithImageDTO
from typing import Optional
import marqo_search

import traceback
app = FastAPI()


@app.on_event("startup")
def _preload_marqo_index():
    marqo_search.preload()

@app.get("/")
def root():
    return {"message": "Hello World"}

@app.post("/query")
async def query_endpoint(q: str = None, limit: int = 32, payload: QueryWithImageDTO = None):
  try:
    image_base64 = payload.image if payload else None

    info = {}
    product_ids, reasons = query_ranking_system(
        query=q, limit=limit, image_base64=image_base64, info=info
    )

    return {"products": product_ids, "reasons": reasons, "image_backbone": info.get("image_backbone")}

  except UnreadableImage as e:
    raise HTTPException(status_code=400, detail=str(e))
  except Exception as e:
    print("--- ERREUR INTERNE DETAILS ---")
    traceback.print_exc()
    raise HTTPException(status_code=500, detail=str(e))