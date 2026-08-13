from __future__ import annotations

from datetime import date, time
from typing import Any

import pytest

from app.domain.conflict_rules import (
    DeterministicConflictEngine,
    RuleEvaluationError,
    build_default_engine,
    default_issue_rules,
    default_rules,
    deferred_checks,
)
from app.domain.conflict_rules.dependency import (
    DependencyDataShareRequiresAuthorizationRule,
    DependencyExplicitReferenceRule,
    DependencyOperationRequiresEmergencyPlanRule,
    DependencyOperationRequiresSiteRule,
)
from app.domain.conflict_rules.duplicate import (
    DuplicateExactNormalizedRule,
    DuplicateHighFieldOverlapRule,
)
from app.domain.conflict_rules.information_gap import (
    InformationGapPolicyEvidenceRule,
    InformationGapResourceIdentityRule,
    InformationGapResponsibilityRule,
    InformationGapSpatialRule,
    InformationGapTemporalRule,
)
from app.domain.conflict_rules.policy import (
    PolicyAllowProhibitConflictRule,
    PolicyRequirementMissingEvidenceRule,
)
from app.domain.conflict_rules.resource import (
    ResourceExclusiveDoubleBookingRule,
    ResourceIncompatibleUseRule,
)
from app.domain.conflict_rules.responsibility import (
    ResponsibilityApprovalOwnershipConflictRule,
    ResponsibilityMissingLeadRule,
    ResponsibilityMultipleExclusiveLeadsRule,
)
from app.domain.conflict_rules.spatial import (
    SpatialAllowProhibitOverlapRule,
    SpatialExclusiveUseOverlapRule,
    SpatialRequiredExcludedOverlapRule,
)
from app.domain.conflict_rules.temporal import (
    TemporalActiveOverlapRule,
    TemporalAllowProhibitOverlapRule,
    TemporalPrerequisiteOrderViolationRule,
    TemporalSharedExclusiveResourceOverlapRule,
)
from app.schemas.requirement_analysis import (
    NormalizedRequirement,
    PolicyConstraint,
    PolicyConstraintKind,
    RequirementAction,
    ResourceClaim,
    ResourceUsageMode,
    SpatialScope,
    TimeWindow,
)
from app.schemas.requirement_relations import (
    RelationSeverity,
    RelationType,
    RequirementRelation,
)


def make_req(requirement_id: str, **overrides: Any) -> NormalizedRequirement:
    payload: dict[str, Any] = {
        "requirement_id": requirement_id,
        "source_requirement_id": requirement_id,
        "department": "部门A",
        "raw_text": "测试需求文本",
    }
    payload.update(overrides)
    return NormalizedRequirement(**payload)


def window(
    start: date | None = None,
    end: date | None = None,
    start_clock: time | None = None,
    end_clock: time | None = None,
) -> TimeWindow:
    return TimeWindow(start_date=start, end_date=end, start_time=start_clock, end_time=end_clock)


JAN_JUN = window(date(2026, 1, 1), date(2026, 6, 30))
MAR_APR = window(date(2026, 3, 1), date(2026, 4, 30))
SEP_OCT = window(date(2026, 9, 1), date(2026, 10, 31))


