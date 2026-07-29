from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from time import perf_counter
from typing import Any, TypedDict, TypeVar, cast
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from app.agents.matching_agent import (
    MatchingAgent,
    RegionalCapabilityMatchingAgent,
)
from app.agents.requirement_agent import RequirementAgent, RequirementInterviewAgent
from app.agents.review_agent import EvidenceSafetyReviewAgent, ReviewAgent
from app.repositories.agent_runs import AgentRunRepository
from app.repositories.capabilities import CapabilityRepository
from app.repositories.requirements import RequirementRepository
from app.schemas.agents import (
    AgentRunCreate,
    AgentTraceStep,
    AgentWorkflowRun,
    MatchingAgentOutput,
    ObservationStatus,
    PocDraft,
    RequirementAgentOutput,
    ReviewDecision,
    ToolObservation,
    WorkflowRunStatus,
)
from app.schemas.documents import SecurityDecision
from app.schemas.domain import (
    AgentStepStatus,
    DataClassification,
    HumanReviewStatus,
    RequirementDraft,
)
from app.security.content import ContentSecurityGateway

T = TypeVar("T")


class WorkflowState(TypedDict, total=False):
    request: AgentRunCreate
    requirement: RequirementDraft
    run: AgentWorkflowRun
    analysis: RequirementAgentOutput
    matching: MatchingAgentOutput
    route: str


