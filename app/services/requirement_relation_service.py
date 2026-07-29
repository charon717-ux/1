"""Deterministic cross-department requirement relation analysis service.

Loads requirement drafts, normalizes them through the deterministic adapter,
runs the rule engine, and assembles an explainable analysis response. No LLM
is involved anywhere in this path; identical inputs produce identical output
(except ``analyzed_at``).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import UUID

from app.domain.conflict_rules import (
    ENGINE_VERSION,
    DeterministicConflictEngine,
    build_default_engine,
    deferred_checks,
)
from app.domain.dependency_graph import build_dependency_graph
from app.domain.requirement_adapter import normalize_requirement_drafts
from app.repositories.requirements import RequirementRepository
from app.schemas.domain import RequirementDraft
from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.requirement_relations import (
    ConflictAnalysisRequest,
    ConflictAnalysisResponse,
    ConflictAnalysisSummary,
    DeferredCheck,
    RelationType,
    RequirementIssue,
    RequirementRelation,
)

_CONFLICT_RELATION_TYPES = frozenset(
    {
        RelationType.SPATIAL_CONFLICT,
        RelationType.TEMPORAL_CONFLICT,
        RelationType.RESOURCE_CONFLICT,
        RelationType.RESPONSIBILITY_CONFLICT,
        RelationType.POLICY_CONFLICT,
    }
)


class RequirementRelationError(ValueError):
    def __init__(self, *, code: str, message: str, status_code: int) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class RequirementRelationService:
    def __init__(
        self,
        requirement_repository: RequirementRepository,
        engine: DeterministicConflictEngine | None = None,
        deferred: list[DeferredCheck] | None = None,
    ) -> None:
        self._repository = requirement_repository
        self._engine = engine or build_default_engine()
        self._deferred = deferred if deferred is not None else deferred_checks()

    async def load_normalized(
        self, requirement_ids: list[str], *, minimum: int = 2
    ) -> list[NormalizedRequirement]:
        """Load and normalize requirements (shared with the phase-3 workflow).

        Reuses the exact validation and error codes of :meth:`analyze`.
        ``minimum`` is additive for the hybrid API's single-requirement
        completeness-only path; the default (2) keeps phase-2 semantics.
        """

        requirement_uuids = self._parse_requirement_ids(requirement_ids, minimum=minimum)
        drafts = await self._load_drafts(requirement_uuids)
        return normalize_requirement_drafts(drafts)

    async def analyze(self, request: ConflictAnalysisRequest) -> ConflictAnalysisResponse:
        requirement_uuids = self._parse_requirement_ids(request.requirement_ids)
        drafts = await self._load_drafts(requirement_uuids)

        normalized = normalize_requirement_drafts(drafts)
        relations, issues = self._engine.analyze(normalized)
        if not request.include_information_gaps:
            issues = [
                issue for issue in issues if issue.relation_type is not RelationType.INFORMATION_GAP
            ]

        node_ids = [item.requirement_id for item in normalized]
        dependency_graph = build_dependency_graph(node_ids, relations)

        return ConflictAnalysisResponse(
            analysis_id=self._analysis_id(node_ids),
            analyzed_at=datetime.now(UTC),
            engine_version=ENGINE_VERSION,
            requirement_count=len(normalized),
            normalized_requirements=normalized,
            relations=relations,
            issues=issues,
            dependency_graph=dependency_graph,
            summary=self._summarize(relations, issues),
            deferred_checks=list(self._deferred),
        )

    @staticmethod
    def _parse_requirement_ids(raw_ids: list[str], *, minimum: int = 2) -> list[UUID]:
        unique_ids: list[str] = sorted(set(raw_ids))
        if len(unique_ids) < minimum:
            raise RequirementRelationError(
                code="RELATION_ANALYSIS_NEEDS_TWO_REQUIREMENTS",
                message="跨部门关系分析至少需要两条互不相同的需求。",
                status_code=400,
            )
        parsed: list[UUID] = []
        for raw in unique_ids:
            try:
                parsed.append(UUID(raw))
            except ValueError as exc:
                raise RequirementRelationError(
                    code="RELATION_ANALYSIS_INVALID_REQUIREMENT_ID",
                    message=f"需求标识格式无效：{raw}",
                    status_code=400,
                ) from exc
        return parsed

    async def _load_drafts(self, requirement_ids: list[UUID]) -> list[RequirementDraft]:
        drafts: list[RequirementDraft] = []
        missing: list[str] = []
        for requirement_id in requirement_ids:
            draft = await self._repository.get(requirement_id)
            if draft is None:
                missing.append(str(requirement_id))
            else:
                drafts.append(draft)
        if missing:
            raise RequirementRelationError(
                code="RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND",
                message=f"以下需求不存在：{', '.join(missing)}",
                status_code=404,
            )
        return drafts

    @staticmethod
    def _analysis_id(node_ids: list[str]) -> str:
        payload = "|".join([ENGINE_VERSION, *sorted(node_ids)])
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        return f"ana-{digest}"

    @staticmethod
    def _summarize(
        relations: list[RequirementRelation],
        issues: list[RequirementIssue],
    ) -> ConflictAnalysisSummary:
        return summarize_relations(relations, issues)


def summarize_relations(
    relations: list[RequirementRelation],
    issues: list[RequirementIssue],
) -> ConflictAnalysisSummary:
    """Deterministic summary over relations/issues (shared with phase 3)."""

    relations_by_type: dict[str, int] = {}
    for relation in relations:
        key = relation.relation_type.value
        relations_by_type[key] = relations_by_type.get(key, 0) + 1

    conflict_count = sum(
        1 for relation in relations if relation.relation_type in _CONFLICT_RELATION_TYPES
    )
    issue_conflicts = sum(1 for issue in issues if issue.relation_type in _CONFLICT_RELATION_TYPES)
    policy_conflict_count = sum(
        1 for relation in relations if relation.relation_type is RelationType.POLICY_CONFLICT
    ) + sum(1 for issue in issues if issue.relation_type is RelationType.POLICY_CONFLICT)
    human_review_count = sum(1 for relation in relations if relation.requires_human_review) + sum(
        1 for issue in issues if issue.requires_human_review
    )

    return ConflictAnalysisSummary(
        conflict_count=conflict_count + issue_conflicts,
        duplicate_count=relations_by_type.get(RelationType.DUPLICATE.value, 0),
        dependency_count=relations_by_type.get(RelationType.DEPENDENCY.value, 0),
        information_gap_count=sum(
            1 for issue in issues if issue.relation_type is RelationType.INFORMATION_GAP
        ),
        policy_conflict_count=policy_conflict_count,
        human_review_count=human_review_count,
        relations_by_type=dict(sorted(relations_by_type.items())),
    )
