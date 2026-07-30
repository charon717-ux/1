"""Unit tests for the four real phase-3 tools and the tool registry.

Verifies: strict schemas, success/failure traces, timeout handling, rejection of
unknown tools, and that the deterministic-relations tool reuses (not copies) the
phase-2 engine. All offline, no paid APIs.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.requirement_analysis import (
    PolicyConstraint,
    PolicyConstraintKind,
    RequirementAction,
    ResourceClaim,
    TimeWindow,
)
from app.schemas.retrieval import KnowledgeChunk, RetrievalHit, RetrievalResponse
from app.services.knowledge import KnowledgeRetrievalError
from app.services.requirement_relation_service import RequirementRelationService
from app.tools import BaseTool, ToolExecutionError, ToolRegistry
from app.tools.completeness_tool import (
    ValidateRequirementCompletenessArgs,
    ValidateRequirementCompletenessTool,
)
from app.tools.dependency_graph_tool import (
    BuildDependencyGraphArgs,
    BuildRequirementDependencyGraphTool,
    ExplicitDependencyEdge,
)
from app.tools.deterministic_relations_tool import (
    AnalyzeDeterministicRelationsArgs,
    AnalyzeDeterministicRelationsTool,
)
from app.tools.policy_evidence_tool import (
    SearchPolicyEvidenceArgs,
    SearchPolicyEvidenceTool,
)
from tests.helpers.agents import complete_requirement, fact
from tests.helpers.semantic_fixtures import make_evidence, make_requirement


# --------------------------------------------------------------------------- #
# Registry + base-tool behaviour
# --------------------------------------------------------------------------- #
class OkTool(BaseTool[str, str]):
    name = "ok"
    description = "ok"
    args_schema = object

    async def execute(self, args: str) -> str:
        return "done"


class SlowTool(BaseTool[str, str]):
    name = "slow"
    description = "slow"
    args_schema = object

    def __init__(self) -> None:
        super().__init__(timeout_seconds=0.05)

    async def execute(self, args: str) -> str:
        await asyncio.sleep(0.3)
        return "never"


class BoomTool(BaseTool[str, str]):
    name = "boom"
    description = "boom"
    args_schema = object

    async def execute(self, args: str) -> str:
        raise ToolExecutionError(code="BOOM", message="boom")


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n: int = Field(ge=0)


class StrictTool(BaseTool[StrictArgs, str]):
    name = "strict"
    description = "strict"
    args_schema = StrictArgs

    async def execute(self, args: StrictArgs) -> str:
        return "ok"


def test_registry_rejects_unknown_tool() -> None:
    reg = ToolRegistry()
    with pytest.raises(ToolExecutionError) as exc:
        reg.get("nope")
    assert exc.value.code == "TOOL_NOT_FOUND"


async def test_registry_dispatch_unknown_raises() -> None:
    reg = ToolRegistry()
    with pytest.raises(ToolExecutionError) as exc:
        await reg.dispatch("nope", {})
    assert exc.value.code == "TOOL_NOT_FOUND"


def test_registry_rejects_duplicate_registration() -> None:
    reg = ToolRegistry()
    reg.register(OkTool())
    try:
        reg.register(OkTool())
        pytest.fail("duplicate registration must raise")
    except ValueError:
        pass


async def test_base_tool_success_record() -> None:
    reg = ToolRegistry()
    reg.register(OkTool())
    record, output = await reg.dispatch("ok", "x")
    assert record.status.value == "success"
    assert output == "done"
    assert "done" in record.output_summary


async def test_base_tool_timeout_record() -> None:
    reg = ToolRegistry()
    reg.register(SlowTool())
    record, output = await reg.dispatch("slow", "x")
    assert record.status.value == "timeout"
    assert output is None
    assert record.error_code == "TOOL_TIMEOUT"


async def test_base_tool_explicit_error_record() -> None:
    reg = ToolRegistry()
    reg.register(BoomTool())
    record, output = await reg.dispatch("boom", "x")
    assert record.status.value == "error"
    assert record.error_code == "BOOM"
    assert output is None


async def test_base_tool_invalid_args_rejected() -> None:
    reg = ToolRegistry()
    reg.register(StrictTool())
    record, output = await reg.dispatch("strict", {"n": -1})
    assert record.status.value == "rejected"
    assert record.error_code == "TOOL_INVALID_ARGS"
    assert output is None


# --------------------------------------------------------------------------- #
# validate_requirement_completeness
# --------------------------------------------------------------------------- #
async def test_completeness_tool_full_requirement() -> None:
    full = make_requirement(
        "r-full",
        "水务局",
        "无人机巡查",
        time_window=TimeWindow(),
        resources=[ResourceClaim(resource_type="uav")],
        prerequisites=frozenset({"完成空域备案"}),
        policy_constraints=[
            PolicyConstraint(constraint_id="c1", kind=PolicyConstraintKind.MUST, subject="x")
        ],
    )
    record, output = await ValidateRequirementCompletenessTool().run(
        ValidateRequirementCompletenessArgs(requirement=full)
    )
    assert record.status.value == "success"
    assert output.can_analyze is True
    assert output.completeness_score == 1.0
    assert output.missing_fields == []


async def test_completeness_tool_partial_requirement_blocks() -> None:
    partial = make_requirement(
        "r-partial",
        "水务局",
        "无人机巡查",
        action=RequirementAction.UNKNOWN,
        scenario_type=None,
        spatial_scope=None,
        responsible_departments=frozenset(),
    )
    record, output = await ValidateRequirementCompletenessTool().run(
        ValidateRequirementCompletenessArgs(requirement=partial)
    )
    assert output.can_analyze is False
    assert "action" in output.missing_fields
    assert "spatial_scope" in output.missing_fields
    assert "responsible_departments" in output.missing_fields
    assert "scenario_type" in output.missing_fields
    assert "object_name" not in output.missing_fields


# --------------------------------------------------------------------------- #
# build_requirement_dependency_graph
# --------------------------------------------------------------------------- #
async def test_dependency_graph_tool_acyclic() -> None:
    args = BuildDependencyGraphArgs(
        requirement_ids=["a", "b", "c"],
        explicit_dependency_edges=[
            ExplicitDependencyEdge(prerequisite_id="a", dependent_id="b"),
            ExplicitDependencyEdge(prerequisite_id="b", dependent_id="c"),
        ],
    )
    record, output = await BuildRequirementDependencyGraphTool().run(args)
    assert record.status.value == "success"
    assert output.graph.node_ids == ["a", "b", "c"]
    assert len(output.graph.edges) == 2
    assert output.graph.cycles == []


async def test_dependency_graph_tool_detects_cycle() -> None:
    args = BuildDependencyGraphArgs(
        requirement_ids=["a", "b", "c"],
        explicit_dependency_edges=[
            ExplicitDependencyEdge(prerequisite_id="a", dependent_id="b"),
            ExplicitDependencyEdge(prerequisite_id="b", dependent_id="c"),
            ExplicitDependencyEdge(prerequisite_id="c", dependent_id="a"),
        ],
    )
    record, output = await BuildRequirementDependencyGraphTool().run(args)
    assert output.graph.cycles != []
    assert output.graph.topological_order == []
    assert "循环" in (output.graph.unordered_reason or "")


# --------------------------------------------------------------------------- #
# search_policy_evidence
# --------------------------------------------------------------------------- #
def _fake_knowledge_service(response: RetrievalResponse, *, fail: bool = False):
    class _S:
        def __init__(self, r: RetrievalResponse, f: bool) -> None:
            self._r = r
            self._f = f

        async def search(self, query: object) -> RetrievalResponse:
            if self._f:
                raise KnowledgeRetrievalError(
                    code="KNOWLEDGE_UNAVAILABLE", message="x", status_code=503
                )
            return self._r

    return _S(response, fail)


def _hit(final_score: float) -> RetrievalHit:
    ev = make_evidence()
    return RetrievalHit(
        evidence=ev,
        chunk=KnowledgeChunk(
            chunk_id="c1",
            document_id=ev.document_id,
            ordinal=0,
            content="示例政策条文内容",
            start_char=0,
            end_char=10,
            page_start=None,
            page_end=None,
            embedding=[0.0, 0.0, 0.0, 0.0],
            permission_tags=["public"],
        ),
        keyword_score=min(final_score, 1.0),
        vector_score=min(final_score, 1.0),
        hybrid_score=min(final_score, 1.0),
        final_score=final_score,
    )


async def test_policy_evidence_tool_found() -> None:
    resp = RetrievalResponse(filtered_candidate_count=1, results=[_hit(0.9)])
    tool = SearchPolicyEvidenceTool(_fake_knowledge_service(resp))
    record, output = await tool.run(
        SearchPolicyEvidenceArgs(query="q", jurisdiction_id="A区", scenario_type="河道巡检")
    )
    assert record.status.value == "success"
    assert output.has_sufficient_evidence is True
    assert output.status == "found"
    assert len(output.evidence) == 1


async def test_policy_evidence_tool_insufficient() -> None:
    resp = RetrievalResponse(filtered_candidate_count=1, results=[_hit(0.3)])
    tool = SearchPolicyEvidenceTool(_fake_knowledge_service(resp))
    record, output = await tool.run(
        SearchPolicyEvidenceArgs(query="q", jurisdiction_id="A区", scenario_type="河道巡检")
    )
    assert output.has_sufficient_evidence is False
    assert output.status == "insufficient"


async def test_policy_evidence_tool_none() -> None:
    tool = SearchPolicyEvidenceTool(
        _fake_knowledge_service(RetrievalResponse(filtered_candidate_count=0))
    )
    record, output = await tool.run(
        SearchPolicyEvidenceArgs(query="q", jurisdiction_id="A区", scenario_type="河道巡检")
    )
    assert output.status == "none"
    assert output.has_sufficient_evidence is False


async def test_policy_evidence_tool_error_record() -> None:
    tool = SearchPolicyEvidenceTool(
        _fake_knowledge_service(RetrievalResponse(filtered_candidate_count=0), fail=True)
    )
    record, output = await tool.run(
        SearchPolicyEvidenceArgs(query="q", jurisdiction_id="A区", scenario_type="河道巡检")
    )
    assert record.status.value == "error"
    assert record.error_code == "KNOWLEDGE_UNAVAILABLE"
    assert output is None


# --------------------------------------------------------------------------- #
# analyze_deterministic_relations (reuses phase-2 engine, does not copy it)
# --------------------------------------------------------------------------- #
async def test_deterministic_relations_tool_reuses_service() -> None:
    repo = InMemoryRequirementRepository()
    # Titles carry an action keyword ("开展") so the deterministic adapter maps
    # action=OPERATE and the DUPLICATE_EXACT_NORMALIZED rule can fire.
    d1 = complete_requirement(requirement_id=uuid4()).model_copy(
        update={"title": fact("开展A区河道巡查")}
    )
    d2 = complete_requirement(requirement_id=uuid4()).model_copy(
        update={"title": fact("开展A区河道巡查")}
    )
    await repo.save(d1)
    await repo.save(d2)
    service = RequirementRelationService(repo)
    tool = AnalyzeDeterministicRelationsTool(service)
    record, output = await tool.run(
        AnalyzeDeterministicRelationsArgs(requirement_ids=[str(d1.id), str(d2.id)])
    )
    assert record.status.value == "success"
    assert output.engine_version  # engine version surfaced truthfully
    assert len(output.relations) >= 1  # identical synthetic drafts -> duplicate
    assert "relation(s)" in record.output_summary  # real trace, not placeholder
