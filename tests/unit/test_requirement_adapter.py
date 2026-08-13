from __future__ import annotations

import pytest

from app.domain.requirement_adapter import (
    normalize_action,
    normalize_requirement_draft,
    normalize_requirement_drafts,
    parse_frequency,
)
from app.schemas.domain import (
    DataClassification,
    ProvenanceType,
    RequirementDraft,
    SourceType,
    TraceableValue,
)
from app.schemas.requirement_analysis import RequirementAction


def traced(
    value: str,
    provenance: ProvenanceType = ProvenanceType.USER_PROVIDED,
) -> TraceableValue[str]:
    return TraceableValue[str](value=value, provenance=provenance)


def make_draft(**overrides: object) -> RequirementDraft:
    payload: dict[str, object] = {
        "title": traced("河道无人机巡查运营需求"),
        "source_type": SourceType.CHAT,
        "department_alias": traced("水务部门"),
        "jurisdiction_id": traced("region-a"),
        "scenario_type": traced("urban_governance"),
        "business_problem": traced("人工巡查覆盖不足"),
        "data_classification": DataClassification.SYNTHETIC,
    }
    payload.update(overrides)
    return RequirementDraft(**payload)


class TestNormalizeAction:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("禁止在城东空域飞行", RequirementAction.PROHIBIT),
            ("限制夜间飞行频次", RequirementAction.RESTRICT),
            ("必须配备应急预案", RequirementAction.REQUIRE),
            ("新建起降场", RequirementAction.BUILD),
            ("开展河道巡查运营", RequirementAction.OPERATE),
            ("共享巡查影像数据", RequirementAction.SHARE),
            ("允许试点飞行", RequirementAction.ALLOW),
            ("完全无关文本", RequirementAction.UNKNOWN),
        ],
    )
    def test_finite_vocabulary(self, text: str, expected: RequirementAction) -> None:
        assert normalize_action(text) is expected

    def test_prohibit_wins_over_allow(self) -> None:
        assert normalize_action("允许白天飞行但禁止夜间飞行") is RequirementAction.PROHIBIT

    @pytest.mark.parametrize("text", ["执行无人机巡查任务", "无人机配送任务"])
    def test_operational_task_phrases_map_to_operate(self, text: str) -> None:
        assert normalize_action(text) is RequirementAction.OPERATE


class TestParseFrequency:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("每天2次", (2.0, "per_day")),
            ("每日1次", (1.0, "per_day")),
            ("每周三次", (3.0, "per_week")),
            ("每月10次", (10.0, "per_month")),
            ("每年 一 次", (1.0, "per_year")),
        ],
    )
    def test_supported_expressions(self, text: str, expected: tuple[float, str]) -> None:
        assert parse_frequency(text) == expected

    @pytest.mark.parametrize("text", ["不定期", "每两周1次", "每天0次", "视情况而定"])
    def test_unsupported_expressions_return_none(self, text: str) -> None:
        assert parse_frequency(text) is None


class TestNormalizeDraft:
    def test_basic_mapping(self) -> None:
        draft = make_draft(
            objectives=[traced("提升巡查时效")],
            task_objects=[traced("河道")],
            frequency=traced("每周2次"),
            expected_outputs=[traced("问题处置工单")],
            stakeholders=[traced("水务部门"), traced("城管部门")],
            constraints=[traced("夜间禁飞")],
        )
        normalized = normalize_requirement_draft(draft)

        assert normalized.requirement_id == str(draft.id)
        assert normalized.department == "水务部门"
        assert normalized.action is RequirementAction.OPERATE
        assert normalized.object_name == "河道"
        assert normalized.spatial_scope is not None
        assert normalized.spatial_scope.region_codes == frozenset({"region-a"})
        assert normalized.operating_frequency == 2.0
        assert normalized.frequency_unit == "per_week"
        assert normalized.requires_formal_outcome is True  # 处置
        assert normalized.collaborating_departments == frozenset({"城管部门"})
        assert normalized.constraints == frozenset({"夜间禁飞"})

    def test_missing_fields_are_documented_not_guessed(self) -> None:
        draft = make_draft(title=traced("一条模糊的想法"))
        normalized = normalize_requirement_draft(draft)

        assert normalized.action is RequirementAction.UNKNOWN
        assert "action" in normalized.missing_fields
        assert "object_name" in normalized.missing_fields
        assert "time_window" in normalized.missing_fields
        assert "operating_frequency" in normalized.missing_fields
        assert "spatial_scope.named_areas" in normalized.missing_fields
        assert normalized.time_window is None
        assert normalized.resources == []

    def test_action_supplemented_from_business_problem(self) -> None:
        # The interview extraction often puts the operation verb in the
        # business problem ("开展无人机巡查") while the title stays a noun
        # phrase ("无人机巡查任务"). The adapter must resolve OPERATE from it.
        draft = make_draft(
            title=traced("无人机巡查任务"),
            business_problem=traced("开展无人机巡查"),
        )
        normalized = normalize_requirement_draft(draft)
        assert normalized.action is RequirementAction.OPERATE
        assert "action" not in normalized.missing_fields

    def test_known_action_is_never_overridden_by_business_problem(self) -> None:
        # A title that already resolves to an action must not be re-classified
        # by a conflicting verb in the business problem.
        draft = make_draft(
            title=traced("允许试点飞行"),
            business_problem=traced("禁止在敏感区域飞行"),
        )
        normalized = normalize_requirement_draft(draft)
        assert normalized.action is RequirementAction.ALLOW

    def test_unparseable_frequency_is_recorded_as_missing(self) -> None:
        draft = make_draft(frequency=traced("视天气情况"))
        normalized = normalize_requirement_draft(draft)
        assert normalized.operating_frequency is None
        assert "operating_frequency" in normalized.missing_fields

    def test_batch_output_sorted_by_requirement_id(self) -> None:
        drafts = [make_draft(), make_draft(), make_draft()]
        normalized = normalize_requirement_drafts(drafts)
        ids = [item.requirement_id for item in normalized]
        assert ids == sorted(ids)

    def test_adapter_is_deterministic(self) -> None:
        draft = make_draft(
            objectives=[traced("提升巡查时效")],
            task_objects=[traced("河道")],
        )
        first = normalize_requirement_draft(draft)
        second = normalize_requirement_draft(draft)
        assert first.model_dump() == second.model_dump()