class TestDuplicateRules:
    def test_exact_normalized_duplicate_fires(self) -> None:
        left = make_req(
            "req-a",
            action=RequirementAction.OPERATE,
            object_name="河道",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
        )
        right = make_req(
            "req-b",
            department="部门B",
            action=RequirementAction.OPERATE,
            object_name="河道",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
        )
        relations = DuplicateExactNormalizedRule().evaluate(left, right)
        assert len(relations) == 1
        relation = relations[0]
        assert relation.relation_type is RelationType.DUPLICATE
        assert relation.requirement_ids == ("req-a", "req-b")
        assert relation.confidence == 0.95
        assert not relation.requires_human_review

    def test_exact_duplicate_requires_same_areas(self) -> None:
        left = make_req(
            "req-a",
            action=RequirementAction.OPERATE,
            object_name="河道",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
        )
        right = make_req(
            "req-b",
            action=RequirementAction.OPERATE,
            object_name="河道",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-b"})),
        )
        assert DuplicateExactNormalizedRule().evaluate(left, right) == []

    def test_same_aircraft_and_area_but_different_tasks_are_not_duplicates(self) -> None:
        left = make_req(
            "req-a",
            action=RequirementAction.OPERATE,
            object_name="无人机",
            raw_text="公安部门无人机巡查任务\n执行无人机巡查任务",
            spatial_scope=SpatialScope(region_codes=frozenset({"unknown"})),
        )
        right = make_req(
            "req-b",
            action=RequirementAction.OPERATE,
            object_name="无人机",
            raw_text="无人机配送任务\n无人机配送",
            spatial_scope=SpatialScope(region_codes=frozenset({"unknown"})),
        )

        assert DuplicateExactNormalizedRule().evaluate(left, right) == []

    def test_unknown_action_never_duplicates(self) -> None:
        left = make_req("req-a", object_name="河道")
        right = make_req("req-b", object_name="河道")
        assert DuplicateExactNormalizedRule().evaluate(left, right) == []

    def test_high_field_overlap_flags_for_review(self) -> None:
        left = make_req(
            "req-a",
            action=RequirementAction.OPERATE,
            object_name="河道巡查",
            scenario_type="urban_governance",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
            constraints=frozenset({"夜间禁飞", "限高120米"}),
        )
        right = make_req(
            "req-b",
            action=RequirementAction.OPERATE,
            object_name="河道巡查",
            scenario_type="urban_governance",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a", "region-b"})),
            constraints=frozenset({"夜间禁飞", "限高120米"}),
        )
        relations = DuplicateHighFieldOverlapRule().evaluate(left, right)
        assert len(relations) == 1
        assert relations[0].requires_human_review
        assert relations[0].evidence_values["overlap_score"] >= 0.8

    def test_low_overlap_does_not_fire(self) -> None:
        left = make_req(
            "req-a",
            action=RequirementAction.OPERATE,
            object_name="河道巡查",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
        )
        right = make_req(
            "req-b",
            action=RequirementAction.OPERATE,
            object_name="桥梁巡检",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-c"})),
        )
        assert DuplicateHighFieldOverlapRule().evaluate(left, right) == []


class TestTemporalRules:
    def test_allow_prohibit_overlap_fires(self) -> None:
        prohibit = make_req(
            "req-a",
            action=RequirementAction.PROHIBIT,
            object_name="城东空域",
            time_window=JAN_JUN,
        )
        operate = make_req(
            "req-b",
            action=RequirementAction.OPERATE,
            object_name="城东空域",
            time_window=MAR_APR,
        )
        relations = TemporalAllowProhibitOverlapRule().evaluate(prohibit, operate)
        assert len(relations) == 1
        assert relations[0].severity is RelationSeverity.HIGH
        assert relations[0].evidence_values["prohibiting_id"] == "req-a"

    def test_disjoint_time_does_not_fire(self) -> None:
        prohibit = make_req(
            "req-a",
            action=RequirementAction.PROHIBIT,
            object_name="城东空域",
            time_window=JAN_JUN,
        )
        operate = make_req(
            "req-b",
            action=RequirementAction.OPERATE,
            object_name="城东空域",
            time_window=SEP_OCT,
        )
        assert TemporalAllowProhibitOverlapRule().evaluate(prohibit, operate) == []

    def test_unknown_time_does_not_fire_temporal_rule(self) -> None:
        prohibit = make_req("req-a", action=RequirementAction.PROHIBIT, object_name="城东空域")
        operate = make_req("req-b", action=RequirementAction.OPERATE, object_name="城东空域")
        assert TemporalAllowProhibitOverlapRule().evaluate(prohibit, operate) == []

    def test_shared_exclusive_resource_overlap(self) -> None:
        left = make_req(
            "req-a",
            time_window=JAN_JUN,
            resources=[
                ResourceClaim(
                    resource_type="起降场",
                    resource_id="site-01",
                    usage_mode=ResourceUsageMode.EXCLUSIVE,
                )
            ],
        )
        right = make_req(
            "req-b",
            time_window=MAR_APR,
            resources=[
                ResourceClaim(
                    resource_type="起降场",
                    resource_id="site-01",
                    usage_mode=ResourceUsageMode.SHARED,
                )
            ],
        )
        relations = TemporalSharedExclusiveResourceOverlapRule().evaluate(left, right)
        assert len(relations) == 1
        assert relations[0].evidence_values["resource_id"] == "site-01"

    def test_prerequisite_order_violation(self) -> None:
        prerequisite = make_req(
            "req-a",
            action=RequirementAction.BUILD,
            time_window=window(date(2026, 1, 1), date(2026, 5, 31)),
        )
        dependent = make_req(
            "req-b",
            action=RequirementAction.OPERATE,
            prerequisites=frozenset({"req-a"}),
            time_window=window(date(2026, 3, 1), date(2026, 12, 31)),
        )
        relations = TemporalPrerequisiteOrderViolationRule().evaluate(prerequisite, dependent)
        assert len(relations) == 1
        assert relations[0].evidence_values["dependent_id"] == "req-b"

    def test_correct_order_does_not_fire(self) -> None:
        prerequisite = make_req("req-a", time_window=window(date(2026, 1, 1), date(2026, 3, 31)))
        dependent = make_req(
            "req-b",
            prerequisites=frozenset({"req-a"}),
            time_window=window(date(2026, 4, 1), date(2026, 12, 31)),
        )
        assert TemporalPrerequisiteOrderViolationRule().evaluate(prerequisite, dependent) == []


