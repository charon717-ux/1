"""Unit tests for deterministic, template-based coordination suggestions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.domain.dependency_graph import build_graph_from_edges
from app.schemas.requirement_relations import (
    DependencyEdge,
    JudgmentSource,
    RelationSeverity,
    RelationType,
    RequirementIssue,
    RequirementRelation,
)
from app.schemas.semantic_conflict import (
    CoordinationSuggestion,
    CoordinationSuggestionType,
    SemanticConflictDecision,
    SemanticRelationType,
)
from app.services.coordination_suggestions import (
    generate_coordination_suggestions,
    suggestion_id_for,
)


def relation(
    relation_type: RelationType,
    *,
    source: JudgmentSource = JudgmentSource.RULE,
    ids: tuple[str, str] = ("r1", "r2"),
) -> RequirementRelation:
    return RequirementRelation(
        relation_id=f"rel-{relation_type.value}-{ids[0]}-{ids[1]}",
        relation_type=relation_type,
        requirement_ids=ids,
        explanation="test",
        severity=RelationSeverity.MEDIUM,
        confidence=0.8,
        judgment_source=source,
        rule_id="RULE_X",
    )


def gap_issue(requirement_id: str = "r1") -> RequirementIssue:
    return RequirementIssue(
        issue_id=f"issue-{requirement_id}",
        relation_type=RelationType.INFORMATION_GAP,
        requirement_id=requirement_id,
        explanation="缺少字段",
        affected_fields=["spatial_scope"],
        severity=RelationSeverity.MEDIUM,
        confidence=0.8,
        rule_id="GAP_RULE",
    )


def test_each_conflict_type_maps_to_expected_suggestion() -> None:
    cases = {
        RelationType.RESPONSIBILITY_CONFLICT: CoordinationSuggestionType.CLARIFY_RESPONSIBILITY,
        RelationType.TEMPORAL_CONFLICT: CoordinationSuggestionType.ADJUST_TIME_WINDOW,
        RelationType.SPATIAL_CONFLICT: CoordinationSuggestionType.ADJUST_SPATIAL_SCOPE,
        RelationType.RESOURCE_CONFLICT: CoordinationSuggestionType.CLARIFY_RESOURCE_ALLOCATION,
        RelationType.DEPENDENCY: CoordinationSuggestionType.ADD_PREREQUISITES,
        RelationType.DUPLICATE: CoordinationSuggestionType.ORGANIZE_CROSS_DEPARTMENT_REVIEW,
        RelationType.POLICY_CONFLICT: CoordinationSuggestionType.REQUEST_PROFESSIONAL_APPROVAL,
    }
    for rel_type, expected in cases.items():
        result = generate_coordination_suggestions(relations=[relation(rel_type)], issues=[])
        assert [s.suggestion_type for s in result] == [expected], rel_type


def test_information_gap_generates_supplement_suggestion() -> None:
    result = generate_coordination_suggestions(relations=[], issues=[gap_issue()])
    assert len(result) == 1
    assert result[0].suggestion_type is CoordinationSuggestionType.SUPPLEMENT_INFORMATION
    assert "spatial_scope" in result[0].suggested_action


def test_dependency_cycle_generates_cross_department_review() -> None:
    edges = [
        DependencyEdge(prerequisite_id="r1", dependent_id="r2", reason="t", rule_id="x"),
        DependencyEdge(prerequisite_id="r2", dependent_id="r1", reason="t", rule_id="x"),
    ]
    graph = build_graph_from_edges(["r1", "r2"], edges)
    assert graph.cycles
    result = generate_coordination_suggestions(relations=[], issues=[], dependency_graph=graph)
    assert any(
        s.suggestion_type is CoordinationSuggestionType.ORGANIZE_CROSS_DEPARTMENT_REVIEW
        for s in result
    )


def test_insufficient_information_decision_generates_supplement() -> None:
    decision = SemanticConflictDecision(
        left_requirement_id="r1",
        right_requirement_id="r2",
        relation_type=SemanticRelationType.INSUFFICIENT_INFORMATION,
        explanation="证据不足",
        confidence=0.0,
        abstained=True,
        model_name="scripted-fake",
        prompt_version="v1",
    )
    result = generate_coordination_suggestions(
        relations=[], issues=[], semantic_decisions=[decision]
    )
    assert len(result) == 1
    assert result[0].suggestion_type is CoordinationSuggestionType.SUPPLEMENT_INFORMATION
    assert result[0].generation_source == "hybrid"


def test_no_relation_decision_generates_nothing() -> None:
    decision = SemanticConflictDecision(
        left_requirement_id="r1",
        right_requirement_id="r2",
        relation_type=SemanticRelationType.NO_RELATION,
        explanation="无关联",
        confidence=0.9,
        model_name="scripted-fake",
        prompt_version="v1",
    )
    result = generate_coordination_suggestions(
        relations=[], issues=[], semantic_decisions=[decision]
    )
    assert result == []


def test_generation_source_reflects_judgment_source() -> None:
    rule_only = generate_coordination_suggestions(
        relations=[relation(RelationType.TEMPORAL_CONFLICT)], issues=[]
    )
    hybrid = generate_coordination_suggestions(
        relations=[relation(RelationType.TEMPORAL_CONFLICT, source=JudgmentSource.RULE_AND_LLM)],
        issues=[],
    )
    assert rule_only[0].generation_source == "rule_template"
    assert hybrid[0].generation_source == "hybrid"


def test_suggestions_always_require_human_confirmation_and_never_approve() -> None:
    all_types = [
        relation(t)
        for t in (
            RelationType.POLICY_CONFLICT,
            RelationType.DUPLICATE,
            RelationType.DEPENDENCY,
        )
    ]
    result = generate_coordination_suggestions(relations=all_types, issues=[gap_issue()])
    assert result
    for s in result:
        assert s.requires_human_confirmation is True
        # schema-level guard exists; sanity-check action text too
        assert "已批准" not in s.suggested_action
        assert "无需审批" not in s.suggested_action


def test_approval_language_rejected_by_schema() -> None:
    with pytest.raises(ValidationError):
        CoordinationSuggestion(
            suggestion_type=CoordinationSuggestionType.REQUEST_PROFESSIONAL_APPROVAL,
            suggested_action="该事项已批准，可直接运行。",
        )


def test_suggestion_ids_stable_and_output_deterministic() -> None:
    relations = [
        relation(RelationType.TEMPORAL_CONFLICT),
        relation(RelationType.SPATIAL_CONFLICT, ids=("r2", "r3")),
    ]
    first = generate_coordination_suggestions(relations=relations, issues=[gap_issue()])
    second = generate_coordination_suggestions(
        relations=list(reversed(relations)), issues=[gap_issue()]
    )
    assert [s.suggestion_id for s in first] == [s.suggestion_id for s in second]
    sid = suggestion_id_for(
        suggestion_type=CoordinationSuggestionType.ADJUST_TIME_WINDOW,
        related_ids=[relations[0].relation_id],
    )
    assert sid in {s.suggestion_id for s in first}


def test_duplicate_findings_deduplicated() -> None:
    r = relation(RelationType.TEMPORAL_CONFLICT)
    result = generate_coordination_suggestions(relations=[r, r], issues=[])
    assert len(result) == 1
