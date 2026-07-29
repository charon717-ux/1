"""Integration test: full hybrid workflow over real phase-2 components.

Wires the real deterministic engine, real tools, the real semantic agent with
a scripted fake LLM, and the LangGraph workflow end to end. Verifies the
deterministic baseline is never lost, real tool traces appear, the budget is
respected, and the response is fully redacted. Entirely offline.
"""

from __future__ import annotations

import json
from uuid import uuid4

from app.agents.semantic_conflict_agent import SemanticConflictAgent
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.hybrid_conflict import HybridWorkflowLimits
from app.schemas.semantic_conflict import FinalStatus, HybridAnalysisRequest
from app.services.hybrid_conflict_workflow import HybridConflictWorkflow
from app.services.requirement_relation_service import RequirementRelationService
from app.tools import ToolRegistry
from app.tools.completeness_tool import ValidateRequirementCompletenessTool
from app.tools.deterministic_relations_tool import AnalyzeDeterministicRelationsTool
from app.tools.policy_evidence_tool import PolicyEvidenceOutput
from tests.helpers.agents import complete_requirement, fact
from tests.helpers.semantic_fixtures import (
    FakePolicyEvidenceTool,
    ScriptedLLMClient,
    make_evidence,
)

CALL_TOOL = json.dumps(
    {
        "action": "CALL_TOOL",
        "tool": "search_policy_evidence",
        "args": {
            "query": "低空巡查合规要求",
            "jurisdiction_id": "A区",
            "scenario_type": "urban_governance_inspection",
        },
    },
    ensure_ascii=False,
)

FINAL_WITH_EVIDENCE = json.dumps(
    {
        "action": "FINAL_DECISION",
        "relation_type": "potential_policy_conflict",
        "explanation": "两条需求可能与公开安全管理要求存在符合性疑点，需人工复核",
        "confidence": 0.65,
        "requires_human_review": True,
    },
    ensure_ascii=False,
)


async def test_end_to_end_hybrid_run_with_real_tool_calls() -> None:
    repo = InMemoryRequirementRepository()
    ids: list[str] = []
    for department in ("水务部门", "城管部门"):
        draft = complete_requirement(requirement_id=uuid4()).model_copy(
            update={
                "title": fact("开展A区河道巡查"),
                "department_alias": fact(department),
            }
        )
        await repo.save(draft)
        ids.append(str(draft.id))

    service = RequirementRelationService(repo)
    registry = ToolRegistry()
    registry.register(ValidateRequirementCompletenessTool())
    registry.register(AnalyzeDeterministicRelationsTool(service))
    registry.register(
        FakePolicyEvidenceTool(
            PolicyEvidenceOutput(
                query="低空巡查合规要求",
                evidence=[make_evidence()],
                has_sufficient_evidence=True,
                status="found",
            )
        )
    )
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([CALL_TOOL, FINAL_WITH_EVIDENCE]),
        tool_registry=registry,
        model_name="scripted-fake",
    )
    limits = HybridWorkflowLimits(max_llm_calls=3, max_tool_calls=6, max_workflow_steps=8)
    workflow = HybridConflictWorkflow(
        relation_service=service,
        tool_registry=registry,
        semantic_agent=agent,
        limits=limits,
    )

    # Deterministic baseline captured independently for comparison.
    baseline = await service.load_normalized(ids)
    assert len(baseline) == 2

    response = await workflow.analyze(
        HybridAnalysisRequest(requirement_ids=ids, enable_semantic_analysis=True)
    )

    # 1. Business status, never an exception / error-code abuse.
    assert response.final_status in {
        FinalStatus.COMPLETED,
        FinalStatus.WAITING_FOR_HUMAN,
        FinalStatus.NEEDS_MORE_INFORMATION,
    }
    assert response.error_code is None

    # 2. Deterministic baseline preserved in merged output.
    det_count = response.deterministic_result["relation_count"]
    assert isinstance(det_count, int)
    rule_relations = [
        r for r in response.merged_relations if r["judgment_source"] in ("rule", "rule_and_llm")
    ]
    assert len(rule_relations) == det_count

    # 3. Real tool trace: completeness x2 + deterministic x1 + policy evidence.
    tool_names = [t.tool_name for t in response.agent_trace]
    assert tool_names.count("validate_requirement_completeness") == 2
    assert tool_names.count("analyze_deterministic_relations") == 1
    assert "search_policy_evidence" in tool_names
    assert all(t.status.value in {"success", "error", "rejected"} for t in response.agent_trace)

    # 4. Budget respected and truthfully reported.
    assert response.llm_calls_used <= limits.max_llm_calls
    assert response.tool_calls_used <= limits.max_tool_calls
    assert response.workflow_steps_used <= limits.max_workflow_steps
    assert response.usage.call_count == response.llm_calls_used

    # 5. Nine-node trace with the required node names, in order.
    names = [t.node_name for t in response.node_traces]
    assert names[0] == "load_requirements"
    for expected in (
        "validate_completeness",
        "deterministic_analysis",
        "semantic_gate",
        "merge_relations",
        "evidence_review",
        "generate_coordination_suggestions",
    ):
        assert expected in names
    assert names[-1] == "route_to_confirmation"

    # 6. Coordination suggestions are bounded drafts requiring confirmation.
    for suggestion in response.coordination_suggestions:
        assert suggestion.requires_human_confirmation is True
        assert suggestion.suggestion_id

    # 7. Fully redacted output: no keys, no prompt bodies.
    serialized = response.model_dump_json()
    assert "sk-" not in serialized
    assert "你是" not in serialized  # system prompt text never leaks