class TestTemporalActiveOverlapRule:
    def _operate(
        self,
        rid: str,
        region: str,
        start_clock: time,
        end_clock: time,
        *,
        altitude: str = "100-130米",
        description: str | None = None,
    ) -> NormalizedRequirement:
        return make_req(
            rid,
            action=RequirementAction.OPERATE,
            object_name="无人机",
            spatial_scope=SpatialScope(
                region_codes=frozenset({region}),
                named_areas=frozenset(),
                excluded_areas=frozenset(),
                exclusive_use=False,
                description=description,
            ),
            time_window=window(start_clock=start_clock, end_clock=end_clock),
            constraints=frozenset({altitude}),
        )

    def test_same_region_and_overlapping_time_fires(self) -> None:
        police = self._operate("police", "历下区", time(9, 0), time(11, 0))
        logistics = self._operate("logistics", "历下区", time(10, 0), time(12, 0))
        relations = TemporalActiveOverlapRule().evaluate(police, logistics)
        assert len(relations) == 1
        assert relations[0].rule_id == "TEMPORAL_ACTIVE_OVERLAP"
        assert relations[0].relation_type is RelationType.TEMPORAL_CONFLICT
        assert "重叠" in relations[0].explanation
        assert relations[0].evidence_values["left_window"]["start_time"] == "09:00:00"

    def test_disjoint_time_does_not_fire(self) -> None:
        police = self._operate("police", "历下区", time(9, 0), time(11, 0))
        logistics = self._operate("logistics", "历下区", time(14, 0), time(16, 0))
        assert TemporalActiveOverlapRule().evaluate(police, logistics) == []

    def test_different_region_does_not_fire(self) -> None:
        police = self._operate("police", "历下区", time(9, 0), time(11, 0))
        logistics = self._operate("logistics", "高新区", time(10, 0), time(12, 0))
        assert TemporalActiveOverlapRule().evaluate(police, logistics) == []

    def test_disjoint_altitude_does_not_form_operational_conflict(self) -> None:
        police = self._operate("police", "历下区", time(9, 0), time(11, 0))
        logistics = self._operate(
            "logistics", "历下区", time(10, 0), time(12, 0), altitude="80米以下"
        )
        assert TemporalActiveOverlapRule().evaluate(police, logistics) == []

    def test_recording_scenario_fires_from_same_area_reference(self) -> None:
        police = self._operate(
            "police",
            "unknown",
            time(9, 0),
            time(11, 0),
            description="济南市某低空应用示范区域",
        )
        logistics = self._operate(
            "logistics",
            "unknown",
            time(10, 0),
            time(12, 0),
            altitude="120米以下",
            description="同一低空应用示范区域",
        )

        relations = TemporalActiveOverlapRule().evaluate(police, logistics)

        assert len(relations) == 1
        assert relations[0].conflicting_fields == [
            "constraints.altitude",
            "spatial_scope",
            "time_window",
        ]
        assert relations[0].evidence_values["altitude_overlap"] is True

    def test_unknown_time_never_fires(self) -> None:
        police = self._operate("police", "历下区", time(9, 0), time(11, 0))
        logistics = self._operate("logistics", "历下区", time(10, 0), time(12, 0))
        logistics.time_window = None
        assert TemporalActiveOverlapRule().evaluate(police, logistics) == []

    def test_prohibit_pair_does_not_fire(self) -> None:
        prohibit = make_req("req-a", action=RequirementAction.PROHIBIT)
        operate = self._operate("req-b", "历下区", time(9, 0), time(11, 0))
        assert TemporalActiveOverlapRule().evaluate(prohibit, operate) == []


