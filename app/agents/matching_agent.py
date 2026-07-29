from __future__ import annotations

from typing import Protocol

from app.repositories.capabilities import CapabilityRepository
from app.schemas.agents import (
    AgentRunCreate,
    CapabilityMatch,
    CapabilityMatchWeights,
    MatchingAgentOutput,
    PocDraft,
    RequirementAgentOutput,
)
from app.schemas.domain import CapabilityProfile, EvidenceReference, RequirementDraft
from app.schemas.retrieval import RetrievalQuery
from app.services.knowledge import KnowledgeRetrievalService


class MatchingAgent(Protocol):
    agent_name: str
    tool_names: tuple[str, ...]

    async def run(
        self,
        requirement: RequirementDraft,
        analysis: RequirementAgentOutput,
        request: AgentRunCreate,
    ) -> MatchingAgentOutput: ...


class CapabilityMatcher:
    agent_name = "regional_capability_matching_agent"
    tool_names: tuple[str, ...] = (
        "search_knowledge",
        "search_public_cases",
        "search_capabilities",
        "get_document_metadata",
        "build_evidence_reference",
    )

    def __init__(
        self,
        *,
        weights: CapabilityMatchWeights | None = None,
        global_region_ids: list[str] | None = None,
    ) -> None:
        self._weights = weights or CapabilityMatchWeights()
        self._global_region_ids = frozenset(global_region_ids or ["national"])

    def score(
        self,
        *,
        requirement: RequirementDraft,
        analysis: RequirementAgentOutput,
        profile: CapabilityProfile,
    ) -> CapabilityMatch:
        matched: list[str] = []
        uncovered: list[str] = []
        scenario_score = float(requirement.scenario_type.value in profile.supported_scenarios)
        if scenario_score:
            matched.append("scenario_type")
        else:
            uncovered.append("scenario_type")

        region_score = float(
            requirement.jurisdiction_id.value in profile.supported_regions
            or bool(self._global_region_ids.intersection(profile.supported_regions))
        )
        if region_score:
            matched.append("jurisdiction_id")
        else:
            uncovered.append("jurisdiction_id")

        capability_values = set(
            profile.equipment_capabilities
            + profile.data_capabilities
            + profile.platform_capabilities
            + profile.operation_capabilities
        )
        for field in analysis.required_capabilities:
            (matched if field in capability_values else uncovered).append(field)
        for field in analysis.required_data:
            (matched if field in capability_values else uncovered).append(field)
        for field in analysis.required_integrations:
            (matched if field in capability_values else uncovered).append(field)

        capability_score = _coverage(analysis.required_capabilities, capability_values)
        integration_requirements = analysis.required_data + analysis.required_integrations
        integration_score = _coverage(integration_requirements, capability_values)
        case_score = float(bool(profile.public_cases))
        evidence_score = float(bool(profile.evidence_refs))
        conflicts = list(profile.constraints)
        conflict_penalty = min(1.0, len(conflicts) / 3)
        components = {
            "scenario": scenario_score,
            "region": region_score,
            "capability": capability_score,
            "case": case_score,
            "evidence": evidence_score,
            "integration": integration_score,
            "conflict_penalty": conflict_penalty,
        }
        confidence = (
            self._weights.scenario * scenario_score
            + self._weights.region * region_score
            + self._weights.capability * capability_score
            + self._weights.case * case_score
            + self._weights.evidence * evidence_score
            + self._weights.integration * integration_score
            - self._weights.conflict_penalty * conflict_penalty
        )
        confidence = max(0.0, min(confidence, 1.0))
        requires_manual = bool(
            profile.is_synthetic or uncovered or conflicts or not profile.evidence_refs
        )
        return CapabilityMatch(
            capability_id=profile.id,
            provider_alias=profile.provider_alias,
            matched_fields=list(dict.fromkeys(matched)),
            uncovered_fields=list(dict.fromkeys(uncovered)),
            conflicts=conflicts,
            evidence=profile.evidence_refs,
            score_components=components,
            match_confidence=confidence,
            requires_manual_verification=requires_manual,
            explanation=(
                "Score combines scenario, region, capability, case, integration, evidence, "
                "and constraint checks; it is an auxiliary engineering comparison only."
            ),
        )


