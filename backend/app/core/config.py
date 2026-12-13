"""Application settings, loaded from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Comma-separated in the environment ("a,b"); JSON lists also accepted. NoDecode stops pydantic-settings from
# JSON-parsing the raw string before our validator splits it.
CsvList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="LANTERN_", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = False

    database_url: str = "postgresql+psycopg://lantern:lantern@127.0.0.1:5432/lantern"

    # Authentication
    jwt_secret: str = Field(default="change-me-in-development-only-0123456789", min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 12
    allow_registration: bool = True

    cors_origins: CsvList = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Machine learning
    embedding_backend: Literal["sentence-transformers", "hashing"] = "sentence-transformers"
    default_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    multilingual_embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    allowed_embedding_models: CsvList = [
        "sentence-transformers/all-MiniLM-L6-v2",
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "sentence-transformers/all-mpnet-base-v2",
        "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
    ]
    # Users may type any Hugging Face sentence-transformers model id (downloaded on first use, no remote code).
    allow_custom_models: bool = True
    # Optional OpenAI-compatible embeddings endpoint (e.g. Ollama http://localhost:11434/v1, vLLM, a hosted API)
    # for LLM-based embeddings. Each name in embedding_api_models becomes the model "api:<name>".
    embedding_api_url: str | None = None
    embedding_api_key: str | None = None
    embedding_api_models: CsvList = []
    embedding_batch_size: int = 64
    embedding_device: str | None = None
    model_cache_dir: str | None = None

    # Background worker
    worker_poll_seconds: float = 1.0
    run_jobs_inline: bool = False
    embedded_worker: bool = False
    auto_evaluate_after_annotation: bool = True

    max_upload_mb: int = 50
    upload_dir: str = "./data/uploads"
    demo_dataset_path: str = "../datasets/demo/lantern_demo.json"

    @field_validator("embedding_device", "model_cache_dir", "embedding_api_url", "embedding_api_key", mode="before")
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("cors_origins", "allowed_embedding_models", "embedding_api_models", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            if value.strip().startswith("["):
                import json

                return json.loads(value)
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
