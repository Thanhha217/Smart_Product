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

COPY ranking_system/ .
COPY db-search/search_query.py ./search_query.py

EXPOSE 8008

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8008"]
