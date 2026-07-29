"""Schemas for the LangGraph hybrid conflict workflow (phase 3).

Design rules:

* ``final_status`` (business state) is strictly separated from ``error_code``
  (machine-readable failure reason). Budget exhaustion and agent abstention are
  *degradations*, never HTTP 500s and never ``failed`` on their own.
* Error codes live in one central enum. Codes already defined by phase-2
  services (``RELATION_ANALYSIS_*``) are reused verbatim, not re-invented.
* ``NodeTrace`` is a truthful, redacted record of one workflow node execution.
  It never contains raw prompts, API keys, or raw injected text.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from app.schemas.requirement_analysis import AnalysisModel
from app.schemas.semantic_conflict import (
    HybridAnalysisResponse,
    ToolExecutionRecord,
)

WORKFLOW_VERSION = "hybrid-conflict-workflow-v1"


class HybridWorkflowErrorCode(StrEnum):
    """Central error-code enum for the hybrid workflow.

    The three ``RELATION_ANALYSIS_*`` values reuse the exact strings raised by
    :class:`app.services.requirement_relation_service.RequirementRelationError`
    so upper layers see one consistent vocabulary.
    """

    # Reused phase-2 codes (values must stay identical to the service codes).
    RELATION_ANALYSIS_NEEDS_TWO_REQUIREMENTS = "RELATION_ANALYSIS_NEEDS_TWO_REQUIREMENTS"
    RELATION_ANALYSIS_INVALID_REQUIREMENT_ID = "RELATION_ANALYSIS_INVALID_REQUIREMENT_ID"
    RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND = "RELATION_ANALYSIS_REQUIREMENT_NOT_FOUND"
    # Reused security reason code (same string as ContentSecurityGateway).
    PROMPT_INJECTION_SIGNAL_DETECTED = "PROMPT_INJECTION_SIGNAL_DETECTED"
    # New workflow-specific codes (degradations, not necessarily failures).
    WORKFLOW_STEP_BUDGET_EXHAUSTED = "WORKFLOW_STEP_BUDGET_EXHAUSTED"
    LLM_CALL_BUDGET_EXHAUSTED = "LLM_CALL_BUDGET_EXHAUSTED"
    TOOL_CALL_BUDGET_EXHAUSTED = "TOOL_CALL_BUDGET_EXHAUSTED"
    SEMANTIC_AGENT_FAILED = "SEMANTIC_AGENT_FAILED"
    TOOL_EXECUTION_FAILED = "TOOL_EXECUTION_FAILED"
    EVIDENCE_REVIEW_FAILED = "EVIDENCE_REVIEW_FAILED"
    POLICY_EVIDENCE_INSUFFICIENT = "POLICY_EVIDENCE_INSUFFICIENT"
    HYBRID_NODE_TIMEOUT = "HYBRID_NODE_TIMEOUT"
    WORKFLOW_TIMEOUT = "WORKFLOW_TIMEOUT"
    INVALID_STATE_TRANSITION = "INVALID_STATE_TRANSITION"


class HybridWorkflowError(ValueError):
    """Raised for *hard* workflow failures (same pattern as phase-2 errors)."""

    def __init__(self, *, code: str, message: str, status_code: int = 400) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class HybridWorkflowLimits(AnalysisModel):
    """Global, non-negotiable budget for one hybrid workflow run.

    ``max_workflow_steps`` bounds the *loopable* segment of the graph (gate,
    semantic analysis, merge, evidence review, suggestions). The linear prefix
    (load / completeness / deterministic) cannot loop and is additionally
    bounded by the LangGraph ``recursion_limit``.
    """

    max_workflow_steps: int = Field(default=8, ge=1, le=50)
    max_llm_calls: int = Field(default=3, ge=0, le=20)
    max_tool_calls: int = Field(default=6, ge=0, le=40)
    max_revision_count: int = Field(default=1, ge=0, le=3)
    node_timeout_seconds: float = Field(default=30.0, gt=0.0, le=600.0)
    workflow_timeout_seconds: float = Field(default=120.0, gt=0.0, le=3600.0)


class NodeTraceStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"
    TIMEOUT = "timeout"
    SKIPPED = "skipped"


class NodeTrace(AnalysisModel):
    """A truthful, redacted record of one workflow node execution."""

    node_name: str = Field(min_length=1, max_length=128)
    started_at: datetime
    finished_at: datetime
    latency_ms: int = Field(ge=0)
    status: NodeTraceStatus
    input_summary: str = Field(default="", max_length=1000)
    output_summary: str = Field(default="", max_length=2000)
    tool_records: list[ToolExecutionRecord] = Field(default_factory=list)
    llm_calls_delta: int = Field(default=0, ge=0)
    tool_calls_delta: int = Field(default=0, ge=0)
    error_code: str | None = Field(default=None, max_length=128)
    retry_count: int = Field(default=0, ge=0)


class HybridWorkflowResponse(HybridAnalysisResponse):
    """Hybrid analysis response enriched with workflow-level observability.

    ``error_code`` is only set when ``final_status`` is ``failed``; degradation
    codes (budget exhaustion, single-tool failure, ...) are recorded in
    ``notes`` and in the corresponding :class:`NodeTrace` instead.
    """

    node_traces: list[NodeTrace] = Field(default_factory=list)
    error_code: str | None = Field(default=None, max_length=128)
    revision_count: int = Field(default=0, ge=0)
    llm_calls_used: int = Field(default=0, ge=0)
    tool_calls_used: int = Field(default=0, ge=0)
    workflow_steps_used: int = Field(default=0, ge=0)
