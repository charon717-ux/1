"""Tool: validate_requirement_completeness.

Computes a deterministic completeness score from normalized requirement fields.
The score is rule-based, never produced by an LLM.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.requirement_analysis import AnalysisModel, NormalizedRequirement
from app.tools import BaseTool


class ValidateRequirementCompletenessArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement: NormalizedRequirement


class CompletenessOutput(AnalysisModel):
    requirement_id: str
    missing_fields: list[str] = Field(default_factory=list)
    information_gaps: list[str] = Field(default_factory=list)
    completeness_score: float = Field(ge=0.0, le=1.0)
    can_analyze: bool = False
    blocking_reasons: list[str] = Field(default_factory=list)


# Core fields that must be present before cross-department analysis is useful.
_CORE_FIELDS = ("department", "object_name", "action", "spatial_scope", "responsible_departments")

# Broader checklist used for the 0-1 score (core fields + supporting fields).
_SCORE_FIELDS = (
    "department",
    "scenario_type",
    "object_name",
    "action",
    "spatial_scope",
    "time_window",
    "responsible_departments",
    "resources",
    "prerequisites",
    "policy_constraints",
)


class ValidateRequirementCompletenessTool(
    BaseTool[ValidateRequirementCompletenessArgs, CompletenessOutput]
):
    name = "validate_requirement_completeness"
    description = (
        "根据确定性字段规则检查单条归一化需求的完整度，返回缺失字段、信息缺口、"
        "完整度评分（0-1）以及是否可分析。评分由规则计算，不由模型生成。"
    )
    args_schema = ValidateRequirementCompletenessArgs

    async def execute(self, args: ValidateRequirementCompletenessArgs) -> CompletenessOutput:
        req = args.requirement
        missing: list[str] = []
        if not req.department or not req.department.strip():
            missing.append("department")
        if not req.object_name:
            missing.append("object_name")
        if req.action.value in (None, "unknown"):
            missing.append("action")
        if req.spatial_scope is None or req.spatial_scope.is_empty():
            missing.append("spatial_scope")
        if not req.responsible_departments:
            missing.append("responsible_departments")
        if not req.scenario_type:
            missing.append("scenario_type")
        if req.time_window is None:
            missing.append("time_window")
        if not req.resources:
            missing.append("resources")
        if not req.prerequisites:
            missing.append("prerequisites")
        if not req.policy_constraints:
            missing.append("policy_constraints")

        present = [f for f in _SCORE_FIELDS if f not in missing]
        score = round(len(present) / len(_SCORE_FIELDS), 3)

        blocking: list[str] = []
        for field in _CORE_FIELDS:
            if field in missing:
                blocking.append(f"缺少核心字段：{field}")
        can_analyze = not blocking

        gaps = [f"信息缺口：{f}" for f in missing]
        return CompletenessOutput(
            requirement_id=req.requirement_id,
            missing_fields=missing,
            information_gaps=gaps,
            completeness_score=score,
            can_analyze=can_analyze,
            blocking_reasons=blocking,
        )

    def _input_summary(self, args: ValidateRequirementCompletenessArgs) -> str:
        return f"validate completeness of requirement {args.requirement.requirement_id}"

    def _output_summary(
        self,
        args: ValidateRequirementCompletenessArgs,
        output: CompletenessOutput,
    ) -> str:
        return (
            f"completeness_score={output.completeness_score}, "
            f"can_analyze={output.can_analyze}, missing={len(output.missing_fields)}"
        )
