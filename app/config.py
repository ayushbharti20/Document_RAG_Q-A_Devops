"""Application configuration loaded from environment variables.

Using pydantic-settings lets us validate all required settings at startup
and keep secrets out of source code.
"""

from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings populated from environment variables or .env."""

    # --- Application ---
    APP_NAME: str = "doc-qa-rag"
    APP_VERSION: str = "dev"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000

    # --- PostgreSQL ---
    # Default host "postgres" matches the service name in docker-compose.yml.
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "rag_db"
    POSTGRES_USER: str = "rag_user"
    POSTGRES_PASSWORD: str = "change_me_strong_password"

    # --- Qdrant Vector Database ---
    # Default host "qdrant" matches the service name in docker-compose.yml.
    QDRANT_HOST: str = "qdrant"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "documents"

    # --- Document Upload & Chunking ---
    MAX_UPLOAD_MB: int = 10
    CHUNK_SIZE: int = 500
    CHUNK_OVERLAP: int = 50
    UPLOAD_DIR: str = "/app/uploads"

    # --- Embeddings & Hugging Face Cache ---
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBED_BATCH_SIZE: int = 32
    HF_HOME: str = "/app/hf_cache"

    # --- Semantic Search ---
    TOP_K: int = 3
    MAX_QUESTION_CHARS: int = 500
    SEARCH_MIN_SCORE: float = 0.0

    # --- LLM & /ask Generation ---
    LLM_MODEL: str = "Qwen/Qwen2.5-1.5B-Instruct"
    LLM_DTYPE: str = "float32"
    LLM_MAX_NEW_TOKENS: int = 200
    # 0 means use os.cpu_count() at startup
    LLM_THREADS: int = 0
    LLM_MAX_CONCURRENCY: int = 1
    LLM_MAX_QUEUE: int = 2
    LLM_WARMUP: bool = True
    ASK_MIN_SCORE: float = 0.30
    CONTEXT_MIN_SCORE: float = 0.0
    ASK_QUEUE_TIMEOUT_S: int = 30

    # Read from a local .env file when running outside Docker; ignore unknown vars.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @computed_field
    @property
    def database_url(self) -> str:
        """Build a PostgreSQL connection URI from the individual POSTGRES_* vars."""
        # URL-encode username and password in case they contain special characters.
        user = quote_plus(self.POSTGRES_USER)
        password = quote_plus(self.POSTGRES_PASSWORD)
        return (
            f"postgresql://{user}:{password}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance so env vars are parsed once."""
    return Settings()
