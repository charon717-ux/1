from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_settings_use_safe_local_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.environment == "development"
    assert settings.llm_provider == "fake"
    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.cors_allow_credentials is True
    assert "change-me" not in settings.database_url


def test_settings_reject_wildcard_cors_with_credentials() -> None:
    with pytest.raises(ValidationError, match="wildcard"):
        Settings(_env_file=None, cors_origins=["*"], cors_allow_credentials=True)


def test_real_providers_require_explicit_secrets_and_fixed_semantic_dimensions() -> None:
    with pytest.raises(ValidationError, match="llm_api"):
        Settings(_env_file=None, llm_provider="openai_compatible")

    with pytest.raises(ValidationError, match="embedding_dimensions"):
        Settings(
            _env_file=None,
            embedding_provider="openai_compatible",
            embedding_api_base="https://models.example/v1",
            embedding_api_key="secret",
            embedding_dimensions=16,
        )

    settings = Settings(
        _env_file=None,
        llm_provider="openai_compatible",
        llm_model="example-chat",
        llm_api_base="https://models.example/v1",
        llm_api_key="secret",
        embedding_provider="openai_compatible",
        embedding_model="example-embedding",
        embedding_api_base="https://models.example/v1",
        embedding_api_key="secret",
        embedding_dimensions=1024,
        reranker_provider="openai_compatible",
        reranker_api_base="https://models.example/v1",
        reranker_api_key="secret",
        reranker_model="example-reranker",
    )

    assert settings.embedding_dimensions == 1024
    assert "secret" not in repr(settings)

    with pytest.raises(ValidationError, match="legacy_hash_v1"):
        Settings(_env_file=None, embedding_dimensions=32)
    with pytest.raises(ValidationError, match="real model"):
        Settings(
            _env_file=None,
            llm_provider="openai_compatible",
            llm_api_base="https://models.example/v1",
            llm_api_key="secret",
        )
    with pytest.raises(ValidationError, match="real model"):
        Settings(
            _env_file=None,
            llm_provider="openai_compatible",
            llm_model="   ",
            llm_api_base="https://models.example/v1",
            llm_api_key="secret",
        )
    with pytest.raises(ValidationError, match="real model"):
        Settings(
            _env_file=None,
            embedding_provider="openai_compatible",
            embedding_model="   ",
            embedding_api_base="https://models.example/v1",
            embedding_api_key="secret",
            embedding_dimensions=1024,
        )
    with pytest.raises(ValidationError, match="reranker_model"):
        Settings(
            _env_file=None,
            reranker_provider="openai_compatible",
            reranker_api_base="https://models.example/v1",
            reranker_api_key="secret",
            reranker_model="   ",
        )
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(
            _env_file=None,
            llm_provider="openai_compatible",
            llm_model="example-chat",
            llm_api_base="http://models.example/v1",
            llm_api_key="secret",
        )
