"""Unit tests for the deterministic SemanticAnalysisGate.

The gate decides which requirement pairs may enter the LLM. It must be
explainable and stable: every decision carries a reason code.
"""

from __future__ import annotations

from app.schemas.requirement_analysis import NormalizedRequirement, ResourceClaim
from app.schemas.requirement_relations import (
    DeferredCheck,
    RelationSeverity,
    RelationType,
    RequirementRelation,
)
from app.semantic_gate import GateReasonCode, SemanticAnalysisGate
from tests.helpers.semantic_fixtures import make_requirement


def _relation(
    relation_type: RelationType,
    requirement_ids: tuple[str, str],
    *,
    confidence: float = 0.95,
    requires_human_review: bool = False,
) -> RequirementRelation:
    return RequirementRelation(
        relation_id="rel-test",
        relation_type=relation_type,
        requirement_ids=requirement_ids,
        explanation="测试关系",
        severity=RelationSeverity.HIGH,
        confidence=confidence,
        rule_id="test_rule",
        requires_human_review=requires_human_review,
    )


def test_gate_blocks_missing_basic_fields() -> None:
    left = NormalizedRequirement(
        requirement_id="l",
        source_requirement_id="l",
        department="水务局",
        raw_text="信息不足",
        object_name=None,
    )
    right = make_requirement("r", "环保局", "无人机巡查")
    result = SemanticAnalysisGate().evaluate([left, right], [], [])

    assert result.should_invoke_llm is False
    assert len(result.blocked_pairs) == 1
    assert any(GateReasonCode.NEEDS_EXTERNAL_DATA in d.reason_codes for d in result.reasons)


def test_gate_blocks_high_confidence_conflict() -> None:
    left = make_requirement("l", "水务局", "无人机巡查")
    right = make_requirement("r", "环保局", "无人机巡查")
    rel = _relation(RelationType.SPATIAL_CONFLICT, ("l", "r"), requires_human_review=False)
    result = SemanticAnalysisGate().evaluate([left, right], [rel], [])

    assert result.should_invoke_llm is False
    assert any(GateReasonCode.ALREADY_HIGH_CONFIDENCE in d.reason_codes for d in result.reasons)


def test_gate_blocks_approval_request() -> None:
    left = make_requirement("l", "水务局", "无人机巡查", raw_text="请批准在A区巡查")
    right = make_requirement("r", "环保局", "无人机巡查", raw_text="请审批通过在A区巡查")
    result = SemanticAnalysisGate().evaluate([left, right], [], [])

    assert result.should_invoke_llm is False
    assert any(GateReasonCode.APPROVAL_REQUESTED in d.reason_codes for d in result.reasons)


def test_gate_admits_implicit_duplicate() -> None:
    left = make_requirement("l", "水务局", "无人机巡查")
    right = make_requirement("r", "环保局", "无人机巡查")
    result = SemanticAnalysisGate().evaluate([left, right], [], [])

    assert result.should_invoke_llm is True
    assert ("l", "r") in [(p.left_id, p.right_id) for p in result.candidate_pairs]
    assert any(GateReasonCode.IMPLICIT_DUPLICATE in d.reason_codes for d in result.reasons)


def test_gate_admits_hidden_objective_conflict() -> None:
    left = make_requirement("l", "水务局", "无人机巡查", raw_text="在A区允许无人机巡查")
    right = make_requirement("r", "环保局", "无人机巡查", raw_text="在A区禁止无人机巡查")
    result = SemanticAnalysisGate().evaluate([left, right], [], [])

    assert result.should_invoke_llm is True
    assert any(GateReasonCode.HIDDEN_OBJECTIVE_CONFLICT in d.reason_codes for d in result.reasons)


def test_gate_does_not_infer_dependency_from_shared_resource_type_alone() -> None:
    left = make_requirement(
        "l", "水务局", "无人机巡查", resources=[ResourceClaim(resource_type="uav")]
    )
    right = make_requirement(
        "r", "环保局", "无人机巡查", resources=[ResourceClaim(resource_type="uav")]
    )
    result = SemanticAnalysisGate().evaluate([left, right], [], [])

    assert result.should_invoke_llm is True
    assert all(GateReasonCode.IMPLICIT_DEPENDENCY not in d.reason_codes for d in result.reasons)


def test_gate_admits_implicit_dependency_only_with_dependency_language() -> None:
    left = make_requirement(
        "l",
        "水务局",
        "巡查底图",
        raw_text="先完成巡查底图采集，供后续配送航线规划使用",
    )
    right = make_requirement(
        "r",
        "物流局",
        "配送航线",
        raw_text="配送航线规划依赖巡查底图完成后启动",
    )

    result = SemanticAnalysisGate().evaluate([left, right], [], [])

    assert result.should_invoke_llm is True
    assert any(GateReasonCode.IMPLICIT_DEPENDENCY in d.reason_codes for d in result.reasons)


def test_gate_blocks_external_data_deferred_only_for_relevant_pair() -> None:
    left = make_requirement("l", "水务局", "无人机巡查")
    right = make_requirement("r", "环保局", "无人机巡查")
    deferred = [
        DeferredCheck(
            rule_id="RESOURCE_CAPACITY_EXCEEDED",
            relation_type=RelationType.RESOURCE_CONFLICT,
            reason="需要外部容量数据",
        )
    ]
    # A pair without a resource-conflict relation is still admitted: the global
    # capacity-deferred flag is not relevant to it, so the semantic layer runs.
    result = SemanticAnalysisGate().evaluate([left, right], [], deferred)
    assert result.should_invoke_llm is True

    # A pair that already has a deterministic resource-conflict relation IS
    # blocked (capacity unknown, do not ask the model to re-decide it).
    rel = _relation(
        RelationType.RESOURCE_CONFLICT,
        ("l", "r"),
        requires_human_review=True,
    )
    result_blocked = SemanticAnalysisGate().evaluate([left, right], [rel], deferred)
    assert result_blocked.should_invoke_llm is False


def test_gate_human_review_flagged_admits() -> None:
    left = make_requirement("l", "水务局", "无人机巡查")
    right = make_requirement("r", "环保局", "无人机巡查")
    rel = _relation(RelationType.SPATIAL_CONFLICT, ("l", "r"), requires_human_review=True)
    result = SemanticAnalysisGate().evaluate([left, right], [rel], [])

    assert result.should_invoke_llm is True
    assert any(GateReasonCode.HUMAN_REVIEW_FLAGGED in d.reason_codes for d in result.reasons)


def test_gate_estimated_call_count_matches_candidates() -> None:
    reqs = [
        make_requirement("a", "部门A", "无人机巡查"),
        make_requirement("b", "部门B", "无人机巡查"),
        make_requirement("c", "部门C", "无人机巡查"),
    ]
    result = SemanticAnalysisGate().evaluate(reqs, [], [])

    assert result.estimated_call_count == len(result.candidate_pairs)
    assert result.estimated_call_count == 3
