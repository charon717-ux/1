"""API-facing service for the hybrid conflict analysis endpoint (phase 3).

Responsibilities (and *only* these):

* translate the public :class:`HybridConflictAnalysisRequest` into the internal
  workflow request — the route layer never touches the LLM, tools, rule engine
  or repositories directly;
* enforce the provider policy: live (paid) semantic analysis requires the
  real provider, an API key AND the explicit ``allow_live_semantic_analysis``
  opt-in. An unauthorized request gets a *stable configuration error* — never
  a silent fake fallback pretending to be a real analysis, and never an
  outbound API call;
* enforce budgets: the effective budget is ``min(client, server)`` and
  ``enable_semantic_analysis=False`` forces the LLM budget to 0. Budget
  exhaustion stays an HTTP 200 business state, never a 500;
* map the workflow result onto the redacted public response — no prompts, no
  API keys, no raw policy documents; the fake provider never fabricates token
  counts or costs;
* stay idempotent: nothing is persisted and no requirement is modified.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from time import perf_counter
from typing import cast

from app.agents.semantic_conflict_agent import SemanticConflictAgent
from app.config import Settings
from app.exceptions import ApiError
from app.llm.base import LLMClient
from app.provider_factory import build_semantic_llm_client
from app.schemas.hybrid_api import (
    SERVER_MAX_LLM_CALLS,
    SERVER_MAX_REVISION_COUNT,
    SERVER_MAX_TOOL_CALLS,
    SERVER_MAX_WORKFLOW_STEPS,
    HybridAnalysisUsage,
    HybridConflictAnalysisRequest,
    HybridConflictAnalysisResponse,
)
from app.schemas.hybrid_conflict import (
    WORKFLOW_VERSION,
    HybridWorkflowLimits,
    HybridWorkflowResponse,
)
from app.schemas.semantic_conflict import (
    FinalStatus,
    HybridAnalysisRequest,
    ToolExecutionRecord,
)
from app.security.content import PromptInjectionDetector
from app.services.hybrid_conflict_workflow import HybridConflictWorkflow
from app.services.knowledge import KnowledgeRetrievalService
from app.services.policy_evidence import PolicyVersionProvider
from app.services.requirement_relation_service import (
    RequirementRelationError,
    RequirementRelationService,
)
from app.services.web_search_service import WebSearchServiceProtocol
from app.tools import ToolRegistry
from app.tools.completeness_tool import (
    CompletenessOutput,
    ValidateRequirementCompletenessTool,
)
from app.tools.deterministic_relations_tool import AnalyzeDeterministicRelationsTool
from app.tools.policy_evidence_tool import SearchPolicyEvidenceTool
from app.tools.web_search_tool import WebSearchTool

#: Phase-2 error codes that must surface as HTTP errors, not business states.
_PHASE2_ERROR_STATUS: dict[str, tuple[int, str]] = {
    "RELATION_ANALYSIS_NEEDS_TWO_REQUIREMENTS": (
        400,
        "跨部门关系分析至少需要两条互不相同的需求。",
    ),
    "RELATION_ANALYSIS_INVALID_REQUIREMENT_ID": (400, "存在格式无效的需求标识。"),
    "RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND": (404, "部分需求不存在。"),
}

#: Business states requiring human follow-up (mapped in the response only).
_HUMAN_FOLLOWUP_STATUSES = frozenset(
    {FinalStatus.WAITING_FOR_HUMAN, FinalStatus.MANUAL_INTERVENTION_REQUIRED}
)


class HybridConflictAnalysisService:
    """Thin orchestration layer between the hybrid API and the workflow."""

    def __init__(
        self,
        *,
        relation_service: RequirementRelationService,
        settings: Settings,
        knowledge_service: KnowledgeRetrievalService | None = None,
        llm_client_factory: Callable[[], LLMClient] | None = None,
        injection_detector: PromptInjectionDetector | None = None,
        policy_version_provider: PolicyVersionProvider | None = None,
        web_search_service: WebSearchServiceProtocol | None = None,
    ) -> None:
        self._relation_service = relation_service
        self._settings = settings
        self._knowledge_service = knowledge_service
        # Optional Phase 4A wiring. When None, the search tool runs in its legacy
        # mode (no EvidenceReferenceV2 / applicability annotation) so phase-3
        # behavior is preserved.
        self._policy_version_provider = policy_version_provider
        self._llm_client_factory = llm_client_factory
        self._injection = injection_detector or PromptInjectionDetector()
        # Optional P2-6B wiring. When None (or web search not authorized), the
        # search_web tool is simply not registered — the agent never learns of it.
        self._web_search_service = web_search_service

    # ------------------------------------------------------------------ #
    # public entrypoint
    # ------------------------------------------------------------------ #
    async def analyze(
        self, payload: HybridConflictAnalysisRequest
    ) -> HybridConflictAnalysisResponse:
        started = perf_counter()
        semantic_enabled = payload.enable_semantic_analysis
        if semantic_enabled:
            self._authorize_semantic_analysis()
        effective_llm, effective_tool, effective_steps = self._effective_budgets(
            payload, semantic_enabled=semantic_enabled
        )
        registry = self._build_tool_registry(payload)
        if len(payload.requirement_ids) == 1:
            return await self._analyze_single_requirement(
                payload,
                registry,
                effective_tool=effective_tool,
                semantic_enabled=semantic_enabled,
                started=started,
            )
        agent = self._build_agent(registry, semantic_enabled=semantic_enabled, budget=effective_llm)
        workflow = HybridConflictWorkflow(
            relation_service=self._relation_service,
            tool_registry=registry,
            semantic_agent=agent,
            limits=HybridWorkflowLimits(
                max_workflow_steps=effective_steps,
                max_llm_calls=effective_llm,
                max_tool_calls=effective_tool,
                max_revision_count=SERVER_MAX_REVISION_COUNT,
            ),
        )
        result = await workflow.analyze(
            HybridAnalysisRequest(
                requirement_ids=list(payload.requirement_ids),
                enable_semantic_analysis=semantic_enabled and agent is not None,
                enable_policy_evidence=payload.enable_policy_evidence,
                max_llm_calls=effective_llm,
                max_tool_calls=effective_tool,
                require_human_confirmation=payload.require_human_confirmation,
            )
        )
        self._raise_for_request_errors(result)
        latency_ms = max(0, int((perf_counter() - started) * 1000))
        return self._to_public_response(
            payload,
            result,
            semantic_active=semantic_enabled and agent is not None,
            latency_ms=latency_ms,
        )

    # ------------------------------------------------------------------ #
    # provider policy
    # ------------------------------------------------------------------ #
    def _authorize_semantic_analysis(self) -> None:
        settings = self._settings
        if settings.llm_provider == "fake":
            return
        if not settings.allow_live_semantic_analysis:
            raise ApiError(
                status_code=403,
                code="LIVE_SEMANTIC_ANALYSIS_NOT_AUTHORIZED",
                message=(
                    "实时语义分析未获授权：当前配置禁止调用真实模型。"
                    "如确需启用并接受相应费用，请由管理员显式开启实时语义分析开关。"
                ),
            )
        if settings.llm_api_key is None or not settings.llm_api_base:
            raise ApiError(
                status_code=503,
                code="SEMANTIC_PROVIDER_NOT_CONFIGURED",
                message="真实模型 Provider 配置不完整，无法执行语义分析。",
            )

    def _build_agent(
        self, registry: ToolRegistry, *, semantic_enabled: bool, budget: int
    ) -> SemanticConflictAgent | None:
        if not semantic_enabled or budget < 1:
            return None
        client = (
            self._llm_client_factory()
            if self._llm_client_factory is not None
            else build_semantic_llm_client(self._settings)
        )
        return SemanticConflictAgent(
            llm_client=client,
            tool_registry=registry,
            model_name=self._settings.llm_model,
            max_llm_calls=max(1, min(2, budget)),
        )

    # ------------------------------------------------------------------ #
    # budgets
    # ------------------------------------------------------------------ #
    @staticmethod
    def _effective_budgets(
        payload: HybridConflictAnalysisRequest, *, semantic_enabled: bool
    ) -> tuple[int, int, int]:
        llm = SERVER_MAX_LLM_CALLS if payload.max_llm_calls is None else payload.max_llm_calls
        if not semantic_enabled:
            llm = 0
        tool = SERVER_MAX_TOOL_CALLS if payload.max_tool_calls is None else payload.max_tool_calls
        steps = (
            SERVER_MAX_WORKFLOW_STEPS
            if payload.max_workflow_steps is None
            else payload.max_workflow_steps
        )
        return (
            min(llm, SERVER_MAX_LLM_CALLS),
            min(tool, SERVER_MAX_TOOL_CALLS),
            min(steps, SERVER_MAX_WORKFLOW_STEPS),
        )

    def _build_tool_registry(self, payload: HybridConflictAnalysisRequest) -> ToolRegistry:
        registry = ToolRegistry()
        registry.register(ValidateRequirementCompletenessTool())
        registry.register(AnalyzeDeterministicRelationsTool(self._relation_service))
        if payload.enable_policy_evidence and self._knowledge_service is not None:
            registry.register(
                SearchPolicyEvidenceTool(
                    self._knowledge_service,
                    version_provider=self._policy_version_provider,
                )
            )
        if (
            payload.enable_policy_evidence
            and self._settings.allow_web_search
            and self._web_search_service is not None
        ):
            registry.register(WebSearchTool(self._web_search_service))
        return registry

    # ------------------------------------------------------------------ #
    # error and response mapping
    # ------------------------------------------------------------------ #
    @staticmethod
    def _raise_for_request_errors(result: HybridWorkflowResponse) -> None:
        """Phase-2 request/resource errors become HTTP errors, not 200 bodies."""

        if result.final_status is not FinalStatus.FAILED or result.error_code is None:
            return
        mapped = _PHASE2_ERROR_STATUS.get(result.error_code)
        if mapped is None:
            return
        status_code, message = mapped
        raise RequirementRelationError(
            code=result.error_code, message=message, status_code=status_code
        )

    def _to_public_response(
        self,
        payload: HybridConflictAnalysisRequest,
        result: HybridWorkflowResponse,
        *,
        semantic_active: bool,
        latency_ms: int,
    ) -> HybridConflictAnalysisResponse:
        issues = list(result.issues)
        if not payload.include_information_gaps:
            issues = [issue for issue in issues if issue.get("relation_type") != "information_gap"]
        requires_human = (
            payload.require_human_confirmation
            or result.final_status in _HUMAN_FOLLOWUP_STATUSES
            or any(decision.requires_human_review for decision in result.semantic_decisions)
        )
        return HybridConflictAnalysisResponse(
            analysis_id=result.analysis_id,
            analyzed_at=result.analyzed_at,
            requirement_ids=sorted(payload.requirement_ids),
            requirement_count=len(payload.requirement_ids),
            final_status=result.final_status,
            error_code=result.error_code,
            requires_human_confirmation=requires_human,
            semantic_analysis_enabled=semantic_active,
            deterministic_result=dict(result.deterministic_result),
            normalized_requirements=list(result.normalized_requirements),
            semantic_candidates=list(result.semantic_candidates),
            semantic_decisions=list(result.semantic_decisions),
            merged_relations=list(result.merged_relations),
            issues=issues,
            dependency_graph=dict(result.dependency_graph),
            coordination_suggestions=list(result.coordination_suggestions),
            evidence_review=result.evidence_review,
            node_traces=list(result.node_traces),
            agent_trace=list(result.agent_trace),
            revision_count=result.revision_count,
            usage=self._usage(result, latency_ms=latency_ms),
            engine_versions=dict(result.engine_versions),
            prompt_version=result.prompt_version,
            notes=list(result.notes),
        )

    def _usage(self, result: HybridWorkflowResponse, *, latency_ms: int) -> HybridAnalysisUsage:
        """Truthful accounting: the fake provider never fabricates tokens/cost."""

        prompt_tokens: int | None = None
        completion_tokens: int | None = None
        total_tokens: int | None = None
        estimated_cost: float | None = None
        cost_currency: str | None = None
        cost_is_estimate = False
        if self._settings.llm_provider == "openai_compatible":
            usage = result.usage
            prompt_tokens = usage.prompt_tokens
            completion_tokens = usage.completion_tokens
            total_tokens = usage.total_tokens
            if usage.est_cost_usd is not None:
                estimated_cost = usage.est_cost_usd
                cost_currency = "USD"
                cost_is_estimate = True
        return HybridAnalysisUsage(
            workflow_steps_used=result.workflow_steps_used,
            llm_calls_used=result.llm_calls_used,
            tool_calls_used=result.tool_calls_used,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            estimated_cost=estimated_cost,
            cost_currency=cost_currency,
            cost_is_estimate=cost_is_estimate,
        )

    # ------------------------------------------------------------------ #
    # single-requirement completeness-only path
    # ------------------------------------------------------------------ #
    async def _analyze_single_requirement(
        self,
        payload: HybridConflictAnalysisRequest,
        registry: ToolRegistry,
        *,
        effective_tool: int,
        semantic_enabled: bool,
        started: float,
    ) -> HybridConflictAnalysisResponse:
        """Completeness check only — never claims a cross-department analysis."""

        normalized = await self._relation_service.load_normalized(
            list(payload.requirement_ids), minimum=1
        )
        item = normalized[0]
        notes = ["仅提供完整性检查结果：单条需求不构成跨部门关系分析。"]
        if semantic_enabled:
            notes.append("单条需求没有候选需求对，本次未调用语义分析。")
        agent_trace: list[ToolExecutionRecord] = []
        blocking: list[str] = []
        gaps: list[str] = []
        tool_calls_used = 0
        security_hit = bool(self._injection.scan(item.raw_text))
        if security_hit:
            notes.append(f"需求 {item.requirement_id} 文本命中注入信号，转人工处理。")
        if effective_tool >= 1:
            record, raw_output = await registry.dispatch(
                "validate_requirement_completeness", {"requirement": item}
            )
            tool_calls_used = 1
            agent_trace.append(record)
            if raw_output is None:
                notes.append(f"完整性检查失败：{record.error_code}")
            else:
                output = cast(CompletenessOutput, raw_output)
                gaps = list(output.information_gaps)
                blocking = list(output.blocking_reasons)
        else:
            notes.append("工具调用预算为 0，完整性检查未执行。")
        if payload.include_information_gaps:
            notes.extend(gaps)  # tool output is already prefixed and redacted
        if security_hit:
            final_status = FinalStatus.MANUAL_INTERVENTION_REQUIRED
        elif blocking:
            final_status = FinalStatus.NEEDS_MORE_INFORMATION
        else:
            final_status = FinalStatus.COMPLETED
        latency_ms = max(0, int((perf_counter() - started) * 1000))
        return HybridConflictAnalysisResponse(
            analysis_id=self._single_analysis_id(payload.requirement_ids),
            analyzed_at=datetime.now(UTC),
            requirement_ids=sorted(payload.requirement_ids),
            requirement_count=1,
            final_status=final_status,
            error_code=None,
            requires_human_confirmation=payload.require_human_confirmation or security_hit,
            semantic_analysis_enabled=False,
            deterministic_result={},
            usage=HybridAnalysisUsage(
                workflow_steps_used=0,
                llm_calls_used=0,
                tool_calls_used=tool_calls_used,
                latency_ms=latency_ms,
            ),
            agent_trace=agent_trace,
            engine_versions={"workflow": WORKFLOW_VERSION},
            notes=notes,
        )

    @staticmethod
    def _single_analysis_id(requirement_ids: list[str]) -> str:
        payload = "|".join([WORKFLOW_VERSION, *sorted(requirement_ids)])
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        return f"hyb-{digest}"
