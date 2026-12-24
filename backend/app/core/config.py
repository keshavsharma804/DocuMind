from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    postgres_host: str = "127.0.0.1"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_user: str = Field(min_length=1)
    postgres_password: SecretStr = Field(min_length=1)
    redis_host: str = "127.0.0.1"
    redis_port: int = Field(default=6379, ge=1, le=65535)
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    ingestion_max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=1)
    ingestion_max_url_bytes: int = Field(default=2 * 1024 * 1024, ge=1)
    ingestion_max_archive_entries: int = Field(default=200, ge=1)
    ingestion_max_archive_uncompressed_bytes: int = Field(default=100 * 1024 * 1024, ge=1)
    ingestion_max_archive_depth: int = Field(default=2, ge=0)
    ingestion_max_spreadsheet_rows: int = Field(default=5000, ge=1)
    ingestion_max_url_redirects: int = Field(default=3, ge=0)
    ingestion_max_text_chars: int = Field(default=2_000_000, ge=1)
    ingestion_max_transcript_chars: int = Field(default=2_000_000, ge=1)
    ingestion_extraction_timeout_seconds: float = Field(default=30.0, gt=0, le=600)
    ingestion_url_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    planning_provider: Literal["auto", "heuristic", "gemini", "groq"] = "auto"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    planning_max_sources: int = Field(default=5, ge=1, le=20)
    planning_max_blocks_per_source: int = Field(default=12, ge=1, le=50)
    planning_max_block_chars: int = Field(default=800, ge=40, le=10_000)
    planning_max_context_chars: int = Field(default=12_000, ge=200, le=100_000)
    planning_max_tokens: int = Field(default=4096, ge=128, le=32_768)
    planning_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    planning_max_retries: int = Field(default=2, ge=0, le=5)
    planning_retry_backoff_seconds: float = Field(default=0.25, ge=0, le=10)
    generation_provider: Literal["auto", "heuristic", "gemini", "groq"] = "auto"
    generation_model: str | None = Field(default=None, max_length=120)
    generation_max_tokens: int = Field(default=3072, ge=128, le=32_768)
    generation_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    generation_max_retries: int = Field(default=2, ge=0, le=5)
    generation_retry_backoff_seconds: float = Field(default=0.25, ge=0, le=10)
    generation_max_knowledge_batches: int = Field(default=60, ge=1, le=500)
    generation_max_blocks_per_batch: int = Field(default=12, ge=1, le=100)
    generation_max_batch_chars: int = Field(default=6000, ge=200, le=100_000)
    generation_max_knowledge_items: int = Field(default=500, ge=1, le=5000)
    generation_max_section_items: int = Field(default=16, ge=1, le=100)
    generation_max_section_context_chars: int = Field(default=8000, ge=200, le=100_000)
    generation_section_max_attempts: int = Field(default=2, ge=1, le=5)
    generation_max_total_tokens: int = Field(default=200_000, ge=128, le=5_000_000)
    generation_max_cost_usd: float | None = Field(default=None, ge=0, le=10_000)
    gemini_input_cost_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    gemini_output_cost_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    groq_input_cost_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    groq_output_cost_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    embedding_provider: Literal["auto", "hash", "gemini"] = "auto"
    embedding_model: str = Field(default="gemini-embedding-001", min_length=1, max_length=120)
    embedding_dimensions: int = Field(default=768, ge=8, le=3072)
    embedding_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    embedding_max_retries: int = Field(default=2, ge=0, le=5)
    embedding_retry_backoff_seconds: float = Field(default=0.25, ge=0, le=10)
    embedding_max_batch_size: int = Field(default=64, ge=1, le=100)
    retrieval_child_target_tokens: int = Field(default=500, ge=50, le=2000)
    retrieval_parent_target_tokens: int = Field(default=1500, ge=150, le=6000)
    retrieval_overlap_ratio: float = Field(default=0.12, ge=0.0, le=0.35)
    retrieval_min_chunk_tokens: int = Field(default=20, ge=1, le=500)
    retrieval_rrf_k: int = Field(default=60, ge=1, le=200)
    retrieval_rerank_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    retrieval_default_mode: Literal[
        "auto",
        "lexical",
        "dense",
        "sparse",
        "hybrid",
        "hybrid_rerank",
        "hybrid_corrective",
    ] = "auto"
    session_ttl_hours: int = Field(default=24 * 7, ge=1, le=24 * 90)
    session_cookie_name: str = Field(default="dm_session", min_length=1, max_length=64)
    csrf_cookie_name: str = Field(default="dm_csrf", min_length=1, max_length=64)
    csrf_header_name: str = Field(default="X-CSRF-Token", min_length=1, max_length=64)
    cookie_secure: bool | None = None
    auth_rate_limit_per_minute: int = Field(default=30, ge=1, le=1000)
    general_api_rate_limit_per_minute: int = Field(default=120, ge=1, le=10000)
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None
    celery_task_soft_time_limit_seconds: int = Field(default=120, ge=10, le=3600)
    celery_task_time_limit_seconds: int = Field(default=180, ge=20, le=7200)
    celery_worker_concurrency: int = Field(default=2, ge=1, le=16)
    job_stale_timeout_seconds: int = Field(default=300, ge=10, le=86400)
    job_reconcile_interval_seconds: int = Field(default=60, ge=10, le=3600)
    job_default_max_attempts: int = Field(default=3, ge=1, le=10)
    exports_storage_dir: str = Field(default="")
    exports_ttl_hours: int = Field(default=72, ge=1, le=24 * 90)
    exports_cleanup_interval_seconds: int = Field(default=3600, ge=60, le=86400)

    # Optional Phase 10D vision inference settings (image analysis of extracted frames).
    # No new provider SDKs are required; adapters use the existing httpx client.
    vision_primary_provider: Literal["auto", "gemini", "groq", "none"] = "auto"
    vision_primary_model: str = "gemini-3.5-flash-lite"
    vision_fallback_provider: Literal["gemini", "groq", "none"] = "none"
    vision_fallback_model: str = "qwen-2.5-vl-32b"
    vision_timeout_seconds: float = Field(default=60.0, gt=0, le=300)
    vision_max_retries: int = Field(default=2, ge=0, le=5)
    vision_retry_backoff_seconds: float = Field(default=0.5, ge=0, le=10)
    vision_max_output_tokens: int = Field(default=1024, ge=128, le=8192)
    vision_max_requests_per_source: int = Field(default=12, ge=1, le=60)
    vision_max_image_size_bytes: int = Field(default=1_000_000, ge=10_000, le=10_000_000)
    vision_max_total_duration_seconds: float = Field(default=120.0, gt=0, le=900)
    vision_gemini_input_cost_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    vision_gemini_output_cost_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    vision_groq_input_cost_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)
    vision_groq_output_cost_usd_per_million: float | None = Field(default=None, ge=0, le=10_000)

    @property
    def redis_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/0"

    @property
    def effective_celery_broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def effective_celery_result_backend(self) -> str:
        return self.celery_result_backend or f"redis://{self.redis_host}:{self.redis_port}/1"

    @property
    def effective_cookie_secure(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment == "production"

    @field_validator("gemini_api_key", "groq_api_key", mode="before")
    @classmethod
    def empty_secret_to_none(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("generation_model", mode="before")
    @classmethod
    def blank_generation_model_to_none(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator(
        "generation_max_cost_usd",
        "gemini_input_cost_usd_per_million",
        "gemini_output_cost_usd_per_million",
        "groq_input_cost_usd_per_million",
        "groq_output_cost_usd_per_million",
        mode="before",
    )
    @classmethod
    def blank_optional_cost_to_none(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            return float(stripped)
        return value

    @property
    def database_url(self) -> URL:
        # URL.create safely handles punctuation in passwords without string interpolation.
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database="documind",
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
