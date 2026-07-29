"""Unit tests for the deterministic-first relation merge (phase 3)."""

from __future__ import annotations

from app.schemas.requirement_relations import (
    JudgmentSource,
    RelationSeverity,
    RelationType,
    RequirementRelation,
    deterministic_relation_id,
)
from app.schemas.semantic_conflict import (
    SemanticConflictDecision,
    SemanticRelationType,
)
from app.services.relation_merge import (
    SEMANTIC_RULE_ID,
    merge_relations,
)
from tests.helpers.semantic_fixtures import make_evidence


def rule_relation(
    *,
    relation_type: RelationType = RelationType.DUPLICATE,
    ids: tuple[str, str] = ("r1", "r2"),
    confidence: float = 0.9,
) -> RequirementRelation:
    relation_id = deterministic_relation_id(
        rule_id="RULE_X",
        relation_type=relation_type,
        requirement_ids=ids,
        conflicting_fields=[],
    )
    return RequirementRelation(
        relation_id=relation_id,
        relation_type=relation_type,
        requirement_ids=ids,
        explanation="规则识别",
        severity=RelationSeverity.MEDIUM,
        confidence=confidence,
        judgment_source=JudgmentSource.RULE,
        rule_id="RULE_X",
    )


def decision(
    *,
    relation_type: SemanticRelationType = SemanticRelationType.SEMANTIC_DUPLICATE,
    left: str = "r1",
    right: str = "r2",
    abstained: bool = False,
    confidence: float = 0.7,
    with_evidence: bool = False,
) -> SemanticConflictDecision:
    return SemanticConflictDecision(
        left_requirement_id=left,
        right_requirement_id=right,
        relation_type=relation_type,
        explanation="语义判断",
        confidence=confidence,
        evidence_refs=[make_evidence()] if with_evidence else [],
        abstained=abstained,
        model_name="scripted-fake",
        prompt_version="v1",
    )


def test_agreement_upgrades_to_rule_and_llm_without_new_relation() -> None:
    base = rule_relation()
    result = merge_relations([base], [decision(confidence=0.95)])
    assert len(result.relations) == 1
    merged = result.relations[0]
    assert merged.relation_id == base.relation_id  # id unchanged
    assert merged.judgment_source is JudgmentSource.RULE_AND_LLM
    assert merged.confidence == 0.95  # max(rule, llm)
    assert result.upgraded_relation_ids == [base.relation_id]
    assert result.added_semantic_relation_ids == []


def test_semantic_only_assertion_added_with_human_review() -> None:
    result = merge_relations([], [decision(relation_type=SemanticRelationType.OBJECTIVE_CONFLICT)])
    assert len(result.relations) == 1
    added = result.relations[0]
    assert added.relation_type is RelationType.OBJECTIVE_CONFLICT
    assert added.judgment_source is JudgmentSource.LLM
    assert added.requires_human_review is True
    assert added.rule_id == SEMANTIC_RULE_ID


def test_disagreement_keeps_deterministic_relation_untouched() -> None:
    base = rule_relation(relation_type=RelationType.TEMPORAL_CONFLICT)
    result = merge_relations(
        [base], [decision(relation_type=SemanticRelationType.SEMANTIC_DUPLICATE)]
    )
    # Rule relation survives unchanged; semantic view added separately.
    kept = [r for r in result.relations if r.relation_id == base.relation_id]
    assert kept and kept[0].judgment_source is JudgmentSource.RULE
    assert kept[0].relation_type is RelationType.TEMPORAL_CONFLICT
    added = [r for r in result.relations if r.judgment_source is JudgmentSource.LLM]
    assert added and added[0].requires_human_review is True


def test_abstained_and_no_relation_and_insufficient_produce_nothing() -> None:
    decisions = [
        decision(relation_type=SemanticRelationType.NO_RELATION),
        decision(relation_type=SemanticRelationType.INSUFFICIENT_INFORMATION),
        decision(abstained=True),
    ]
    result = merge_relations([], decisions)
    assert result.relations == []
    assert result.skipped_decisions == 3
    # insufficient information is noted, not faked as "no conflict"
    assert any("信息不足" in note for note in result.notes)


def test_policy_conflict_without_evidence_never_merged() -> None:
    # The schema validator downgrades it to insufficient_information+abstained.
    d = decision(relation_type=SemanticRelationType.POTENTIAL_POLICY_CONFLICT)
    assert d.relation_type is SemanticRelationType.INSUFFICIENT_INFORMATION
    assert d.abstained is True
    result = merge_relations([], [d])
    assert result.relations == []


def test_policy_conflict_with_evidence_is_merged() -> None:
    d = decision(relation_type=SemanticRelationType.POTENTIAL_POLICY_CONFLICT, with_evidence=True)
    result = merge_relations([], [d])
    assert len(result.relations) == 1
    assert result.relations[0].relation_type is RelationType.POLICY_CONFLICT


def test_merge_is_deterministic_and_deduplicated() -> None:
    base = rule_relation()
    decisions = [
        decision(relation_type=SemanticRelationType.IMPLICIT_DEPENDENCY),
        decision(relation_type=SemanticRelationType.IMPLICIT_DEPENDENCY),  # duplicate
    ]
    first = merge_relations([base], decisions)
    second = merge_relations([base], list(reversed(decisions)))
    assert [r.relation_id for r in first.relations] == [r.relation_id for r in second.relations]
    # duplicate semantic assertion deduplicated
    assert len(first.added_semantic_relation_ids) == 1
    assert first.skipped_decisions == 1


def test_deterministic_relations_never_deleted() -> None:
    base_a = rule_relation(ids=("r1", "r2"))
    base_b = rule_relation(relation_type=RelationType.RESOURCE_CONFLICT, ids=("r2", "r3"))
    result = merge_relations([base_a, base_b], [decision(abstained=True)])
    ids = {r.relation_id for r in result.relations}
    assert base_a.relation_id in ids and base_b.relation_id in ids
