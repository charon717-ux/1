from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.matching_agent import CapabilityMatcher, RegionalCapabilityMatchingAgent
from app.agents.review_agent import EvidenceSafetyReviewAgent
from app.config import Settings
from app.db.session import get_database, get_db_session
from app.evaluation.service import EvaluationService
from app.provider_factory import (
    build_answer_context_builder,
    build_answer_verbalizer,
    build_conversation_planner,
    build_embedding_provider,
    build_fact_extractor,
    build_interview_dialogue_model,
    build_interview_model,
    build_reranker,
    build_segmenter,
)
from app.repositories.agent_runs import SqlAlchemyAgentRunRepository
from app.repositories.capabilities import SqlAlchemyCapabilityRepository
from app.repositories.conversation_state import ConversationStateRepository
from app.repositories.documents import SqlAlchemyDocumentRepository
from app.repositories.interviews import SqlAlchemyInterviewRepository
from app.repositories.knowledge import SqlAlchemyKnowledgeRepository
from app.repositories.requirements import SqlAlchemyRequirementRepository
from app.schemas.agents import CapabilityMatchWeights
from app.security.uploads import UploadPolicy
from app.services.agent_workflow import AgentWorkflowService
from app.services.conversation_agent import ConversationAgentService, PolicySearchAdapter
from app.services.conversation_state_store import ConversationStateStore
from app.services.document_ingestion import DocumentIngestionService
from app.services.hybrid_conflict_analysis_service import HybridConflictAnalysisService
from app.services.interviews import InterviewService
from app.services.knowledge import KnowledgeRetrievalService
from app.services.readiness import DatabaseReadinessProbe, ReadinessProbe
from app.services.requirement_pipeline_service import RequirementPipelineService
from app.services.requirement_relation_service import RequirementRelationService
from app.services.web_search_service import WebSearchService
from app.tools.policy_evidence_tool import SearchPolicyEvidenceTool


def get_readiness_probe() -> ReadinessProbe:
    return DatabaseReadinessProbe(get_database())


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_evaluation_service(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> EvaluationService:
    return EvaluationService(
        dataset_path=Path(settings.evaluation_dataset_path),
        baseline_report_path=Path(settings.evaluation_baseline_report_path),
        artifact_directory=Path(settings.evaluation_artifact_directory),
    )


def get_document_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> DocumentIngestionService:
    return DocumentIngestionService(
        repository=SqlAlchemyDocumentRepository(session),
        upload_policy=UploadPolicy(
            max_bytes=settings.max_upload_bytes,
            max_archive_entries=settings.max_archive_entries,
            max_archive_uncompressed_bytes=settings.max_archive_uncompressed_bytes,
            max_compression_ratio=settings.max_archive_compression_ratio,
        ),
    )


def get_interview_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> InterviewService:
    return InterviewService(
        repository=SqlAlchemyInterviewRepository(session),
        document_repository=SqlAlchemyDocumentRepository(session),
        extraction_model=build_interview_model(settings),
        dialogue_model=build_interview_dialogue_model(settings),
    )


def get_knowledge_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> KnowledgeRetrievalService:
    return KnowledgeRetrievalService(
        repository=SqlAlchemyKnowledgeRepository(
            session,
            global_jurisdiction_ids=settings.global_jurisdiction_ids,
            general_scenario_types=settings.general_scenario_types,
        ),
        embedding_provider=build_embedding_provider(settings),
        reranker=build_reranker(settings),
        reranker_candidate_limit=settings.reranker_candidate_limit,
    )


def get_requirement_relation_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RequirementRelationService:
    return RequirementRelationService(
        requirement_repository=SqlAlchemyRequirementRepository(session),
    )


def get_web_search_service(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> WebSearchService:
    return WebSearchService(settings)


def get_hybrid_conflict_analysis_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    web_search: Annotated[WebSearchService, Depends(get_web_search_service)],
) -> HybridConflictAnalysisService:
    return HybridConflictAnalysisService(
        relation_service=RequirementRelationService(
            requirement_repository=SqlAlchemyRequirementRepository(session),
        ),
        settings=settings,
        knowledge_service=get_knowledge_service(session, settings),
        web_search_service=web_search,
    )


def get_requirement_pipeline_service(
    interview: Annotated[InterviewService, Depends(get_interview_service)],
    hybrid: Annotated[HybridConflictAnalysisService, Depends(get_hybrid_conflict_analysis_service)],
) -> RequirementPipelineService:
    return RequirementPipelineService(
        interview_service=interview,
        hybrid_service=hybrid,
    )


def get_conversation_state_store(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ConversationStateStore:
    return ConversationStateStore(ConversationStateRepository(session))


def get_conversation_agent_service(
    settings: Annotated[Settings, Depends(get_app_settings)],
    pipeline: Annotated[RequirementPipelineService, Depends(get_requirement_pipeline_service)],
    knowledge: Annotated[KnowledgeRetrievalService, Depends(get_knowledge_service)],
    web_search: Annotated[WebSearchService, Depends(get_web_search_service)],
    state_store: Annotated[ConversationStateStore, Depends(get_conversation_state_store)],
) -> ConversationAgentService:
    return ConversationAgentService(
        planner=build_conversation_planner(settings),
        pipeline_service=pipeline,
        policy_search=PolicySearchAdapter(SearchPolicyEvidenceTool(knowledge)),
        web_search=web_search,
        allow_web_search=settings.allow_web_search,
        enable_semantic_analysis=(
            settings.llm_provider == "openai_compatible" and settings.allow_live_semantic_analysis
        ),
        state_store=state_store,
        segmenter=build_segmenter(settings),
        fact_extractor=build_fact_extractor(settings),
        # F2.8.1: grounded answer generation
        answer_context_builder=build_answer_context_builder(settings),
        llm_verbalizer=build_answer_verbalizer(settings),
    )


def get_agent_workflow_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AgentWorkflowService:
    knowledge_service = get_knowledge_service(session, settings)
    weights = CapabilityMatchWeights(
        scenario=settings.agent_match_scenario_weight,
        region=settings.agent_match_region_weight,
        capability=settings.agent_match_capability_weight,
        case=settings.agent_match_case_weight,
        evidence=settings.agent_match_evidence_weight,
        integration=settings.agent_match_integration_weight,
        conflict_penalty=settings.agent_match_conflict_penalty,
    )
    capability_repository = SqlAlchemyCapabilityRepository(session)
    matching_agent = RegionalCapabilityMatchingAgent(
        capability_repository=capability_repository,
        matcher=CapabilityMatcher(
            weights=weights,
            global_region_ids=settings.global_jurisdiction_ids,
        ),
        knowledge_service=knowledge_service,
    )
    return AgentWorkflowService(
        requirement_repository=SqlAlchemyRequirementRepository(session),
        capability_repository=capability_repository,
        run_repository=SqlAlchemyAgentRunRepository(session),
        matching_agent=matching_agent,
        review_agent=EvidenceSafetyReviewAgent(
            global_jurisdiction_ids=settings.global_jurisdiction_ids
        ),
        node_timeout_seconds=settings.agent_node_timeout_seconds,
        max_node_retries=settings.agent_max_node_retries,
    )
