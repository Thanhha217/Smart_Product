FROM python:3.12-slim

WORKDIR /app

# Install system dependencies required for compiling and running catboost C++ extensions
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Build context is backend/services so the db-search query parser (search_query.py, used by the
# hybrid ranker's query-match features) is copied from its single source.
COPY ranking_system/requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

# RANKER_MODE=bge needs torch + sentence-transformers. Off by default: nothing more is installed
# unless the image is built with --build-arg WITH_BGE=1. For a GPU (RTX 50xx = sm_120) use a
# CUDA >= 12.8 wheel index, e.g. TORCH_INDEX_URL=https://download.pytorch.org/whl/cu130 TORCH_VERSION=2.13.0.
ARG WITH_BGE=0
ARG TORCH_VERSION=2.15.0
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
COPY ranking_system/requirements-bge.txt .
RUN if [ "$WITH_BGE" = "1" ]; then \
      pip install --no-cache-dir --index-url "$TORCH_INDEX_URL" "torch==$TORCH_VERSION" && \
      pip install --no-cache-dir -r requirements-bge.txt; \
    fi

COPY ranking_system/ .
COPY db-search/search_query.py ./search_query.py

EXPOSE 8008

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8008"]
