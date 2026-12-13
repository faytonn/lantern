# Build context: repository root (so the demo dataset is baked into the image).
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models \
    NUMBA_CACHE_DIR=/tmp/numba-cache

RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app

# CPU-only PyTorch keeps the image ~1.5 GB smaller than the default CUDA build.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu

COPY backend/pyproject.toml ./
RUN mkdir app && touch app/__init__.py && pip install ".[dev]" && rm -rf app

COPY backend/ ./
COPY datasets/demo/lantern_demo.json /app/datasets/demo/lantern_demo.json
RUN pip install --no-deps -e . && useradd --create-home --uid 1000 lantern && mkdir -p /models /data/uploads && chown -R lantern /models /data /app
USER lantern

ENV LANTERN_DEMO_DATASET_PATH=/app/datasets/demo/lantern_demo.json \
    LANTERN_UPLOAD_DIR=/data/uploads

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s CMD curl -fsS http://localhost:8000/api/health || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