class AgentWorkflowError(ValueError):
    def __init__(self, *, code: str, message: str, status_code: int) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class AgentWorkflowService:
    graph_name = "phase5_agent_workflow_v1"

    def __init__(
        self,
        *,
        requirement_repository: RequirementRepository,
        capability_repository: CapabilityRepository,
        run_repository: AgentRunRepository,
        requirement_agent: RequirementAgent | None = None,
        matching_agent: MatchingAgent | None = None,
        review_agent: ReviewAgent | None = None,
        node_timeout_seconds: float = 5.0,
        max_node_retries: int = 1,
        content_security_gateway: ContentSecurityGateway | None = None,
    ) -> None:
        if node_timeout_seconds <= 0:
            raise ValueError("node_timeout_seconds must be positive")
        if max_node_retries < 0:
            raise ValueError("max_node_retries must be non-negative")
        self._requirement_repository = requirement_repository
        self._run_repository = run_repository
        self._requirement_agent = requirement_agent or RequirementInterviewAgent()
        self._matching_agent = matching_agent or RegionalCapabilityMatchingAgent(
            capability_repository=capability_repository
        )
        self._review_agent = review_agent or EvidenceSafetyReviewAgent()
        self._node_timeout_seconds = node_timeout_seconds
        self._max_node_retries = max_node_retries
        self._security_gateway = content_security_gateway or ContentSecurityGateway()
        self._graph: Any = self._build_graph()

    def _build_graph(self) -> Any:
        builder = StateGraph(WorkflowState)
        builder.add_node("analyze_requirement", self._requirement_node)
        builder.add_node("match_capabilities", self._matching_node)
        builder.add_node("review_output", self._review_node)
        builder.add_node("revise_output", self._revise_node)
        builder.add_edge(START, "analyze_requirement")
        builder.add_conditional_edges(
            "analyze_requirement",
            self._route,
            {"matching": "match_capabilities", "end": END},
        )
        builder.add_conditional_edges(
            "match_capabilities",
            self._route,
            {"review": "review_output", "end": END},
        )
        builder.add_conditional_edges(
            "review_output",
            self._route,
            {"revise": "revise_output", "end": END},
        )
        builder.add_edge("revise_output", "review_output")
        return builder.compile()

    @staticmethod
    def _route(state: WorkflowState) -> str:
        return state["route"]

    async def start(self, request: AgentRunCreate) -> AgentWorkflowRun:
        requirement = await self._requirement_repository.get(request.requirement_id)
        if requirement is None:
            raise AgentWorkflowError(
                code="AGENT_REQUIREMENT_NOT_FOUND",
                message="Requirement not found",
                status_code=404,
            )
        run = AgentWorkflowRun(
            requirement_id=requirement.id,
            status=WorkflowRunStatus.RUNNING,
            current_node="analyze_requirement",
            max_revision_count=request.max_revision_count,
        )
        run = self._append_supervisor_step(
            run,
            step_name="initialize_workflow",
            output_summary="Initialized deterministic phase-five routing",
        )
        await self._run_repository.save(run)
        result = await self._graph.ainvoke(
            WorkflowState(request=request, requirement=requirement, run=run, route="matching"),
            config={"recursion_limit": 12 + (request.max_revision_count * 2)},
        )
        final_run = cast(AgentWorkflowRun, result["run"])
        await self._run_repository.save(final_run)
        return final_run

    async def get(self, run_id: UUID) -> AgentWorkflowRun:
        run = await self._run_repository.get(run_id)
        if run is None:
            raise AgentWorkflowError(
                code="AGENT_RUN_NOT_FOUND",
                message="Agent run not found",
                status_code=404,
            )
        return run

    async def trace(self, run_id: UUID) -> list[AgentTraceStep]:
        return (await self.get(run_id)).steps

    async def confirm(self, run_id: UUID, *, approved: bool, notes: str) -> AgentWorkflowRun:
        report = self._security_gateway.evaluate(
            text=notes,
            data_classification=DataClassification.SYNTHETIC,
            malware_status="not_configured",
        )
        if report.decision is not SecurityDecision.ACCEPT:
            raise AgentWorkflowError(
                code="AGENT_CONFIRMATION_REJECTED",
                message="Confirmation notes failed the security precheck",
                status_code=422,
            )
        run = await self.get(run_id)
        if run.status is not WorkflowRunStatus.WAITING_FOR_HUMAN:
            raise AgentWorkflowError(
                code="AGENT_RUN_NOT_CONFIRMABLE",
                message="Agent run is not waiting for human confirmation",
                status_code=409,
            )
        status = (
            WorkflowRunStatus.COMPLETED
            if approved
            else WorkflowRunStatus.MANUAL_INTERVENTION_REQUIRED
        )
        human_status = (
            HumanReviewStatus.APPROVED if approved else HumanReviewStatus.CHANGES_REQUESTED
        )
        run = self._update_run(
            run,
            status=status,
            human_review_status=human_status,
            current_node="human_confirmation",
        )
        run = self._append_supervisor_step(
            run,
            step_name="human_confirmation",
            output_summary="Human confirmation recorded without storing raw notes",
        )
        await self._run_repository.save(run)
        return run

    async def _requirement_node(self, state: WorkflowState) -> WorkflowState:
        run = state["run"]
        requirement = state["requirement"]
        output, step, error_code = await self._invoke_agent(
            run=run,
            step_name="analyze_requirement",
            agent_name=self._requirement_agent.agent_name,
            tool_names=self._requirement_agent.tool_names,
            operation=lambda: self._requirement_agent.run(requirement),
            input_summary="Validate confirmed requirement fields and missing-field count",
            output_summary="Requirement completeness analysis completed",
        )
        run = self._update_run(run, steps=[*run.steps, step])
        if error_code is not None or output is None:
            run = self._failed_run(run, error_code or "NODE_EXECUTION_ERROR")
            await self._run_repository.save(run)
            return {"run": run, "route": "end"}
        run = self._update_run(run, requirement_analysis=output)
        if output.needs_user_input:
            run = self._update_run(
                run,
                status=WorkflowRunStatus.WAITING_FOR_USER,
                current_node="wait_for_user",
                pending_questions=output.clarification_questions,
            )
            route = "end"
        else:
            run = self._update_run(run, current_node="match_capabilities")
            route = "matching"
        await self._run_repository.save(run)
        return {"run": run, "analysis": output, "route": route}

    async def _matching_node(self, state: WorkflowState) -> WorkflowState:
        run = state["run"]
        requirement = state["requirement"]
        analysis = state["analysis"]
        request = state["request"]
        output, step, error_code = await self._invoke_agent(
            run=run,
            step_name="match_capabilities",
            agent_name=self._matching_agent.agent_name,
            tool_names=self._matching_agent.tool_names,
            operation=lambda: self._matching_agent.run(requirement, analysis, request),
            input_summary="Match validated requirement scope against synthetic/public capabilities",
            output_summary="Explainable capability matches and POC draft produced",
        )
        run = self._update_run(run, steps=[*run.steps, step])
        if error_code is not None or output is None:
            run = self._failed_run(run, error_code or "NODE_EXECUTION_ERROR")
            await self._run_repository.save(run)
            return {"run": run, "route": "end"}
        run = self._update_run(
            run,
            capability_matches=output.capability_matches,
            poc_draft=output.poc_draft,
            current_node="review_output",
        )
        await self._run_repository.save(run)
        return {"run": run, "matching": output, "route": "review"}

    async def _review_node(self, state: WorkflowState) -> WorkflowState:
        run = state["run"]
        requirement = state["requirement"]
        matching = state["matching"]
        request = state["request"]
        if run.poc_draft is None:
            run = self._failed_run(run, "POC_DRAFT_MISSING")
            await self._run_repository.save(run)
            return {"run": run, "route": "end"}
        output, step, error_code = await self._invoke_agent(
            run=run,
            step_name="review_output",
            agent_name=self._review_agent.agent_name,
            tool_names=self._review_agent.tool_names,
            operation=lambda: self._review_agent.run(
                requirement, matching, cast(PocDraft, run.poc_draft), request
            ),
            input_summary="Review evidence scope, schema, injection signals, and prohibited claims",
            output_summary="Evidence and safety review completed",
        )
        run = self._update_run(run, steps=[*run.steps, step])
        if error_code is not None or output is None:
            run = self._failed_run(run, error_code or "NODE_EXECUTION_ERROR")
            await self._run_repository.save(run)
            return {"run": run, "route": "end"}
        run = self._update_run(run, review=output)
        if output.decision is ReviewDecision.APPROVED:
            run = self._update_run(
                run,
                status=WorkflowRunStatus.WAITING_FOR_HUMAN,
                current_node="human_review_pending",
            )
            route = "end"
        elif run.revision_count < run.max_revision_count:
            run = self._update_run(run, current_node="revise_output")
            route = "revise"
        else:
            run = self._update_run(
                run,
                status=WorkflowRunStatus.MANUAL_INTERVENTION_REQUIRED,
                current_node="revision_limit_reached",
            )
            route = "end"
        await self._run_repository.save(run)
        return {"run": run, "route": route}

    async def _revise_node(self, state: WorkflowState) -> WorkflowState:
        run = state["run"]
        if run.poc_draft is None or run.review is None:
            run = self._failed_run(run, "REVISION_INPUT_MISSING")
            await self._run_repository.save(run)
            return {"run": run, "route": "end"}
        instructions = run.review.revision_instructions
        revised = run.poc_draft.model_copy(
            update={
                "human_confirmation_items": list(
                    dict.fromkeys([*run.poc_draft.human_confirmation_items, *instructions])
                ),
                "risks_and_dependencies": list(
                    dict.fromkeys([*run.poc_draft.risks_and_dependencies, *instructions])
                ),
            }
        )
        run = self._update_run(
            run,
            poc_draft=revised,
            revision_count=run.revision_count + 1,
            current_node="review_output",
        )
        run = self._append_supervisor_step(
            run,
            step_name="revise_output",
            output_summary="Applied bounded review instructions to confirmation and risk fields",
        )
        await self._run_repository.save(run)
        return {"run": run, "route": "review"}

    async def _invoke_agent(
        self,
        *,
        run: AgentWorkflowRun,
        step_name: str,
        agent_name: str,
        tool_names: tuple[str, ...],
        operation: Callable[[], Awaitable[T]],
        input_summary: str,
        output_summary: str,
    ) -> tuple[T | None, AgentTraceStep, str | None]:
        started = perf_counter()
        error_code: str | None = None
        for attempt in range(self._max_node_retries + 1):
            try:
                output = await asyncio.wait_for(
                    operation(),
                    timeout=self._node_timeout_seconds,
                )
                return (
                    output,
                    self._trace_step(
                        run=run,
                        step_name=step_name,
                        agent_name=agent_name,
                        tool_names=tool_names,
                        status=AgentStepStatus.COMPLETED,
                        observation_status=ObservationStatus.SUCCESS,
                        input_summary=input_summary,
                        output_summary=output_summary,
                        latency_ms=int((perf_counter() - started) * 1_000),
                        retry_count=attempt,
                        error_code=None,
                    ),
                    None,
                )
            except TimeoutError:
                error_code = "NODE_TIMEOUT"
            except Exception:
                error_code = "NODE_EXECUTION_ERROR"
            if attempt < self._max_node_retries:
                continue
        return (
            None,
            self._trace_step(
                run=run,
                step_name=step_name,
                agent_name=agent_name,
                tool_names=tool_names,
                status=AgentStepStatus.FAILED,
                observation_status=ObservationStatus.ERROR,
                input_summary=input_summary,
                output_summary="Node stopped after its bounded retry policy",
                latency_ms=int((perf_counter() - started) * 1_000),
                retry_count=self._max_node_retries,
                error_code=error_code,
            ),
            error_code,
        )

    def _trace_step(
        self,
        *,
        run: AgentWorkflowRun,
        step_name: str,
        agent_name: str,
        tool_names: tuple[str, ...],
        status: AgentStepStatus,
        observation_status: ObservationStatus,
        input_summary: str,
        output_summary: str,
        latency_ms: int,
        retry_count: int,
        error_code: str | None,
    ) -> AgentTraceStep:
        observations = [
            ToolObservation(
                tool_name=tool_name,
                status=observation_status,
                summary=f"{tool_name} returned a bounded structured observation",
                next_actions=[]
                if error_code is None
                else ["Stop or retry within configured limit"],
                artifacts=[f"run:{run.run_id}", f"requirement:{run.requirement_id}"],
            )
            for tool_name in tool_names
        ]
        return AgentTraceStep(
            run_id=run.run_id,
            requirement_id=run.requirement_id,
            step_name=step_name,
            agent_name=agent_name,
            status=status,
            tool_calls=observations,
            input_summary=input_summary,
            output_summary=output_summary,
            latency_ms=latency_ms,
            retry_count=retry_count,
            error_code=error_code,
        )

    def _append_supervisor_step(
        self,
        run: AgentWorkflowRun,
        *,
        step_name: str,
        output_summary: str,
    ) -> AgentWorkflowRun:
        step = self._trace_step(
            run=run,
            step_name=step_name,
            agent_name="deterministic_supervisor",
            tool_names=("route_workflow",),
            status=AgentStepStatus.COMPLETED,
            observation_status=ObservationStatus.SUCCESS,
            input_summary="Evaluate explicit workflow state and configured stop conditions",
            output_summary=output_summary,
            latency_ms=0,
            retry_count=0,
            error_code=None,
        )
        return self._update_run(run, steps=[*run.steps, step])

    @staticmethod
    def _update_run(run: AgentWorkflowRun, **updates: object) -> AgentWorkflowRun:
        return run.model_copy(update={**updates, "updated_at": datetime.now(UTC)})

    @staticmethod
    def _failed_run(run: AgentWorkflowRun, error_code: str) -> AgentWorkflowRun:
        return run.model_copy(
            update={
                "status": WorkflowRunStatus.FAILED,
                "current_node": "failed",
                "error_code": error_code,
                "updated_at": datetime.now(UTC),
            }
        )
