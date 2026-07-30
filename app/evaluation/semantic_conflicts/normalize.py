"""Build controlled, in-memory evaluation inputs from dataset cases.

The evaluation harness must feed *exact* normalized requirements into the real
components (deterministic engine, semantic gate, semantic agent, hybrid
workflow) so that expected answers are reproducible and not dependent on the
``RequirementDraft -> NormalizedRequirement`` adapter round-trip. To do that we:

* assign each friendly requirement id a stable UUID (``uuid5`` over
  ``eval|{case_id}|{req_id}``) — the workflow/engine parse ids as UUIDs;
* provide an :class:`EvalRequirementRelationService` that returns the controlled
  normalized requirements instead of hitting a database;
* provide a :class:`NoEvidenceReviewWorkflow` that routes around the final
  evidence-review node for the ``hybrid_without_evidence_review`` strategy.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import TYPE_CHECKING
from uuid import NAMESPACE_DNS, uuid5

from app.domain.conflict_rules import ENGINE_VERSION
from app.domain.dependency_graph import build_dependency_graph
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.requirement_analysis import (
    NormalizedRequirement,
    RequirementAction,
    ResourceClaim,
    ResourceUsageMode,
    SpatialScope,
    TimeWindow,
)
from app.schemas.requirement_relations import (
    ConflictAnalysisRequest,
    ConflictAnalysisResponse,
    RelationType,
)
from app.services.hybrid_conflict_workflow import (
    HybridConflictWorkflow,
    HybridWorkflowState,
)
from app.services.requirement_relation_service import (
    RequirementRelationError,
    RequirementRelationService,
)

if TYPE_CHECKING:
    from app.evaluation.semantic_conflicts.schemas import (
        SemanticEvaluationCase,
        SemanticEvaluationRequirement,
    )


def stable_requirement_uuid(*, case_id: str, req_id: str) -> str:
    """Deterministic UUID string for a (case, requirement) pair."""

    return str(uuid5(NAMESPACE_DNS, f"eval|{case_id}|{req_id}"))


def build_normalized_requirement(
    req: SemanticEvaluationRequirement, uuid_str: str
) -> NormalizedRequirement:
    """Translate a dataset requirement entry into a controlled NormalizedRequirement."""

    action = RequirementAction.UNKNOWN
    if req.action:
        try:
            action = RequirementAction(req.action)
        except ValueError:
            action = RequirementAction.UNKNOWN

    spatial_scope = None
    if req.region_codes:
        spatial_scope = SpatialScope(region_codes=frozenset(req.region_codes))

    time_window = None
    if req.time_window is not None:
        spec = req.time_window
        time_window = TimeWindow(
            start_date=date.fromisoformat(spec.start_date) if spec.start_date else None,
            end_date=date.fromisoformat(spec.end_date) if spec.end_date else None,
            start_time=time.fromisoformat(spec.start_time) if spec.start_time else None,
            end_time=time.fromisoformat(spec.end_time) if spec.end_time else None,
        )

    resources = [
        ResourceClaim(
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            usage_mode=ResourceUsageMode(r.usage_mode),
            purpose=r.purpose,
            amount=r.amount,
            unit=r.unit,
        )
        for r in req.resources
    ]

    return NormalizedRequirement(
        requirement_id=uuid_str,
        source_requirement_id=uuid_str,
        department=req.department,
        scenario_type=req.scenario_type,
        action=action,
        object_name=req.object_name,
        spatial_scope=spatial_scope,
        time_window=time_window,
        responsible_departments=frozenset({req.department}),
        exclusive_lead=req.exclusive_lead,
        claims_sole_approval=req.claims_sole_approval,
        requires_formal_outcome=req.requires_formal_outcome,
        collaborating_departments=frozenset(req.collaborating_departments),
        resources=resources,
        raw_text=req.raw_text,
    )


def build_case_inputs(
    case: SemanticEvaluationCase,
) -> tuple[list[NormalizedRequirement], dict[str, str]]:
    """Return (normalized requirements, friendly_id -> uuid_str mapping)."""

    normalized: list[NormalizedRequirement] = []
    mapping: dict[str, str] = {}
    for req in case.requirements:
        uuid_str = stable_requirement_uuid(case_id=case.case_id, req_id=req.id)
        mapping[req.id] = uuid_str
        normalized.append(build_normalized_requirement(req, uuid_str))
    return normalized, mapping


class EvalRequirementRelationService(RequirementRelationService):
    """A RequirementRelationService that serves in-memory, controlled requirements.

    It bypasses the database entirely: ``load_normalized`` returns the normalized
    requirements prepared by the evaluation harness. This keeps the deterministic
    engine / tools / workflow operating on exactly the inputs the dataset declares.
    """

    def __init__(self, normalized: list[NormalizedRequirement]) -> None:
        super().__init__(requirement_repository=InMemoryRequirementRepository())
        self._by_id = {nr.requirement_id: nr for nr in normalized}

    async def load_normalized(
        self, requirement_ids: list[str], *, minimum: int = 2
    ) -> list[NormalizedRequirement]:
        unique = sorted(set(requirement_ids))
        if not unique:
            raise RequirementRelationError(
                code="RELATION_ANALYSIS_NEEDS_TWO_REQUIREMENTS",
                message="evaluation case must contain at least one requirement",
                status_code=400,
            )
        missing = [rid for rid in unique if rid not in self._by_id]
        if missing:
            raise RequirementRelationError(
                code="RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND",
                message=f"requirement(s) not found in evaluation set: {missing}",
                status_code=404,
            )
        return [self._by_id[rid] for rid in unique]

    async def analyze(self, request: ConflictAnalysisRequest) -> ConflictAnalysisResponse:
        """Run the real deterministic engine on the controlled requirements.

        Mirrors :meth:`RequirementRelationService.analyze` but sources the
        normalized requirements from the in-memory evaluation set instead of
        the draft repository (which would re-normalize free text and break
        reproducibility).
        """

        normalized = await self.load_normalized(list(request.requirement_ids))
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


class NoEvidenceReviewWorkflow(HybridConflictWorkflow):
    """Hybrid workflow variant that skips the final evidence-review node.

    The merge node normally routes to ``evidence_review``; this subclass flips
    the route to ``finalize`` so the strategy runs the deterministic kernel, the
    semantic gate/agent, real tool calls and merge, but omits the evidence
    review pass. The unreachable ``evidence_review`` node stays registered but is
    never executed.
    """

    async def _merge_relations(self, state: HybridWorkflowState) -> HybridWorkflowState:
        patch = dict(await super()._merge_relations(state))
        patch["route"] = "finalize"
        return patch  # type: ignore[return-value]
