"""Duplicate detection rules (deterministic, field-based)."""

from __future__ import annotations

from app.domain.comparison import (
    field_overlap_score,
    normalize_name,
    normalized_names_match,
)
from app.domain.conflict_rules.base import build_relation
from app.schemas.requirement_analysis import NormalizedRequirement, RequirementAction
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementRelation,
)


def _normalized_area_names(requirement: NormalizedRequirement) -> frozenset[str]:
    scope = requirement.spatial_scope
    if scope is None:
        return frozenset()
    names = {normalize_name(name) for name in scope.named_areas}
    names |= set(scope.region_codes)
    return frozenset(names)


class DuplicateExactNormalizedRule:
    """Same action + same normalized object + same normalized spatial names."""

    rule_id = "DUPLICATE_EXACT_NORMALIZED"
    relation_type = RelationType.DUPLICATE
    description = "动作、对象名称与空间范围（标准化后）完全一致的重复需求"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        if left.action is RequirementAction.UNKNOWN:
            return []
        if left.action is not right.action:
            return []
        if not normalized_names_match(left.object_name, right.object_name):
            return []
        left_areas = _normalized_area_names(left)
        right_areas = _normalized_area_names(right)
        if not left_areas or left_areas != right_areas:
            return []
        return [
            build_relation(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                left=left,
                right=right,
                conflicting_fields=["action", "object_name", "spatial_scope"],
                explanation=(
                    f"两条需求的动作（{left.action.value}）、对象"
                    f"（{left.object_name}）与空间范围在标准化后完全一致，"
                    "判定为重复需求。"
                ),
                severity=RelationSeverity.MEDIUM,
                confidence=0.95,
                evidence_values={
                    "action": left.action.value,
                    "object_name_left": left.object_name,
                    "object_name_right": right.object_name,
                    "normalized_areas": sorted(left_areas),
                },
                requires_human_review=False,
            )
        ]


class DuplicateHighFieldOverlapRule:
    """Same action + high Jaccard overlap on descriptive field sets."""

    rule_id = "DUPLICATE_HIGH_FIELD_OVERLAP"
    relation_type = RelationType.DUPLICATE
    description = "动作一致且关键字段集合高度重叠的疑似重复需求"

    overlap_threshold = 0.8

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        if left.action is RequirementAction.UNKNOWN:
            return []
        if left.action is not right.action:
            return []
        left_fields = self._field_set(left)
        right_fields = self._field_set(right)
        score = field_overlap_score(left_fields, right_fields)
        if score < self.overlap_threshold:
            return []
        # Exact duplicates are reported by DUPLICATE_EXACT_NORMALIZED.
        if (
            normalized_names_match(left.object_name, right.object_name)
            and _normalized_area_names(left)
            and _normalized_area_names(left) == _normalized_area_names(right)
        ):
            return []
        return [
            build_relation(
                rule_id=self.rule_id,
                relation_type=self.relation_type,
                left=left,
                right=right,
                conflicting_fields=["action", "object_name", "spatial_scope", "constraints"],
                explanation=(
                    f"两条需求动作一致（{left.action.value}），关键字段集合"
                    f"重叠度 {score:.2f} ≥ {self.overlap_threshold}，"
                    "疑似重复，需人工确认。"
                ),
                severity=RelationSeverity.LOW,
                confidence=0.7,
                evidence_values={
                    "action": left.action.value,
                    "overlap_score": round(score, 4),
                    "left_fields": sorted(left_fields),
                    "right_fields": sorted(right_fields),
                },
                requires_human_review=True,
            )
        ]

    @staticmethod
    def _field_set(requirement: NormalizedRequirement) -> frozenset[str]:
        items: set[str] = set()
        if requirement.object_name:
            items.add(requirement.object_name)
        if requirement.object_type:
            items.add(requirement.object_type)
        if requirement.scenario_type:
            items.add(requirement.scenario_type)
        if requirement.spatial_scope is not None:
            items |= set(requirement.spatial_scope.named_areas)
            items |= set(requirement.spatial_scope.region_codes)
        items |= set(requirement.constraints)
        return frozenset(items)
