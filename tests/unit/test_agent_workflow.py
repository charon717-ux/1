from __future__ import annotations

import asyncio

import pytest

from app.agents.review_agent import ReviewAgent
from app.repositories.agent_runs import InMemoryAgentRunRepository
from app.repositories.capabilities import InMemoryCapabilityRepository
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.agents import (
    AgentRunCreate,
    ReviewDecision,
    ReviewIssue,
    SafetyReviewOutput,
    WorkflowRunStatus,
)
from app.schemas.domain import DataClassification
from app.services.agent_workflow import AgentWorkflowService
from tests.helpers.agents import DEFAULT_RUN_DATE, capability_profile, complete_requirement


class AlwaysRejectReviewer:
    agent_name = "evidence_safety_review_agent"
    tool_names = (
        "validate_evidence",
        "validate_jurisdiction_scope",
        "validate_output_schema",
        "check_forbidden_claims",
        "check_prompt_injection_signals",
    )

    def __init__(self) -> None:
        self.calls = 0

    async def run(self, *args: object, **kwargs: object) -> SafetyReviewOutput:
        del args, kwargs
        self.calls += 1
        return SafetyReviewOutput(
            decision=ReviewDecision.REVISE,
            issues=[
                ReviewIssue(
                    code="MISSING_EVIDENCE",
                    message="A supporting evidence reference is required",
                    revision_instruction="Remove the unsupported claim or add scoped evidence",
                )
            ],
            checked_claims=1,
            revision_instructions=["Remove the unsupported claim or add scoped evidence"],
        )


class SlowRequirementAgent:
    agent_name = "requirement_interview_agent"
    tool_names = ("get_scenario_template",)

    async def run(self, *args: object, **kwargs: object) -> object:
        del args, kwargs
        await asyncio.sleep(0.05)
        raise AssertionError("timeout should stop this node")


async def build_workflow(
    *,
    requirement: object | None = None,
    reviewer: ReviewAgent | None = None,
    timeout_seconds: float = 1.0,
    retries: int = 1,
    requirement_agent: object | None = None,
) -> tuple[AgentWorkflowService, InMemoryAgentRunRepository]:
    requirement_repository = InMemoryRequirementRepository()
    await requirement_repository.save(requirement or complete_requirement())
    capability_repository = InMemoryCapabilityRepository()
    await capability_repository.save(capability_profile())
    run_repository = InMemoryAgentRunRepository()
    service = AgentWorkflowService(
        requirement_repository=requirement_repository,
        capability_repository=capability_repository,
        run_repository=run_repository,
        review_agent=reviewer,
        requirement_agent=requirement_agent,
        node_timeout_seconds=timeout_seconds,
        max_node_retries=retries,
    )
    return service, run_repository


def run_request(*, max_revision_count: int = 2) -> AgentRunCreate:
    return AgentRunCreate(
        requirement_id=complete_requirement().id,
        as_of=DEFAULT_RUN_DATE,
        allowed_classifications=[DataClassification.SYNTHETIC],
        permission_tags=["analyst"],
        max_revision_count=max_revision_count,
    )


@pytest.mark.asyncio
async def test_langgraph_workflow_reaches_human_gate_with_three_distinct_agent_traces() -> None:
    requirement = complete_requirement()
    service, _repository = await build_workflow(requirement=requirement)

    run = await service.start(run_request().model_copy(update={"requirement_id": requirement.id}))

    assert service.graph_name == "phase5_agent_workflow_v1"
    assert run.status is WorkflowRunStatus.WAITING_FOR_HUMAN
    assert run.poc_draft is not None
    assert run.review is not None
    assert run.review.decision is ReviewDecision.APPROVED
    assert run.capability_matches
    assert {step.agent_name for step in run.steps if step.agent_name} == {
        "requirement_interview_agent",
        "regional_capability_matching_agent",
        "evidence_safety_review_agent",
        "deterministic_supervisor",
    }
    assert all(observation.summary for step in run.steps for observation in step.tool_calls)
    assert all(
        observation.next_actions is not None
        for step in run.steps
        for observation in step.tool_calls
    )
    assert "人工巡查覆盖不足" not in str(run.steps)

    confirmed = await service.confirm(run.run_id, approved=True, notes="人工确认通过")
    assert confirmed.status is WorkflowRunStatus.COMPLETED


@pytest.mark.asyncio
async def test_incomplete_requirement_stops_at_user_interrupt() -> None:
    from tests.helpers.agents import incomplete_requirement

    requirement = incomplete_requirement()
    service, _repository = await build_workflow(requirement=requirement)

    run = await service.start(run_request().model_copy(update={"requirement_id": requirement.id}))

    assert run.status is WorkflowRunStatus.WAITING_FOR_USER
    assert run.poc_draft is None
    assert run.pending_questions


@pytest.mark.asyncio
async def test_review_loop_stops_exactly_at_configured_revision_limit() -> None:
    reviewer = AlwaysRejectReviewer()
    requirement = complete_requirement()
    service, _repository = await build_workflow(requirement=requirement, reviewer=reviewer)

    run = await service.start(
        run_request(max_revision_count=2).model_copy(update={"requirement_id": requirement.id})
    )

    assert run.status is WorkflowRunStatus.MANUAL_INTERVENTION_REQUIRED
    assert run.revision_count == 2
    assert reviewer.calls == 3
    assert len([step for step in run.steps if step.step_name == "review_output"]) == 3


@pytest.mark.asyncio
async def test_node_timeout_retries_then_records_stable_failed_state() -> None:
    requirement = complete_requirement()
    service, _repository = await build_workflow(
        requirement=requirement,
        timeout_seconds=0.001,
        retries=1,
        requirement_agent=SlowRequirementAgent(),
    )

    run = await service.start(run_request().model_copy(update={"requirement_id": requirement.id}))

    assert run.status is WorkflowRunStatus.FAILED
    assert run.error_code == "NODE_TIMEOUT"
    failed_step = next(step for step in run.steps if step.status.value == "failed")
    assert failed_step.retry_count == 1
    assert failed_step.input_summary is not None
    assert "人工巡查覆盖不足" not in failed_step.input_summary