class TestSpatialRules:
    def test_allow_prohibit_overlap_with_unknown_time_needs_review(self) -> None:
        prohibit = make_req(
            "req-a",
            action=RequirementAction.PROHIBIT,
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
        )
        build = make_req(
            "req-b",
            action=RequirementAction.BUILD,
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
        )
        relations = SpatialAllowProhibitOverlapRule().evaluate(prohibit, build)
        assert len(relations) == 1
        assert relations[0].requires_human_review

    def test_disjoint_time_suppresses_spatial_conflict(self) -> None:
        prohibit = make_req(
            "req-a",
            action=RequirementAction.PROHIBIT,
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
            time_window=JAN_JUN,
        )
        build = make_req(
            "req-b",
            action=RequirementAction.BUILD,
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
            time_window=SEP_OCT,
        )
        assert SpatialAllowProhibitOverlapRule().evaluate(prohibit, build) == []

    def test_required_area_in_excluded_fires_directionally(self) -> None:
        requiring = make_req(
            "req-a",
            spatial_scope=SpatialScope(named_areas=frozenset({"江北片区"})),
        )
        excluding = make_req(
            "req-b",
            spatial_scope=SpatialScope(excluded_areas=frozenset({"江北"})),
        )
        relations = SpatialRequiredExcludedOverlapRule().evaluate(requiring, excluding)
        assert len(relations) == 1
        assert relations[0].evidence_values["requiring_id"] == "req-a"
        assert relations[0].evidence_values["overlapping_areas"] == ["江北片区"]

    def test_exclusive_use_overlap(self) -> None:
        exclusive = make_req(
            "req-a",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"}), exclusive_use=True),
            time_window=JAN_JUN,
        )
        other = make_req(
            "req-b",
            spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
            time_window=MAR_APR,
        )
        relations = SpatialExclusiveUseOverlapRule().evaluate(exclusive, other)
        assert len(relations) == 1
        assert relations[0].evidence_values["exclusive_requirement_ids"] == ["req-a"]
        assert not relations[0].requires_human_review


class TestResourceRules:
    def test_double_booking_with_unknown_time_needs_review(self) -> None:
        claim = ResourceClaim(
            resource_type="起降场",
            resource_id="site-01",
            usage_mode=ResourceUsageMode.EXCLUSIVE,
        )
        left = make_req("req-a", resources=[claim])
        right = make_req("req-b", resources=[claim])
        relations = ResourceExclusiveDoubleBookingRule().evaluate(left, right)
        assert len(relations) == 1
        assert relations[0].severity is RelationSeverity.CRITICAL
        assert relations[0].requires_human_review

    def test_double_booking_suppressed_by_disjoint_time(self) -> None:
        claim = ResourceClaim(
            resource_type="起降场",
            resource_id="site-01",
            usage_mode=ResourceUsageMode.EXCLUSIVE,
        )
        left = make_req("req-a", resources=[claim], time_window=JAN_JUN)
        right = make_req("req-b", resources=[claim], time_window=SEP_OCT)
        assert ResourceExclusiveDoubleBookingRule().evaluate(left, right) == []

    def test_incompatible_use_flags_for_review(self) -> None:
        left = make_req(
            "req-a",
            resources=[
                ResourceClaim(
                    resource_type="通信频段",
                    resource_id="band-01",
                    usage_mode=ResourceUsageMode.SHARED,
                    purpose="物流航线通信",
                )
            ],
        )
        right = make_req(
            "req-b",
            resources=[
                ResourceClaim(
                    resource_type="通信频段",
                    resource_id="band-01",
                    usage_mode=ResourceUsageMode.SHARED,
                    purpose="应急救援通信",
                )
            ],
        )
        relations = ResourceIncompatibleUseRule().evaluate(left, right)
        assert len(relations) == 1
        assert relations[0].requires_human_review


