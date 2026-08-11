"""Schemas for the constrained semantic conflict analysis (phase 3).

These models describe the *output* of the :class:`SemanticConflictAgent`, the
*decisions* of the deterministic :class:`SemanticAnalysisGate`, the *records*
of real tool invocations, and the *response* of the hybrid analysis service.

Design rules (mirror phase 2 strictness):

* every model uses ``extra="forbid"``;
* the agent must never emit an approval conclusion;
* a ``potential_policy_conflict`` without any ``EvidenceReference`` is
  auto-downgraded to ``insufficient_information`` and marked abstained;
* an abstained decision can never carry a concrete asserted relation;
* coordination suggestions may only be bounded "draft" actions, never
  administrative approvals.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import Field, model_validator

from app.schemas.domain import EvidenceReference
from app.schemas.policy_evidence import (
    EvidenceReferenceV2,
)
from app.schemas.policy_evidence import (
    EvidenceReviewResult as PolicyEvidenceReviewResult,
)
from app.schemas.requirement_analysis import AnalysisModel


# --------------------------------------------------------------------------- #
# Agent relation vocabulary
# --------------------------------------------------------------------------- #
class SemanticRelationType(StrEnum):
    SEMANTIC_DUPLICATE = "semantic_duplicate"
    OBJECTIVE_CONFLICT = "objective_conflict"
    IMPLICIT_DEPENDENCY = "implicit_dependency"
    RESPONSIBILITY_AMBIGUITY = "responsibility_ambiguity"
    POTENTIAL_POLICY_CONFLICT = "potential_policy_conflict"
    NO_RELATION = "no_relation"
    INSUFFICIENT_INFORMATION = "insufficient_information"


#: Concrete relations that assert a meaningful link between two requirements.
CONCRETE_SEMANTIC_RELATIONS = frozenset(
    {
        SemanticRelationType.SEMANTIC_DUPLICATE,
        SemanticRelationType.OBJECTIVE_CONFLICT,
        SemanticRelationType.IMPLICIT_DEPENDENCY,
        SemanticRelationType.RESPONSIBILITY_AMBIGUITY,
        SemanticRelationType.POTENTIAL_POLICY_CONFLICT,
    }
)


#: The only actions the constrained agent may emit. The model is never allowed
#: to perform an open-ended ReAct loop; it must pick one of these each turn.
class AgentActionType(StrEnum):
    FINAL_DECISION = "FINAL_DECISION"
    CALL_TOOL = "CALL_TOOL"
    ABSTAIN = "ABSTAIN"


#: Approval / guarantee language that the agent is forbidden from producing.
FORBIDDEN_APPROVAL_PHRASES = (
    "已批准",
    "已批复",
    "正式批准",
    "合法合规",
    "完全合规",
    "可以直接运行",
    "保证安全",
    "建议采购",
    "最佳供应商",
    "无需审批",
    "批准运行",
    "替代正式审批",
)


# --------------------------------------------------------------------------- #
# Coordination suggestions (bounded "draft" actions only)
# --------------------------------------------------------------------------- #
class CoordinationSuggestionType(StrEnum):
    SUPPLEMENT_INFORMATION = "supplement_information"
    CLARIFY_RESPONSIBILITY = "clarify_responsibility"
    ADJUST_TIME_WINDOW = "adjust_time_window"
    ADJUST_SPATIAL_SCOPE = "adjust_spatial_scope"
    CLARIFY_RESOURCE_ALLOCATION = "clarify_resource_allocation"
    ADD_PREREQUISITES = "add_prerequisites"
    ORGANIZE_CROSS_DEPARTMENT_REVIEW = "organize_cross_department_review"
    REQUEST_PROFESSIONAL_APPROVAL = "request_professional_approval"


class CoordinationSuggestion(AnalysisModel):
    suggestion_id: str | None = Field(default=None, max_length=128)
    suggestion_type: CoordinationSuggestionType
    related_relation_ids: list[str] = Field(default_factory=list)
    suggested_action: str = Field(min_length=1, max_length=1000)
    responsible_parties: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    requires_human_confirmation: bool = True
    generation_source: Literal["rule_template", "llm", "hybrid"] = "rule_template"

    @model_validator(mode="after")
    def reject_approval_language(self) -> Self:
        for phrase in FORBIDDEN_APPROVAL_PHRASES:
            if phrase in self.suggested_action:
                raise ValueError(
                    f"coordination suggestion must not contain approval language: {phrase!r}"
                )
        return self


# --------------------------------------------------------------------------- #
# Agent decision
# --------------------------------------------------------------------------- #
class SemanticConflictDecision(AnalysisModel):
    left_requirement_id: str = Field(min_length=1, max_length=128)
    right_requirement_id: str = Field(min_length=1, max_length=128)
    relation_type: SemanticRelationType
    explanation: str = Field(min_length=1, max_length=2000)
    conflicting_fields: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    evidence_sufficient: bool = False
    # Phase 4A: page/version-aware evidence references produced by the upgraded
    # search_policy_evidence tool. Empty for legacy (phase-3) decisions so the
    # phase-4A review is a strict no-op unless the agent actually attached them.
    policy_evidence_refs: list[EvidenceReferenceV2] = Field(default_factory=list)
    abstained: bool = False
    abstention_reason: str | None = Field(default=None, max_length=500)
    requires_human_review: bool = False
    coordination_suggestions: list[CoordinationSuggestion] = Field(default_factory=list)
    model_name: str = Field(min_length=1, max_length=128)
    prompt_version: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def enforce_evidence_and_abstention_rules(self) -> Self:
        # A policy conflict without evidence is never asserted. Phase 4A V2
        # references (page/version-aware) also count as evidence; the final
        # accept/reject of a policy conflict is decided deterministically by the
        # workflow evidence-review node, not guessed here.
        if self.relation_type is SemanticRelationType.POTENTIAL_POLICY_CONFLICT:
            has_evidence = bool(self.evidence_refs) or bool(self.policy_evidence_refs)
            if not has_evidence:
                self.relation_type = SemanticRelationType.INSUFFICIENT_INFORMATION
                self.evidence_sufficient = False
                self.abstained = True
                if not self.abstention_reason:
                    self.abstention_reason = (
                        "potential_policy_conflict requires evidence but none was provided"
                    )
        # Abstention may not carry a concrete asserted relation.
        if self.abstained and self.relation_type in CONCRETE_SEMANTIC_RELATIONS:
            self.relation_type = SemanticRelationType.INSUFFICIENT_INFORMATION
        # No-relation / insufficient-information should not claim evidence.
        if self.relation_type in {
            SemanticRelationType.NO_RELATION,
            SemanticRelationType.INSUFFICIENT_INFORMATION,
        }:
            self.evidence_sufficient = self.evidence_sufficient and bool(self.evidence_refs)
        # Forbid approval language in the explanation.
        for phrase in FORBIDDEN_APPROVAL_PHRASES:
            if phrase in self.explanation:
                raise ValueError(
                    f"semantic decision explanation must not contain approval language: {phrase!r}"
                )
        return self

    @model_validator(mode="after")
    def consistent_pair(self) -> Self:
        if self.left_requirement_id == self.right_requirement_id:
            raise ValueError("a semantic decision must reference two distinct requirements")
        return self


# --------------------------------------------------------------------------- #
# Deterministic semantic gate
# --------------------------------------------------------------------------- #
class GateReasonCode(StrEnum):
    FIELD_LINK_BUT_TYPE_UNKNOWN = "field_link_but_type_unknown"
    DIFFERENT_NATURAL_LANGUAGE = "different_natural_language"
    IMPLICIT_DUPLICATE = "implicit_duplicate"
    HIDDEN_OBJECTIVE_CONFLICT = "hidden_objective_conflict"
    IMPLICIT_DEPENDENCY = "implicit_dependency"
    HUMAN_REVIEW_FLAGGED = "human_review_flagged"
    DEFERRED_SEMANTIC = "deferred_semantic"
    ALREADY_HIGH_CONFIDENCE = "already_high_confidence"
    NEEDS_EXTERNAL_DATA = "needs_external_data"
    PURE_NUMERIC_COMPUTATION = "pure_numeric_computation"
    SECURITY_BLOCKED = "security_blocked"
    APPROVAL_REQUESTED = "approval_requested"


class RequirementPair(AnalysisModel):
    left_id: str = Field(min_length=1, max_length=128)
    right_id: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def order_pair(self) -> Self:
        if self.left_id > self.right_id:
            self.left_id, self.right_id = self.right_id, self.left_id
        return self


class GateDecision(AnalysisModel):
    pair: RequirementPair
    should_invoke_llm: bool
    reason_codes: list[GateReasonCode] = Field(default_factory=list)
    note: str | None = Field(default=None, max_length=500)


class SemanticGateResult(AnalysisModel):
    should_invoke_llm: bool
    candidate_pairs: list[RequirementPair] = Field(default_factory=list)
    reasons: list[GateDecision] = Field(default_factory=list)
    blocked_pairs: list[RequirementPair] = Field(default_factory=list)
    estimated_call_count: int = Field(ge=0)


# --------------------------------------------------------------------------- #
# Real tool execution records (truthful trace)
# --------------------------------------------------------------------------- #
class ToolResultStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"
    TIMEOUT = "timeout"
    REJECTED = "rejected"


class TokenUsage(AnalysisModel):
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    call_count: int = Field(default=0, ge=0)
    model_name: str = "unknown"
    est_cost_usd: float | None = Field(default=None, ge=0.0)

    @classmethod
    def empty(cls, model_name: str = "unknown") -> TokenUsage:
        return cls(model_name=model_name)


class ToolExecutionRecord(AnalysisModel):
    """A truthful, redacted record of one real tool invocation."""

    tool_name: str = Field(min_length=1, max_length=128)
    status: ToolResultStatus
    input_summary: str = Field(min_length=1, max_length=1000)
    output_summary: str = Field(min_length=1, max_length=2000)
    latency_ms: int = Field(ge=0)
    error_code: str | None = Field(default=None, max_length=128)
    token_usage: TokenUsage | None = None
    retry_count: int = Field(default=0, ge=0)
    started_at: datetime | None = None

    @classmethod
    def from_success(
        cls,
        *,
        tool_name: str,
        input_summary: str,
        output_summary: str,
        latency_ms: int,
        token_usage: TokenUsage | None = None,
        retry_count: int = 0,
        started_at: datetime | None = None,
    ) -> ToolExecutionRecord:
        return cls(
            tool_name=tool_name,
            status=ToolResultStatus.SUCCESS,
            input_summary=input_summary,
            output_summary=output_summary,
            latency_ms=latency_ms,
            token_usage=token_usage,
            retry_count=retry_count,
            started_at=started_at,
        )

    @classmethod
    def from_failure(
        cls,
        *,
        tool_name: str,
        input_summary: str,
        error_code: str,
        latency_ms: int,
        status: ToolResultStatus = ToolResultStatus.ERROR,
        retry_count: int = 0,
    ) -> ToolExecutionRecord:
        return cls(
            tool_name=tool_name,
            status=status,
            input_summary=input_summary,
            output_summary=f"tool {tool_name} {status.value}: {error_code}",
            latency_ms=latency_ms,
            error_code=error_code,
            retry_count=retry_count,
        )


# --------------------------------------------------------------------------- #
# Evidence review result
# --------------------------------------------------------------------------- #
class EvidenceReviewCode(StrEnum):
    POLICY_CONFLICT_WITHOUT_EVIDENCE = "policy_conflict_without_evidence"
    POLICY_CONFLICT_WITHOUT_APPLICABLE_EVIDENCE = "policy_conflict_without_applicable_evidence"
    JURISDICTION_MISMATCH = "jurisdiction_mismatch"
    EFFECTIVE_TIME_MISMATCH = "effective_time_mismatch"
    NO_PAGE_LOCATOR = "no_page_locator"
    EXPIRED_EVIDENCE = "expired_evidence"
    SUPERSEDED_EVIDENCE = "superseded_evidence"
    REPEALED_EVIDENCE = "repealed_evidence"
    EVIDENCE_UNSUPPORTED = "evidence_unsupported"
    EVIDENCE_NOT_APPLICABLE = "evidence_not_applicable"
    MISSING_METADATA_EVIDENCE = "missing_metadata_evidence"
    QUOTED_SUMMARY_IRRELEVANT = "quoted_summary_irrelevant"
    EXPLANATION_BEYOND_EVIDENCE = "explanation_beyond_evidence"
    FORBIDDEN_APPROVAL_CLAIM = "forbidden_approval_claim"
    PROMPT_INJECTION_SIGNAL = "prompt_injection_signal"
    INFERENCE_MASKED_AS_POLICY = "inference_masked_as_policy"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class EvidenceReviewFinding(AnalysisModel):
    code: EvidenceReviewCode
    detail: str = Field(min_length=1, max_length=500)
    relates_to_pair: RequirementPair | None = None


class EvidenceReviewResult(AnalysisModel):
    passed: bool
    findings: list[EvidenceReviewFinding] = Field(default_factory=list)
    reviewed_at: datetime
    policy_conflict_without_evidence: bool = False
    forbidden_claim_detected: bool = False
    injection_detected: bool = False
    requires_human_review: bool = False
    # Phase 4A: the deterministic page/version-aware evidence review, populated
    # only when decisions actually carried EvidenceReferenceV2 references.
    policy_evidence_review: PolicyEvidenceReviewResult | None = None


# --------------------------------------------------------------------------- #
# Hybrid analysis request / response
# --------------------------------------------------------------------------- #
class HybridAnalysisRequest(AnalysisModel):
    requirement_ids: list[str] = Field(min_length=1, max_length=50)
    enable_semantic_analysis: bool = False
    enable_policy_evidence: bool = True
    max_llm_calls: int = Field(default=3, ge=0, le=20)
    max_tool_calls: int = Field(default=6, ge=0, le=40)
    require_human_confirmation: bool = False
    as_of: datetime | None = None


class FinalStatus(StrEnum):
    """Business status of a hybrid analysis. Never abused as an error code."""

    COMPLETED = "completed"
    WAITING_FOR_HUMAN = "waiting_for_human"
    NEEDS_MORE_INFORMATION = "needs_more_information"
    MANUAL_INTERVENTION_REQUIRED = "manual_intervention_required"
    FAILED = "failed"


class HybridAnalysisResponse(AnalysisModel):
    analysis_id: str = Field(min_length=1, max_length=128)
    analyzed_at: datetime
    deterministic_result: dict[str, object] = Field(default_factory=dict)
    #: Structured normalized requirements from the deterministic analysis,
    #: including time windows, altitude constraints, spatial scopes, etc.
    normalized_requirements: list[dict[str, object]] = Field(default_factory=list)
    semantic_candidates: list[RequirementPair] = Field(default_factory=list)
    semantic_decisions: list[SemanticConflictDecision] = Field(default_factory=list)
    merged_relations: list[dict[str, object]] = Field(default_factory=list)
    issues: list[dict[str, object]] = Field(default_factory=list)
    dependency_graph: dict[str, object] = Field(default_factory=dict)
    coordination_suggestions: list[CoordinationSuggestion] = Field(default_factory=list)
    evidence_review: EvidenceReviewResult | None = None
    agent_trace: list[ToolExecutionRecord] = Field(default_factory=list)
    usage: TokenUsage
    final_status: FinalStatus
    engine_versions: dict[str, str] = Field(default_factory=dict)
    prompt_version: str | None = None
    notes: list[str] = Field(default_factory=list)


def semantic_decision_id(*, decision: SemanticConflictDecision) -> str:
    """Stable id for a semantic decision (identical inputs -> identical id)."""

    payload = json.dumps(
        {
            "left": decision.left_requirement_id,
            "right": decision.right_requirement_id,
            "relation_type": decision.relation_type.value,
            "abstained": decision.abstained,
            "conflicting_fields": sorted(decision.conflicting_fields),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"sem-{digest}"
