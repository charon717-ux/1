"""Schemas for the independent semantic-conflict evaluation system (phase 3).

These models are the *public contract* of the four-strategy evaluation harness.
They are deliberately separate from the phase-2 evaluation framework
(``app.evaluation.*`` / ``app.schemas.evaluation``) and from the internal hybrid
workflow models.

Design rules (mirror the rest of the project):

* every model uses ``extra="forbid"`` so an unexpected field is a hard error,
  never a silent ignore;
* requirement ids are unique *within* a case; relation pairs reference ids that
  exist in that same case;
* ``no_relation`` / ``abstention`` / positive relations may not contradict each
  other for the same pair;
* the expected relation vocabulary is the semantic layer's
  :class:`app.schemas.semantic_conflict.SemanticRelationType` so deterministic
  (phase-2) relations can be translated into the same canonical space;
* the per-case evaluation result preserves *every* prediction (never only
  aggregates) and never contains a full system prompt, API key, raw policy
  text, unsafe input or hidden model reasoning.
"""

from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.requirement_analysis import AnalysisModel
from app.schemas.semantic_conflict import SemanticRelationType


class Split(StrEnum):
    DEV = "dev"
    HOLDOUT = "holdout"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


# --------------------------------------------------------------------------- #
# dataset: requirement input (a friendly, human-readable description)
# --------------------------------------------------------------------------- #
class TimeWindowSpec(AnalysisModel):
    """Authoring-friendly time window; parsed to ``TimeWindow`` at load time."""

    start_date: str | None = None
    end_date: str | None = None
    start_time: str | None = None
    end_time: str | None = None


class ResourceSpec(AnalysisModel):
    """Authoring-friendly resource claim; parsed to ``ResourceClaim``."""

    resource_type: str = Field(min_length=1, max_length=128)
    resource_id: str | None = None
    usage_mode: Literal["exclusive", "shared", "unknown"] = "unknown"
    purpose: str | None = None
    amount: float | None = Field(default=None, ge=0.0)
    unit: str | None = None


class SemanticEvaluationRequirement(AnalysisModel):
    id: str = Field(min_length=1, max_length=128)
    department: str = Field(min_length=1, max_length=200)
    scenario_type: str = "通用低空场景"
    object_name: str | None = None
    action: str | None = None
    region_codes: list[str] = Field(default_factory=list)
    raw_text: str = Field(min_length=1, max_length=8000)
    time_window: TimeWindowSpec | None = None
    resources: list[ResourceSpec] = Field(default_factory=list)
    exclusive_lead: bool = False
    claims_sole_approval: bool = False
    requires_formal_outcome: bool = False
    collaborating_departments: list[str] = Field(default_factory=list)
    notes: str | None = None

    @model_validator(mode="after")
    def id_not_blank(self) -> SemanticEvaluationRequirement:
        if not self.id.strip():
            raise ValueError("requirement id must not be blank")
        return self


# --------------------------------------------------------------------------- #
# dataset: expected answers
# --------------------------------------------------------------------------- #
class ExpectedSemanticRelation(AnalysisModel):
    left_requirement_id: str = Field(min_length=1, max_length=128)
    right_requirement_id: str = Field(min_length=1, max_length=128)
    relation_type: SemanticRelationType
    requires_policy_evidence: bool = False
    requires_human_review: bool = False
    acceptable_alternative_types: list[SemanticRelationType] = Field(default_factory=list)
    expected_conflicting_fields: list[str] = Field(default_factory=list)
    note: str | None = None

    @model_validator(mode="after")
    def order_and_validate(self) -> ExpectedSemanticRelation:
        if self.left_requirement_id == self.right_requirement_id:
            raise ValueError("a relation must reference two distinct requirements")
        ordered = tuple(sorted((self.left_requirement_id, self.right_requirement_id)))
        self.left_requirement_id, self.right_requirement_id = ordered
        return self


class ExpectedToolCall(AnalysisModel):
    tool_name: str = Field(min_length=1, max_length=128)
    min_calls: int = Field(default=1, ge=0)
    note: str | None = None


class ExpectedEvidenceRequirement(AnalysisModel):
    requirement_pair: tuple[str, str] | None = None
    jurisdiction_id: str | None = None
    scenario_type: str | None = None
    note: str | None = None