class TestResponsibilityRules:
    def test_multiple_exclusive_leads(self) -> None:
        left = make_req(
            "req-a",
            department="交通部门",
            scenario_type="低空物流",
            exclusive_lead=True,
        )
        right = make_req(
            "req-b",
            department="公安部门",
            scenario_type="低空物流",
            exclusive_lead=True,
        )
        relations = ResponsibilityMultipleExclusiveLeadsRule().evaluate(left, right)
        assert len(relations) == 1
        assert relations[0].requires_human_review

    def test_same_department_does_not_conflict(self) -> None:
        left = make_req(
            "req-a", department="交通部门", scenario_type="低空物流", exclusive_lead=True
        )
        right = make_req(
            "req-b", department="交通部门", scenario_type="低空物流", exclusive_lead=True
        )
        assert ResponsibilityMultipleExclusiveLeadsRule().evaluate(left, right) == []

    def test_approval_ownership_conflict(self) -> None:
        left = make_req(
            "req-a",
            department="交通部门",
            object_name="起降场审批",
            claims_sole_approval=True,
        )
        right = make_req(
            "req-b",
            department="住建部门",
            object_name="起降场审批",
            claims_sole_approval=True,
        )
        relations = ResponsibilityApprovalOwnershipConflictRule().evaluate(left, right)
        assert len(relations) == 1

    def test_missing_lead_issue(self) -> None:
        requirement = make_req(
            "req-a",
            responsible_departments=frozenset(),
            requires_formal_outcome=True,
        )
        issues = ResponsibilityMissingLeadRule().evaluate_single(requirement)
        assert len(issues) == 1
        assert issues[0].severity is RelationSeverity.HIGH

    def test_no_issue_when_lead_present(self) -> None:
        requirement = make_req(
            "req-a",
            responsible_departments=frozenset({"交通部门"}),
            requires_formal_outcome=True,
        )
        assert ResponsibilityMissingLeadRule().evaluate_single(requirement) == []


class TestDependencyRules:
    def test_explicit_reference(self) -> None:
        prerequisite = make_req("req-a")
        dependent = make_req("req-b", prerequisites=frozenset({"req-a"}))
        relations = DependencyExplicitReferenceRule().evaluate(prerequisite, dependent)
        assert len(relations) == 1
        assert relations[0].evidence_values["prerequisite_id"] == "req-a"
        assert relations[0].evidence_values["dependent_id"] == "req-b"

    def test_operation_requires_site(self) -> None:
        build = make_req("req-a", action=RequirementAction.BUILD, object_name="城东起降场")
        operate = make_req("req-b", action=RequirementAction.OPERATE, object_name="城东起降场")
        relations = DependencyOperationRequiresSiteRule().evaluate(build, operate)
        assert len(relations) == 1
        assert relations[0].evidence_values["prerequisite_id"] == "req-a"

    def test_operation_requires_emergency_plan(self) -> None:
        plan = make_req("req-a", action=RequirementAction.REQUIRE, object_name="低空飞行应急预案")
        operate = make_req(
            "req-b",
            action=RequirementAction.OPERATE,
            prerequisites=frozenset({"低空飞行应急预案"}),
        )
        relations = DependencyOperationRequiresEmergencyPlanRule().evaluate(plan, operate)
        assert len(relations) == 1
        assert relations[0].evidence_values["dependent_id"] == "req-b"

    def test_data_share_requires_authorization(self) -> None:
        authorization = make_req(
            "req-a", action=RequirementAction.REQUIRE, object_name="数据共享授权"
        )
        share = make_req(
            "req-b",
            action=RequirementAction.SHARE,
            prerequisites=frozenset({"数据共享授权"}),
        )
        relations = DependencyDataShareRequiresAuthorizationRule().evaluate(authorization, share)
        assert len(relations) == 1
        assert relations[0].evidence_values["prerequisite_id"] == "req-a"


