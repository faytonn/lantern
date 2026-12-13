"""Download embedding model weights into the Hugging Face cache ahead of time (optional).

    docker compose run --rm worker python scripts/download_models.py
"""

import sys

from sentence_transformers import SentenceTransformer

from app.core.config import get_settings

models = sys.argv[1:] or [get_settings().default_embedding_model, get_settings().multilingual_embedding_model]
for name in models:
    model = SentenceTransformer(name)
    get_dim = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
    print(f"{name}: {get_dim()} dimensions, cached")