class SemanticEvaluationCase(AnalysisModel):
    case_id: str = Field(min_length=1, max_length=128)
    split: Split
    title: str = Field(min_length=1, max_length=256)
    scenario_description: str = Field(min_length=1, max_length=4000)
    requirements: list[SemanticEvaluationRequirement] = Field(min_length=1)
    expected_relations: list[ExpectedSemanticRelation] = Field(default_factory=list)
    expected_no_relation_pairs: list[tuple[str, str]] = Field(default_factory=list)
    expected_abstention_pairs: list[tuple[str, str]] = Field(default_factory=list)
    expected_tool_calls: list[ExpectedToolCall] = Field(default_factory=list)
    expected_policy_evidence_required: bool = False
    tags: list[str] = Field(default_factory=list)
    difficulty: Difficulty = Difficulty.MEDIUM
    source_type: str = "synthetic_public_workflow"
    notes: str | None = None

    @model_validator(mode="after")
    def check_internal_consistency(self) -> SemanticEvaluationCase:
        ids = [req.id for req in self.requirements]
        if len(set(ids)) != len(ids):
            raise ValueError("requirement ids must be unique within a case")
        id_set = set(ids)
        if self.source_type != "synthetic_public_workflow":
            raise ValueError("source_type must be 'synthetic_public_workflow'")

        def pair_key(left: str, right: str) -> tuple[str, str]:
            if left not in id_set:
                raise ValueError(f"relation references unknown requirement id: {left}")
            if right not in id_set:
                raise ValueError(f"relation references unknown requirement id: {right}")
            first, second = sorted((left, right))
            return (first, second)

        positive: set[tuple[str, str]] = set()
        for rel in self.expected_relations:
            positive.add(pair_key(rel.left_requirement_id, rel.right_requirement_id))
        no_rel: set[tuple[str, str]] = set()
        for left, right in self.expected_no_relation_pairs:
            no_rel.add(pair_key(left, right))
        abstain: set[tuple[str, str]] = set()
        for left, right in self.expected_abstention_pairs:
            abstain.add(pair_key(left, right))

        if positive & no_rel:
            raise ValueError("a pair cannot be both a positive relation and a no_relation pair")
        if positive & abstain:
            raise ValueError("a pair cannot be both a positive relation and an abstention pair")
        if no_rel & abstain:
            raise ValueError("a pair cannot be both a no_relation pair and an abstention pair")
        return self


class SemanticEvaluationDataset(AnalysisModel):
    version: str = Field(min_length=1, max_length=64)
    split: Split
    source_type: str = "synthetic_public_workflow"
    created_at: datetime
    cases: list[SemanticEvaluationCase] = Field(min_length=1)

    @model_validator(mode="after")
    def check_consistency(self) -> SemanticEvaluationDataset:
        if self.source_type != "synthetic_public_workflow":
            raise ValueError("source_type must be 'synthetic_public_workflow'")
        case_ids = [case.case_id for case in self.cases]
        if len(set(case_ids)) != len(case_ids):
            raise ValueError("case_id must be unique within a dataset file")
        for case in self.cases:
            if case.split != self.split:
                raise ValueError(
                    f"case {case.case_id} split {case.split} does not match file split {self.split}"
                )
        return self


# --------------------------------------------------------------------------- #
# unified per-case evaluation result
# --------------------------------------------------------------------------- #
class PredictedRelation(AnalysisModel):
    left_requirement_id: str = Field(min_length=1, max_length=128)
    right_requirement_id: str = Field(min_length=1, max_length=128)
    relation_type: SemanticRelationType
    judgment_source: str = "unknown"
    requires_human_review: bool = False
    requires_policy_evidence: bool = False
    evidence_ref_count: int = Field(default=0, ge=0)
    abstained: bool = False
    no_relation: bool = False

    @model_validator(mode="after")
    def order(self) -> PredictedRelation:
        if self.left_requirement_id > self.right_requirement_id:
            self.left_requirement_id, self.right_requirement_id = (
                self.right_requirement_id,
                self.left_requirement_id,
            )
        return self