class RegionalCapabilityMatchingAgent:
    agent_name = CapabilityMatcher.agent_name
    tool_names: tuple[str, ...] = CapabilityMatcher.tool_names

    def __init__(
        self,
        *,
        capability_repository: CapabilityRepository,
        matcher: CapabilityMatcher | None = None,
        knowledge_service: KnowledgeRetrievalService | None = None,
    ) -> None:
        self._capability_repository = capability_repository
        self._matcher = matcher or CapabilityMatcher()
        self._knowledge_service = knowledge_service

    async def run(
        self,
        requirement: RequirementDraft,
        analysis: RequirementAgentOutput,
        request: AgentRunCreate,
    ) -> MatchingAgentOutput:
        profiles = await self._capability_repository.list_all()
        matches = [
            self._matcher.score(requirement=requirement, analysis=analysis, profile=profile)
            for profile in profiles
        ]
        matches.sort(key=lambda item: (-item.match_confidence, item.provider_alias))
        retrieval_evidence: list[EvidenceReference] = []
        if self._knowledge_service is not None:
            query_text = " ".join(
                [
                    requirement.scenario_type.value,
                    *analysis.required_capabilities,
                    *analysis.required_data,
                    *analysis.required_integrations,
                ]
            )
            response = await self._knowledge_service.search(
                RetrievalQuery(
                    query=query_text,
                    jurisdiction_id=requirement.jurisdiction_id.value,
                    department_id=requirement.department_alias.value,
                    scenario_type=requirement.scenario_type.value,
                    as_of=request.as_of,
                    allowed_classifications=request.allowed_classifications,
                    permission_tags=request.permission_tags,
                    limit=5,
                )
            )
            retrieval_evidence = [hit.evidence for hit in response.results]

        evidence_refs = _unique_evidence(
            retrieval_evidence + [item for match in matches for item in match.evidence]
        )
        poc = _build_poc(requirement, analysis, matches, evidence_refs)
        return MatchingAgentOutput(
            capability_matches=matches,
            evidence_refs=evidence_refs,
            poc_draft=poc,
            needs_authoritative_confirmation=(
                not evidence_refs or any(match.requires_manual_verification for match in matches)
            ),
        )


def _coverage(required: list[str], available: set[str]) -> float:
    if not required:
        return 1.0
    return sum(field in available for field in required) / len(required)


def _unique_evidence(items: list[EvidenceReference]) -> list[EvidenceReference]:
    unique: dict[tuple[object, str], EvidenceReference] = {}
    for item in items:
        unique[(item.document_id, item.chunk_id)] = item
    return list(unique.values())


def _build_poc(
    requirement: RequirementDraft,
    analysis: RequirementAgentOutput,
    matches: list[CapabilityMatch],
    evidence_refs: list[EvidenceReference],
) -> PocDraft:
    manual_items = [
        f"人工核验候选能力：{match.provider_alias}"
        for match in matches
        if match.requires_manual_verification
    ]
    manual_items.append("所有能力匹配仅用于辅助比较，不构成采购或资质认定结论")
    return PocDraft(
        scenario_background=requirement.title.value,
        business_problem=requirement.business_problem.value,
        goals=[item.value for item in requirement.objectives],
        non_goals=["不执行真实飞行审批、空域判断、飞控或自动采购决策"],
        users_and_stakeholders=[item.value for item in requirement.stakeholders],
        required_data=analysis.required_data,
        required_capabilities=analysis.required_capabilities,
        business_process=["准备公开或合成数据", "执行限定范围验证", "人工复核输出"],
        integration_points=analysis.required_integrations,
        validation_plan=(
            "使用公开或合成数据在人工确认的限定范围内进行离线流程验证，不据此推断真实飞行可实施性。"
        ),
        observable_metrics=["流程完成率（待建立基线）", "结果人工复核通过率（待评测）"],
        risks_and_dependencies=[item.value for item in requirement.constraints],
        assumptions=[item.value for item in requirement.assumptions],
        missing_information=requirement.missing_information,
        evidence_refs=evidence_refs,
        capability_candidates=[match.provider_alias for match in matches],
        human_confirmation_items=manual_items,
    )
