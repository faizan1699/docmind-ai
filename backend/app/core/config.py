"""Application configuration loaded from environment variables.

All settings are validated once at startup. Secrets are never logged and are
wrapped in :class:`pydantic.SecretStr` so accidental ``repr()`` calls cannot
leak them.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent

Environment = Literal["local", "test", "staging", "production"]
LLMProvider = Literal["openai", "azure_openai", "ollama", "extractive"]
EmbeddingProvider = Literal["openai", "sentence_transformers", "deterministic"]
VectorStoreBackend = Literal["chroma", "memory"]

_DEFAULT_SECRET = "change-me-in-production-please-generate-a-long-random-value"


class Settings(BaseSettings):
    """Typed application settings.

    Values are read from (in order of precedence): process environment
    variables, ``<repo>/.env``, then ``backend/.env``.
    """

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # -- Application --------------------------------------------------------
    app_name: str = "DocMind AI"
    app_version: str = "0.1.0"
    environment: Environment = "local"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    docs_enabled: bool = True
    graphql_path: str = "/graphql"

    # -- Security -----------------------------------------------------------
    secret_key: SecretStr = SecretStr(_DEFAULT_SECRET)
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 14
    password_min_length: int = 10
    max_login_attempts: int = 5
    login_lockout_minutes: int = 15

    # -- CORS ---------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    # -- Database -----------------------------------------------------------
    database_url: str = "postgresql+asyncpg://docmind:docmind@localhost:5432/docmind"
    db_echo: bool = False
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle_seconds: int = 1800

    # -- Redis / Celery -----------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"

    # -- Storage ------------------------------------------------------------
    storage_dir: Path = BACKEND_DIR / "storage"
    max_upload_mb: int = 50
    allowed_upload_types: Annotated[list[str], NoDecode] = ["application/pdf"]
    max_pages_per_document: int = 2000

    # -- Ingestion ----------------------------------------------------------
    # When true, PDF extraction runs inline instead of through Celery. Useful
    # for local development and the test suite where no broker is available.
    ingestion_eager: bool = False

    # -- Vector store -------------------------------------------------------
    vector_store_backend: VectorStoreBackend = "chroma"
    chroma_host: str = "localhost"
    chroma_port: int = 8001
    chroma_ssl: bool = False
    vector_collection_prefix: str = "docmind"

    # -- AI providers (consumed from Phase 4/5 onwards) ---------------------
    llm_provider: LLMProvider = "openai"
    openai_api_key: SecretStr | None = None
    openai_base_url: str | None = None
    azure_openai_endpoint: str | None = None
    azure_openai_deployment: str | None = None
    azure_openai_api_version: str = "2024-10-21"
    ollama_base_url: str = "http://localhost:11434"
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.1
    llm_request_timeout_seconds: int = 60
    chat_max_output_tokens: int = 1024

    embedding_provider: EmbeddingProvider = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    embedding_batch_size: int = 64
    embedding_timeout_seconds: int = 30

    # -- RAG ----------------------------------------------------------------
    chunk_size: int = 900
    chunk_overlap: int = 150
    retrieval_top_k: int = 6
    retrieval_min_score: float = 0.2
    max_context_tokens: int = 6000
    max_history_messages: int = 8

    # -- Rate limiting ------------------------------------------------------
    rate_limit_enabled: bool = True
    auth_rate_limit_per_minute: int = 10
    api_rate_limit_per_minute: int = 120
    chat_rate_limit_per_minute: int = 30

    # -- Derived helpers ----------------------------------------------------
    @field_validator("cors_origins", "allowed_upload_types", mode="before")
    @classmethod
    def _split_comma_separated(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("secret_key")
    @classmethod
    def _validate_secret_strength(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long")
        return value

    @model_validator(mode="after")
    def _finalize(self) -> Settings:
        if self.environment == "production":
            if self.debug:
                raise ValueError("DEBUG must be disabled in production")
            if self.secret_key.get_secret_value() == _DEFAULT_SECRET:
                raise ValueError("SECRET_KEY must be set explicitly in production")
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        if not 0.0 <= self.retrieval_min_score <= 1.0:
            raise ValueError("RETRIEVAL_MIN_SCORE must be between 0.0 and 1.0")
        if self.embedding_dimensions <= 0:
            raise ValueError("EMBEDDING_DIMENSIONS must be positive")
        if self.embedding_batch_size <= 0:
            raise ValueError("EMBEDDING_BATCH_SIZE must be positive")
        if self.chat_max_output_tokens <= 0:
            raise ValueError("CHAT_MAX_OUTPUT_TOKENS must be positive")
        if self.retrieval_top_k <= 0:
            raise ValueError("RETRIEVAL_TOP_K must be positive")
        if self.max_context_tokens <= 0:
            raise ValueError("MAX_CONTEXT_TOKENS must be positive")
        if self.max_history_messages < 0:
            raise ValueError("MAX_HISTORY_MESSAGES must not be negative")
        if not 0.0 <= self.llm_temperature <= 2.0:
            raise ValueError("LLM_TEMPERATURE must be between 0.0 and 2.0")
        if self.llm_request_timeout_seconds <= 0:
            raise ValueError("LLM_REQUEST_TIMEOUT_SECONDS must be positive")
        if (
            min(
                self.auth_rate_limit_per_minute,
                self.api_rate_limit_per_minute,
                self.chat_rate_limit_per_minute,
            )
            <= 0
        ):
            raise ValueError("Rate limits must be positive")
        if not self.vector_collection_name.replace("_", "").isalnum():
            raise ValueError("VECTOR_COLLECTION_PREFIX must be alphanumeric or underscores")
        if len(self.vector_collection_name) > 63:
            raise ValueError("VECTOR_COLLECTION_PREFIX is too long for a collection name")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def upload_dir(self) -> Path:
        return self.storage_dir / "documents"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def vector_collection_name(self) -> str:
        return f"{self.vector_collection_prefix}_chunks"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()