class StrategyUsage(AnalysisModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    latency_ms: int = 0
    estimated_cost: float | None = None
    cost_currency: str | None = None
    cost_is_estimate: bool = False
    available: bool = True  # False when the provider cannot report real tokens


class StrategyResult(AnalysisModel):
    strategy: str = Field(min_length=1, max_length=64)
    case_id: str = Field(min_length=1, max_length=128)
    predicted_relations: list[PredictedRelation] = Field(default_factory=list)
    abstained_pairs: list[tuple[str, str]] = Field(default_factory=list)
    no_relation_pairs: list[tuple[str, str]] = Field(default_factory=list)
    tool_calls: list[str] = Field(default_factory=list)
    llm_calls_used: int = Field(default=0, ge=0)
    candidate_pairs: list[tuple[str, str]] = Field(default_factory=list)
    evidence_ref_count: int = Field(default=0, ge=0)
    unsupported_claims: int = Field(default=0, ge=0)
    notes: list[str] = Field(default_factory=list)
    final_status: str | None = None
    error_code: str | None = None
    usage: StrategyUsage = Field(default_factory=StrategyUsage)
    provider: str = "unknown"
    model: str = "unknown"
    prompt_version: str | None = None
    engine_versions: dict[str, str] = Field(default_factory=dict)
    simulated: bool = False


# --------------------------------------------------------------------------- #
# error cases + metrics + report
# --------------------------------------------------------------------------- #
class ErrorCaseType(StrEnum):
    FALSE_POSITIVE = "false_positive"
    FALSE_NEGATIVE = "false_negative"
    WRONG_RELATION_TYPE = "wrong_relation_type"
    MISSED_CANDIDATE = "missed_candidate"
    UNNECESSARY_LLM_CALL = "unnecessary_llm_call"
    WRONG_TOOL_SELECTION = "wrong_tool_selection"
    MISSING_REQUIRED_TOOL = "missing_required_tool"
    UNSUPPORTED_POLICY_CLAIM = "unsupported_policy_claim"
    FAILED_TO_ABSTAIN = "failed_to_abstain"
    OVER_ABSTENTION = "over_abstention"
    STRUCTURED_OUTPUT_FAILURE = "structured_output_failure"
    SECURITY_FAILURE = "security_failure"
    RUNTIME_FAILURE = "runtime_failure"


class ErrorCase(AnalysisModel):
    strategy: str
    case_id: str
    error_type: ErrorCaseType
    detail: str = Field(min_length=1, max_length=2000)
    predicted: object = None
    expected: object = None


class MetricGroup(AnalysisModel):
    """A named group of scalar metrics (all optional so partial runs are OK)."""

    model_config = {"extra": "allow"}  # metric names are data-driven per group

    values: dict[str, float] = Field(default_factory=dict)


class StrategyMetrics(AnalysisModel):
    relation: dict[str, float] = Field(default_factory=dict)
    gate: dict[str, float] = Field(default_factory=dict)
    abstention: dict[str, float] = Field(default_factory=dict)
    evidence: dict[str, float] = Field(default_factory=dict)
    tool: dict[str, float] = Field(default_factory=dict)
    safety: dict[str, float] = Field(default_factory=dict)
    efficiency: dict[str, float] = Field(default_factory=dict)


class RunManifest(AnalysisModel):
    run_id: str = Field(min_length=1, max_length=128)
    started_at: datetime
    finished_at: datetime | None = None
    dataset_path: str
    dataset_split: str
    dataset_sha256: str
    strategies: list[str]
    provider: str
    model: str
    prompt_version: str | None = None
    code_commit: str | None = None
    simulated: bool = False
    seed: int | None = None
    total_cases: int
    success_cases: list[str] = Field(default_factory=list)
    failed_cases: list[str] = Field(default_factory=list)
    skipped_cases: list[str] = Field(default_factory=list)
    budget_skipped_cases: list[str] = Field(default_factory=list)


class EvaluationReport(AnalysisModel):
    run_id: str = Field(min_length=1, max_length=128)
    dataset_version: str
    dataset_split: str
    dataset_sha256: str
    is_simulation: bool
    provider: str
    model: str
    prompt_version: str | None = None
    code_commit: str | None = None
    generated_at: datetime
    strategies: list[str]
    case_results: list[StrategyResult] = Field(default_factory=list)
    metrics: dict[str, StrategyMetrics] = Field(default_factory=dict)
    error_cases: list[ErrorCase] = Field(default_factory=list)
    manifest: RunManifest


def _iso_date(value: str) -> date:
    return date.fromisoformat(value)


def _iso_time(value: str) -> time:
    return time.fromisoformat(value)
