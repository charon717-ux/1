"""Shared fixtures for phase-3 semantic conflict agent and tool tests.

These builders construct deterministic, offline test data so the agent kernel
can be exercised without any network or paid API. They never contain real keys.
"""

from __future__ import annotations

from uuid import uuid4

from app.llm.base import LLMRequest, LLMResponse
from app.schemas.domain import EvidenceReference
from app.schemas.requirement_analysis import (
    NormalizedRequirement,
    RequirementAction,
    SpatialScope,
)
from app.tools import BaseTool
from app.tools.policy_evidence_tool import PolicyEvidenceOutput, SearchPolicyEvidenceArgs


def make_requirement(
    req_id: str,
    department: str,
    object_name: str,
    *,
    action: RequirementAction = RequirementAction.OPERATE,
    region_codes: tuple[str, ...] = ("A",),
    scenario_type: str = "河道巡检",
    raw_text: str | None = None,
    **kwargs: object,
) -> NormalizedRequirement:
    values: dict[str, object] = {
        "requirement_id": req_id,
        "source_requirement_id": req_id,
        "department": department,
        "scenario_type": scenario_type,
        "action": action,
        "object_name": object_name,
        "spatial_scope": SpatialScope(
            region_codes=frozenset(region_codes),
            description=",".join(region_codes),
        ),
        "responsible_departments": frozenset({department}),
        "raw_text": raw_text or f"{department} 在{','.join(region_codes)}区对{object_name}作业",
    }
    values.update(kwargs)  # explicit overrides win, including None values
    return NormalizedRequirement(**values)  # type: ignore[arg-type]


def make_evidence(
    *, jurisdiction_id: str = "A区", title: str = "合成政策证据"
) -> EvidenceReference:
    return EvidenceReference(
        document_id=uuid4(),
        chunk_id="chunk-synth-1",
        title=title,
        quoted_summary="合成证据：低空巡查需遵循公开安全管理要求。",
        supports_claim="synthetic policy supports low-altitude inspection safety",
        jurisdiction_id=jurisdiction_id,
    )


class ScriptedLLMClient:
    """A deterministic fake LLM conforming to the ``LLMClient`` protocol.

    It returns canned responses in order; tests drive the FSM transitions by
    choosing the sequence of actions.
    """

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self._i = 0
        self.calls: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        idx = min(self._i, len(self._responses) - 1)
        content = self._responses[idx]
        self._i += 1
        return LLMResponse(
            content=content,
            model_name="scripted-fake",
            prompt_tokens=4,
            completion_tokens=4,
        )


class FakePolicyEvidenceTool(BaseTool[SearchPolicyEvidenceArgs, PolicyEvidenceOutput]):
    """A fake ``search_policy_evidence`` that returns a canned result."""

    name = "search_policy_evidence"
    description = "fake policy evidence tool for tests"
    args_schema = SearchPolicyEvidenceArgs

    def __init__(self, output: PolicyEvidenceOutput, *, fail: bool = False) -> None:
        super().__init__(timeout_seconds=5.0)
        self._output = output
        self._fail = fail

    async def execute(self, args: SearchPolicyEvidenceArgs) -> PolicyEvidenceOutput:
        if self._fail:
            raise RuntimeError("fake evidence service failure")
        return self._output