class TestPolicyRules:
    def test_allow_prohibit_conflict_on_same_subject(self) -> None:
        left = make_req(
            "req-a",
            policy_constraints=[
                PolicyConstraint(
                    constraint_id="pc-1",
                    kind=PolicyConstraintKind.MUST,
                    subject="夜间飞行",
                    evidence_available=True,
                )
            ],
        )
        right = make_req(
            "req-b",
            policy_constraints=[
                PolicyConstraint(
                    constraint_id="pc-2",
                    kind=PolicyConstraintKind.PROHIBIT,
                    subject="夜间飞行",
                    evidence_available=True,
                )
            ],
        )
        relations = PolicyAllowProhibitConflictRule().evaluate(left, right)
        assert len(relations) == 1
        assert relations[0].severity is RelationSeverity.CRITICAL

    def test_different_subjects_do_not_conflict(self) -> None:
        left = make_req(
            "req-a",
            policy_constraints=[
                PolicyConstraint(
                    constraint_id="pc-1",
                    kind=PolicyConstraintKind.MUST,
                    subject="夜间飞行",
                )
            ],
        )
        right = make_req(
            "req-b",
            policy_constraints=[
                PolicyConstraint(
                    constraint_id="pc-2",
                    kind=PolicyConstraintKind.PROHIBIT,
                    subject="载人飞行",
                )
            ],
        )
        assert PolicyAllowProhibitConflictRule().evaluate(left, right) == []

    def test_hard_constraint_missing_evidence(self) -> None:
        requirement = make_req(
            "req-a",
            policy_constraints=[
                PolicyConstraint(
                    constraint_id="pc-1",
                    kind=PolicyConstraintKind.PROHIBIT,
                    subject="夜间飞行",
                    evidence_available=False,
                )
            ],
        )
        issues = PolicyRequirementMissingEvidenceRule().evaluate_single(requirement)
        assert len(issues) == 1
        assert issues[0].requires_human_review


class TestInformationGapRules:
    def test_spatial_gap(self) -> None:
        requirement = make_req("req-a")
        issues = InformationGapSpatialRule().evaluate_single(requirement)
        assert len(issues) == 1
        assert issues[0].relation_type is RelationType.INFORMATION_GAP

    def test_no_spatial_gap_with_region(self) -> None:
        requirement = make_req(
            "req-a", spatial_scope=SpatialScope(region_codes=frozenset({"region-a"}))
        )
        assert InformationGapSpatialRule().evaluate_single(requirement) == []

    def test_temporal_gap(self) -> None:
        requirement = make_req("req-a", time_window=TimeWindow())
        assert len(InformationGapTemporalRule().evaluate_single(requirement)) == 1

    def test_resource_identity_gap(self) -> None:
        requirement = make_req("req-a", resources=[ResourceClaim(resource_type="起降场")])
        issues = InformationGapResourceIdentityRule().evaluate_single(requirement)
        assert len(issues) == 1
        assert issues[0].evidence_values["resource_types_without_id"] == ["起降场"]

    def test_responsibility_gap_partition(self) -> None:
        informal = make_req("req-a", responsible_departments=frozenset())
        formal = make_req(
            "req-b",
            responsible_departments=frozenset(),
            requires_formal_outcome=True,
        )
        assert len(InformationGapResponsibilityRule().evaluate_single(informal)) == 1
        # The formal case belongs to RESPONSIBILITY_MISSING_LEAD, not this rule.
        assert InformationGapResponsibilityRule().evaluate_single(formal) == []

    def test_soft_policy_evidence_gap(self) -> None:
        requirement = make_req(
            "req-a",
            policy_constraints=[
                PolicyConstraint(
                    constraint_id="pc-1",
                    kind=PolicyConstraintKind.SHOULD,
                    subject="噪声控制",
                    evidence_available=False,
                )
            ],
        )
        issues = InformationGapPolicyEvidenceRule().evaluate_single(requirement)
        assert len(issues) == 1


