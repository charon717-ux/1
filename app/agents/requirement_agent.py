from __future__ import annotations

from typing import Protocol

from app.schemas.agents import RequirementAgentOutput
from app.schemas.domain import HumanReviewStatus, ProcessingStatus, RequirementDraft


class RequirementAgent(Protocol):
    agent_name: str
    tool_names: tuple[str, ...]

    async def run(self, requirement: RequirementDraft) -> RequirementAgentOutput: ...


class RequirementInterviewAgent:
    agent_name = "requirement_interview_agent"
    tool_names = (
        "get_scenario_template",
        "validate_requirement_schema",
        "merge_requirement_answers",
        "detect_missing_fields",
    )

    async def run(self, requirement: RequirementDraft) -> RequirementAgentOutput:
        missing_fields = list(dict.fromkeys(requirement.missing_information))
        if not requirement.required_capabilities:
            missing_fields.append("required_capabilities")
        missing_fields = list(dict.fromkeys(missing_fields))
        is_complete = (
            not missing_fields
            and requirement.processing_status is ProcessingStatus.READY_FOR_ANALYSIS
            and requirement.human_review_status is HumanReviewStatus.APPROVED
        )
        questions = list(requirement.clarification_questions)
        if not questions and missing_fields:
            questions = [f"请补充并确认字段：{field}" for field in missing_fields[:3]]
        return RequirementAgentOutput(
            requirement_id=requirement.id,
            is_complete=is_complete,
            missing_fields=missing_fields,
            required_capabilities=[item.value for item in requirement.required_capabilities],
            required_data=[item.value for item in requirement.required_data],
            required_integrations=[item.value for item in requirement.required_integrations],
            clarification_questions=questions,
            needs_user_input=not is_complete,
        )
