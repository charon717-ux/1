from __future__ import annotations

from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlparse

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-backed application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LARA_",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "low-altitude-requirement-agent"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite+aiosqlite:///./local-dev.db"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    cors_allow_credentials: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    llm_provider: Literal["fake", "openai_compatible"] = "fake"
    llm_model: str = "fake-deterministic-v1"
    llm_api_base: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_thinking: Literal["provider_default", "enabled", "disabled"] = "provider_default"
    # Hybrid semantic analysis over a *real* (paid) provider is opt-in only.
    # ``false`` (default) means the hybrid API refuses live semantic analysis
    # with a stable configuration error instead of silently falling back.
    allow_live_semantic_analysis: bool = False
    # Runtime web search over public .gov.cn sources (P2-6B). Off by default:
    # outbound HTTP to government sites is an external call and must be
    # explicitly enabled.
    allow_web_search: bool = False
    web_search_timeout_seconds: float = Field(default=30.0, gt=0.0, le=60.0)
    web_search_max_bytes: int = Field(default=5 * 1024 * 1024, ge=1, le=20 * 1024 * 1024)
    embedding_provider: Literal["fake", "openai_compatible"] = "fake"
    embedding_model: str = "fake-hash-embedding-v1"
    embedding_dimensions: int = Field(default=16, ge=4, le=4_096)
    embedding_api_base: str | None = None
    embedding_api_key: SecretStr | None = None
    embedding_batch_size: int = Field(default=32, ge=1, le=128)
    reranker_provider: Literal["none", "openai_compatible"] = "none"
    reranker_model: str | None = None
    reranker_api_base: str | None = None
    reranker_api_key: SecretStr | None = None
    reranker_candidate_limit: int = Field(default=20, ge=1, le=100)
    provider_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    provider_max_retries: int = Field(default=1, ge=0, le=3)
    allow_insecure_local_provider_http: bool = False
    global_jurisdiction_ids: list[str] = Field(default_factory=lambda: ["national"])
    general_scenario_types: list[str] = Field(default_factory=lambda: ["general"])
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    max_archive_entries: int = Field(default=2_000, ge=1)
    max_archive_uncompressed_bytes: int = Field(default=50 * 1024 * 1024, ge=1)
    max_archive_compression_ratio: float = Field(default=100.0, gt=1.0)
    agent_node_timeout_seconds: float = Field(default=5.0, gt=0.0, le=60.0)
    agent_max_node_retries: int = Field(default=1, ge=0, le=3)
    agent_match_scenario_weight: float = Field(default=0.20, ge=0.0, le=1.0)
    agent_match_region_weight: float = Field(default=0.15, ge=0.0, le=1.0)
    agent_match_capability_weight: float = Field(default=0.25, ge=0.0, le=1.0)
    agent_match_case_weight: float = Field(default=0.10, ge=0.0, le=1.0)
    agent_match_evidence_weight: float = Field(default=0.15, ge=0.0, le=1.0)
    agent_match_integration_weight: float = Field(default=0.15, ge=0.0, le=1.0)
    agent_match_conflict_penalty: float = Field(default=0.15, ge=0.0, le=1.0)
    evaluation_dataset_path: str = "data/eval/golden_requirements_v1.json"
    evaluation_baseline_report_path: str = "data/eval/results/evaluation-v1.json"
    evaluation_artifact_directory: str = "artifacts/evaluation"

    @model_validator(mode="after")
    def validate_cors_credentials(self) -> Self:
        if self.cors_allow_credentials and "*" in self.cors_origins:
            msg = "CORS wildcard is not allowed when credentials are enabled"
            raise ValueError(msg)
        if self.llm_provider == "openai_compatible" and not (
            self.llm_api_base and self.llm_api_key
        ):
            raise ValueError("llm_api_base and llm_api_key are required for the real provider")
        if self.llm_provider == "openai_compatible":
            if not self.llm_model.strip() or self.llm_model.startswith("fake-"):
                raise ValueError("llm_model must name a real model for the real provider")
            self._validate_provider_base(self.llm_api_base)
        if self.embedding_provider == "openai_compatible":
            if not self.embedding_api_base or not self.embedding_api_key:
                raise ValueError(
                    "embedding_api_base and embedding_api_key are required for the real provider"
                )
            if self.embedding_dimensions != 1024:
                raise ValueError("embedding_dimensions must be 1024 for semantic_v2")
            if not self.embedding_model.strip() or self.embedding_model.startswith("fake-"):
                raise ValueError("embedding_model must name a real model for semantic_v2")
            self._validate_provider_base(self.embedding_api_base)
        elif self.embedding_dimensions != 16:
            raise ValueError("embedding_dimensions must be 16 for legacy_hash_v1")
        if self.reranker_provider == "openai_compatible" and not (
            self.reranker_api_base
            and self.reranker_api_key
            and self.reranker_model
            and self.reranker_model.strip()
        ):
            raise ValueError("reranker_api_base, reranker_api_key and reranker_model are required")
        if self.reranker_provider == "openai_compatible":
            self._validate_provider_base(self.reranker_api_base)
        return self

    def _validate_provider_base(self, value: str | None) -> None:
        parsed = urlparse(value or "")
        hostname = (parsed.hostname or "").casefold()
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("provider base URL must not contain credentials, query or fragment")
        if parsed.scheme == "https" and hostname:
            return
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        if not (
            self.environment == "development"
            and self.allow_insecure_local_provider_http
            and parsed.scheme == "http"
            and hostname in local_hosts
        ):
            raise ValueError("provider base URL must use HTTPS")


@lru_cache
def get_settings() -> Settings:
    return Settings()
