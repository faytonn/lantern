"""Text encoders.

`SentenceTransformerEncoder` is the real model (default: all-MiniLM-L6-v2, 384 dimensions). It runs locally;
the weights are downloaded once from the Hugging Face Hub and cached.

`HashingEncoder` is a deterministic bag-of-words / character n-gram encoder with no model download. It exists
for tests and for fully offline demos, is registered under its own model name and therefore never mixed with
transformer vectors.
"""

from __future__ import annotations

import hashlib
import re
import threading
from functools import lru_cache
from typing import Protocol

import numpy as np

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)

HASHING_MODEL_NAME = "lantern/hashing-384"


class Encoder(Protocol):
    name: str
    version: str
    dimensions: int

    def encode(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        """Return an (n, dimensions) float32 array of L2-normalised vectors."""
        ...


def _normalise(matrix: np.ndarray) -> np.ndarray:
    matrix = np.asarray(matrix, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class HashingEncoder:
    name = HASHING_MODEL_NAME
    version = "1"

    def __init__(self, dimensions: int = 384):
        self.dimensions = dimensions

    def _features(self, text: str) -> list[str]:
        text = text.lower()
        words = re.findall(r"\w+", text)
        feats = [f"w:{w}" for w in words]
        feats += [f"b:{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        for w in words:
            padded = f"#{w}#"
            feats += [f"c:{padded[i:i + 3]}" for i in range(max(1, len(padded) - 2))]
        return feats

    def encode(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        out = np.zeros((len(texts), self.dimensions), dtype=np.float32)
        for row, text in enumerate(texts):
            for feat in self._features(text):
                digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
                h = int.from_bytes(digest, "little")
                weight = 1.0 if feat.startswith("w:") else 0.5 if feat.startswith("b:") else 0.25
                out[row, h % self.dimensions] += weight if (h >> 32) & 1 else -weight
        return _normalise(out)


class SentenceTransformerEncoder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer  # heavy import, done lazily

        settings = get_settings()
        log.info("loading_embedding_model", model=model_name)
        self._model = SentenceTransformer(
            model_name, device=settings.embedding_device, cache_folder=settings.model_cache_dir
        )
        self._lock = threading.Lock()
        self.name = model_name
        get_dim = getattr(self._model, "get_embedding_dimension", None) or self._model.get_sentence_embedding_dimension
        self.dimensions = int(get_dim())
        self.version = self._resolve_version()

    def _resolve_version(self) -> str:
        """Pin the exact weights: the Hugging Face Hub commit hash of the cached snapshot, plus the library version."""
        import sentence_transformers

        revision = "local"
        try:
            from huggingface_hub import snapshot_download

            path = snapshot_download(self.name, local_files_only=True, cache_dir=get_settings().model_cache_dir)
            match = re.search(r"snapshots[\\/]+([0-9a-f]{7,40})", path)
            if match:
                revision = match.group(1)[:12]
        except Exception:  # noqa: BLE001 - a local path or offline cache without metadata
            pass
        return f"{revision}+st{sentence_transformers.__version__}"

    def encode(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        with self._lock:
            vectors = self._model.encode(
                texts,
                batch_size=batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        return _normalise(vectors)


class ApiEncoder:
    """LLM-based embeddings from any OpenAI-compatible `/embeddings` endpoint (Ollama, vLLM, LM Studio, hosted APIs).

    Model name in Lantern: "api:<remote model>". Vectors are L2-normalised like every other encoder, and stored
    under that name, so they never mix with sentence-transformer vectors.
    """

    def __init__(self, model_name: str):
        settings = get_settings()
        if not settings.embedding_api_url:
            raise ValueError("LANTERN_EMBEDDING_API_URL is not configured")
        self.name = model_name
        self.remote = model_name.removeprefix(API_PREFIX)
        self.url = settings.embedding_api_url.rstrip("/") + "/embeddings"
        self.key = settings.embedding_api_key
        self.version = f"api:{self.remote}"
        self.dimensions = int(self._request(["dimension probe"]).shape[1])

    def _request(self, texts: list[str]) -> np.ndarray:
        import json
        import urllib.request

        body = json.dumps({"model": self.remote, "input": texts}).encode()
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310 - URL comes from server config
            payload = json.loads(response.read())
        rows = sorted(payload["data"], key=lambda d: d.get("index", 0))
        return np.asarray([r["embedding"] for r in rows], dtype=np.float32)

    def encode(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        parts = [self._request(texts[i : i + batch_size]) for i in range(0, len(texts), batch_size)]
        return _normalise(np.vstack(parts) if parts else np.zeros((0, self.dimensions)))


API_PREFIX = "api:"
_HF_ID = re.compile(r"^[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.-]{0,95}$")

_encoders: dict[str, Encoder] = {}
_encoders_lock = threading.Lock()


def available_models() -> list[str]:
    settings = get_settings()
    models = list(dict.fromkeys(settings.allowed_embedding_models))
    if settings.embedding_api_url:
        models += [f"{API_PREFIX}{m}" for m in settings.embedding_api_models]
    if HASHING_MODEL_NAME not in models:
        models.append(HASHING_MODEL_NAME)
    return models


def is_model_allowed(model_name: str) -> bool:
    """Configured models always; any well-formed Hugging Face id when custom models are enabled."""
    if model_name in available_models():
        return True
    return get_settings().allow_custom_models and bool(_HF_ID.match(model_name))


def default_model() -> str:
    settings = get_settings()
    return HASHING_MODEL_NAME if settings.embedding_backend == "hashing" else settings.default_embedding_model


def get_encoder(model_name: str) -> Encoder:
    if not is_model_allowed(model_name):
        raise ValueError(f"Embedding model '{model_name}' is not allowed")
    with _encoders_lock:
        if model_name not in _encoders:
            if model_name == HASHING_MODEL_NAME:
                _encoders[model_name] = HashingEncoder()
            elif model_name.startswith(API_PREFIX):
                _encoders[model_name] = ApiEncoder(model_name)
            else:
                _encoders[model_name] = SentenceTransformerEncoder(model_name)
        return _encoders[model_name]


@lru_cache(maxsize=1)
def multilingual_models() -> frozenset[str]:
    """Models whose vector spaces align across languages (safe for cross-language comparison)."""
    return frozenset(m for m in available_models() if is_multilingual(m))


def is_multilingual(model_name: str) -> bool:
    """Heuristic from the model name. Cross-language comparisons are only allowed for these models."""
    name = model_name.lower()
    return name.startswith("lantern/") or any(t in name for t in ("multilingual", "labse", "bge-m3", "multi-qa-mpnet-base-dot-v1-multi"))