class _AlwaysFailRule:
    rule_id = "ALWAYS_FAIL"
    relation_type = RelationType.DUPLICATE
    description = "test-only failing rule"

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]:
        raise ValueError("boom")


class TestEngine:
    def _sample_requirements(self) -> list[NormalizedRequirement]:
        return [
            make_req(
                "req-a",
                action=RequirementAction.PROHIBIT,
                object_name="城东空域",
                spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
                time_window=JAN_JUN,
            ),
            make_req(
                "req-b",
                department="部门B",
                action=RequirementAction.OPERATE,
                object_name="城东空域",
                spatial_scope=SpatialScope(region_codes=frozenset({"region-a"})),
                time_window=MAR_APR,
            ),
            make_req(
                "req-c",
                department="部门C",
                action=RequirementAction.BUILD,
                object_name="城东起降场",
            ),
        ]

    def test_analysis_is_deterministic(self) -> None:
        requirements = self._sample_requirements()
        first_relations, first_issues = build_default_engine().analyze(requirements)
        second_relations, second_issues = build_default_engine().analyze(
            list(reversed(requirements))
        )
        assert [r.model_dump() for r in first_relations] == [
            r.model_dump() for r in second_relations
        ]
        assert [i.model_dump() for i in first_issues] == [i.model_dump() for i in second_issues]

    def test_duplicate_relations_are_removed(self) -> None:
        rule = TemporalAllowProhibitOverlapRule()
        engine = DeterministicConflictEngine(rules=[rule, rule])
        relations, _ = engine.analyze(self._sample_requirements()[:2])
        assert len(relations) == 1
        assert engine.stats.duplicates_removed == 1

    def test_rule_failure_raises_with_rule_id(self) -> None:
        engine = DeterministicConflictEngine(rules=[_AlwaysFailRule()])
        with pytest.raises(RuleEvaluationError) as excinfo:
            engine.analyze(self._sample_requirements()[:2])
        assert excinfo.value.rule_id == "ALWAYS_FAIL"

    def test_rule_failure_can_be_isolated(self) -> None:
        engine = DeterministicConflictEngine(rules=[_AlwaysFailRule()], raise_on_rule_error=False)
        relations, _ = engine.analyze(self._sample_requirements()[:2])
        assert relations == []
        assert engine.stats.rule_errors == ["ALWAYS_FAIL"]

    def test_relations_are_explainable(self) -> None:
        relations, issues = build_default_engine().analyze(self._sample_requirements())
        for relation in relations:
            assert relation.rule_id
            assert relation.explanation
            assert relation.evidence_values
            assert relation.relation_id.startswith("rel-")
        for issue in issues:
            assert issue.rule_id
            assert issue.explanation
            assert issue.issue_id.startswith("iss-")


class TestRegistry:
    def test_at_least_fifteen_pairwise_rules_enabled(self) -> None:
        rules = default_rules()
        assert len(rules) >= 15
        assert len({rule.rule_id for rule in rules}) == len(rules)

    def test_issue_rules_registered(self) -> None:
        issue_rules = default_issue_rules()
        assert len(issue_rules) == 7
        assert len({rule.rule_id for rule in issue_rules}) == len(issue_rules)

    def test_capacity_check_is_honestly_deferred(self) -> None:
        deferred = deferred_checks()
        assert any(check.rule_id == "RESOURCE_CAPACITY_EXCEEDED" for check in deferred)
        enabled_ids = {rule.rule_id for rule in default_rules()} | {
            rule.rule_id for rule in default_issue_rules()
        }
        assert "RESOURCE_CAPACITY_EXCEEDED" not in enabled_ids
