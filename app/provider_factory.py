from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.services.answer_context_builder import AnswerContextBuilder
    from app.services.grounded_answer_verbalizer import GroundedAnswerVerbalizer

from app.agents.conversation_planner import (
    ConversationPlanner,
    DeterministicConversationPlanner,
    LLMConversationPlanner,
)
from app.agents.fact_extractor import (
    DeterministicFakeFactExtractor,
    FactExtractionModel,
    LLMFactExtractor,
)
from app.config import Settings
from app.domain.input_segmentation import DeterministicInputSegmenter, InputSegmenter
from app.interview.deterministic_fallback import DeterministicParameterInterviewModel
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
        inner: InterviewExtractionModel = DeterministicFakeInterviewModel()
    else:
        inner = LLMInterviewExtractionModel(_build_llm_client(settings))
    # Clear-format parameters (HH:MM-HH:MM, N米以下, N-M米) are backfilled
    # deterministically; the inner model only supplements fuzzy semantics.
    return DeterministicParameterInterviewModel(inner)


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


def build_conversation_planner(settings: Settings) -> ConversationPlanner:
    if settings.llm_provider == "fake" or not settings.allow_live_semantic_analysis:
        return DeterministicConversationPlanner()
    return LLMConversationPlanner(_build_llm_client(settings))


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


def build_segmenter(settings: Settings) -> InputSegmenter:
    """Build the deterministic input segmenter.

    Segmentation is always deterministic — no LLM is needed for finding
    structural boundaries in user input.
    """
    return DeterministicInputSegmenter()


def build_fact_extractor(settings: Settings) -> FactExtractionModel:
    """Build the atomic fact extractor.

    In fake mode, returns a regex/keyword-based deterministic extractor.
    In live mode, returns an LLM-based extractor with strict Pydantic validation.
    """
    if settings.llm_provider == "fake":
        return DeterministicFakeFactExtractor()
    return LLMFactExtractor(_build_llm_client(settings))


def build_answer_verbalizer(settings: Settings) -> GroundedAnswerVerbalizer | None:
    """Build the grounded answer verbalizer (F2.8.1) if a real LLM is available.

    Returns None in fake mode — the ConversationAgentService will fall back
    to the deterministic ``AnalysisResponseGenerator``.
    """
    from app.services.grounded_answer_verbalizer import GroundedAnswerVerbalizer

    if settings.llm_provider == "fake" or not settings.allow_live_semantic_analysis:
        return None

    return GroundedAnswerVerbalizer(
        client=_build_llm_client(settings),
    )


def build_answer_context_builder(settings: Settings) -> AnswerContextBuilder:
    """Build the AnswerContext builder (F2.8.1).

    Always returns a builder — the verbalizer may be absent (fake mode) but
    the builder is pure deterministic logic with no provider dependency.
    """
    from app.services.answer_context_builder import AnswerContextBuilder

    return AnswerContextBuilder()
