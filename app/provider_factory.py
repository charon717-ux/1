from __future__ import annotations

from app.config import Settings
from app.interview.dialogue import (
    DeterministicInterviewDialogueModel,
    InterviewDialogueModel,
)
from app.interview.fake_model import DeterministicFakeInterviewModel, InterviewExtractionModel
from app.interview.llm_model import LLMInterviewDialogueModel, LLMInterviewExtractionModel
from app.llm.base import LLMClient
from app.llm.fake import FakeLLMClient
from app.llm.openai_compatible import OpenAICompatibleLLMClient
from app.retrieval.embedding import DeterministicHashEmbeddingProvider, EmbeddingProvider
from app.retrieval.openai_compatible import OpenAICompatibleEmbeddingProvider
from app.retrieval.reranking import OpenAICompatibleReranker, Reranker


def build_interview_model(settings: Settings) -> InterviewExtractionModel:
    if settings.llm_provider == "fake":
        return DeterministicFakeInterviewModel()
    return LLMInterviewExtractionModel(_build_llm_client(settings))


def build_interview_dialogue_model(settings: Settings) -> InterviewDialogueModel:
    if settings.llm_provider == "fake":
        return DeterministicInterviewDialogueModel()
    return LLMInterviewDialogueModel(_build_llm_client(settings))


def build_semantic_llm_client(settings: Settings) -> LLMClient:
    """LLM client for the hybrid semantic conflict agent.

    Authorization (``allow_live_semantic_analysis``) is checked by the caller
    *before* this factory runs — this function never decides policy, it only
    builds the client matching ``llm_provider``.
    """

    if settings.llm_provider == "fake":
        return FakeLLMClient()
    return _build_llm_client(settings)


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if settings.embedding_provider == "fake":
        return DeterministicHashEmbeddingProvider(
            dimensions=settings.embedding_dimensions,
            model_name=settings.embedding_model,
        )
    return OpenAICompatibleEmbeddingProvider(
        api_base=_required(settings.embedding_api_base),
        api_key=_secret(settings.embedding_api_key),
        model_name=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        timeout_seconds=settings.provider_timeout_seconds,
        max_retries=settings.provider_max_retries,
        batch_size=settings.embedding_batch_size,
    )


def build_reranker(settings: Settings) -> Reranker | None:
    if settings.reranker_provider == "none":
        return None
    return OpenAICompatibleReranker(
        api_base=_required(settings.reranker_api_base),
        api_key=_secret(settings.reranker_api_key),
        model_name=_required(settings.reranker_model),
        timeout_seconds=settings.provider_timeout_seconds,
        max_retries=settings.provider_max_retries,
    )


def _required(value: str | None) -> str:
    if value is None:
        raise ValueError("Required provider configuration is missing")
    return value


def _build_llm_client(settings: Settings) -> OpenAICompatibleLLMClient:
    return OpenAICompatibleLLMClient(
        api_base=_required(settings.llm_api_base),
        api_key=_secret(settings.llm_api_key),
        model_name=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        thinking_mode=settings.llm_thinking,
    )


def _secret(value: object) -> str:
    get_secret_value = getattr(value, "get_secret_value", None)
    if get_secret_value is None:
        raise ValueError("Required provider secret is missing")
    return str(get_secret_value())
