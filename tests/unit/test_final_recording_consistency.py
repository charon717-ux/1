"""Final-recording consistency regressions (CONSISTENCY01-07).

These tests keep dimensional overlap and the deterministic engine relation in
lockstep for the final-recording scenario.
"""

from __future__ import annotations

from io import BytesIO

from docx import Document
from openpyxl import load_workbook

from app.agents.conversation_planner import ConversationDecision
from app.agents.requirement_resolver import RequirementResolver
from app.interview.deterministic_fallback import _backfill_clear_parameters
from app.schemas.agent_chat import AgentChatTurnRequest
from app.schemas.answer_context import AnswerContext, DimensionComparison
from app.schemas.atomic_fact import AtomicFact, FactType, TrackedFact
from app.schemas.conversation_state import (
    ConversationState,
    ExtractedRequirement,
    PersistedPolicyEvidence,
)
from app.schemas.interviews import ExtractedRequirementFields
from app.services.conversation_agent import (
    ConversationAgentService,
    _backfill_analysis_from_tracked_facts,
)
from app.services.delivery_export_builder import DeliveryExportBuilder
from app.services.delivery_export_excel import render_delivery_xlsx
from app.services.delivery_export_word import render_delivery_docx
from app.services.grounding_validator import GroundingValidator
from app.services.operational_consistency import (
    compare_snapshot_dimensions,
    render_history_summary,
    render_policy_answer,
)


def _normalized(
    requirement_id: str,
    department: str,
    start: str,
    end: str,
    altitude: str,
) -> dict:
    return {
        "requirement_id": requirement_id,
        "department": department,
        "time_window": {"start_time": start, "end_time": end},
        "spatial_scope": {
            "description": "济南市某低空应用示范区域",
            "named_areas": [],
            "region_codes": ["jinan"],
        },
        "constraints": [altitude],
        "raw_text": f"{department} {start}-{end} {altitude}",
    }


def _snapshot(turn: int) -> dict:
    logistics = {
        0: ("10:00", "12:00", "120米以下"),
        1: ("10:00", "12:00", "80米以下"),
        2: ("14:00", "16:00", "80米以下"),
    }[turn]
    return {
        "turn_index": turn,
        "final_status": "completed",
        "normalized_requirements": [
            _normalized("police", "公安部门", "09:00", "11:00", "100-130米"),
            _normalized("logistics", "物流部门", *logistics),
        ],
        "merged_relations": (
            [
                {
                    "relation_type": "temporal_conflict",
                    "requirement_ids": ["police", "logistics"],
                    "conflicting_fields": [
                        "constraints.altitude",
                        "spatial_scope",
                        "time_window",
                    ],
                }
            ]
            if turn == 0
            else []
        ),
        "issues": [],
        "coordination_suggestions": [],
        "engine_versions": {"deterministic_rules": "2.0.1"},
        "notes": [],
        "evidence_review": None,
    }


def _state(*, evidence: list[PersistedPolicyEvidence] | None = None) -> ConversationState:
    snapshots = [_snapshot(0), _snapshot(1), _snapshot(2)]
    return ConversationState(
        conversation_id="consistency-recording",
        turn_index=4,
        last_action="search_policy",
        original_message="检索政策依据",
        requirements=[
            ExtractedRequirement(index=0, original_text="公安部门 09:00-11:00 100-130米"),
            ExtractedRequirement(index=1, original_text="物流部门 14:00-16:00 80米以下"),
        ],
        last_analysis_snapshot=snapshots[-1],
        analysis_snapshots=snapshots,
        adopted_policy_evidence=evidence or [],
    )


def test_consistency01_turn1_three_dimension_overlap_forms_engine_relation() -> None:
    comparison = compare_snapshot_dimensions(_snapshot(0))

    assert comparison.time_overlap is True
    assert comparison.time_overlap_range == "10:00–11:00"
    assert comparison.altitude_overlap is True
    assert comparison.altitude_overlap_range == "100–120m"
    assert comparison.spatial_overlap is True
    assert comparison.composite_conflict is True
    assert comparison.composite_relation_count == 1


def test_consistency02_turn2_preserves_time_and_space_overlap() -> None:
    comparison = compare_snapshot_dimensions(_snapshot(1))

    assert comparison.time_overlap is True
    assert comparison.altitude_overlap is False
    assert comparison.spatial_overlap is True
    assert comparison.composite_conflict is False


def test_consistency03_turn3_preserves_spatial_overlap_only() -> None:
    comparison = compare_snapshot_dimensions(_snapshot(2))

    assert comparison.time_overlap is False
    assert comparison.altitude_overlap is False
    assert comparison.spatial_overlap is True
    assert comparison.composite_conflict is False


def test_consistency03_same_area_reference_is_resolved_deterministically() -> None:
    snapshot = _snapshot(2)
    snapshot["normalized_requirements"][0]["spatial_scope"] = {
        "description": "济南市某低空应用示范区区域",
        "named_areas": [],
        "region_codes": ["济南市"],
    }
    snapshot["normalized_requirements"][1]["spatial_scope"] = {
        "description": "同一低空应用示范区区域",
        "named_areas": [],
        "region_codes": ["unknown"],
    }

    comparison = compare_snapshot_dimensions(snapshot)

    assert comparison.spatial_overlap is True
    assert comparison.spatial_description == "济南市某低空应用示范区区域"


def test_consistency04_summary_is_rendered_from_structured_history() -> None:
    answer = render_history_summary(_state())

    assert "Original（原始方案）" in answer
    assert "Update 1（第一次协调修改）" in answer
    assert "Update 2（第二次协调修改）" in answer
    assert "Final（最终方案）" in answer
    assert "原始方案" in answer
    assert "10:00–12:00" in answer
    assert "100–120m" in answer
    assert "第一次协调修改" in answer and "80米以下" in answer
    assert "第二次协调修改" in answer and "14:00–16:00" in answer
    assert "仍位于同一作业区域" in answer
    assert "综合运行冲突：未形成" in answer
    assert "空间三个维度均无重叠" not in answer


def test_consistency04_summary_uses_original_input_order_and_display_names() -> None:
    state = _state()
    for snapshot in state.analysis_snapshots:
        snapshot["normalized_requirements"].reverse()
    state.last_analysis_snapshot = state.analysis_snapshots[-1]

    answer = render_history_summary(state)
    original = answer.split("原始维度比较：", 1)[0]
    final = answer.split("Final（最终方案）：", 1)[1]

    assert original.index("公安部门无人机巡查任务") < original.index("物流部门无人机配送任务")
    assert final.index("公安部门无人机巡查任务") < final.index("物流部门无人机配送任务")


def test_policy_answer_translates_unverifiable_support_status() -> None:
    evidence = PersistedPolicyEvidence(
        evidence_id="evidence-visible-status",
        document_id="document-visible-status",
        title="济南市低空政策资料",
        evidence_summary="公开摘要。",
        support_status="unverifiable",
    )

    answer = render_policy_answer([evidence], jurisdiction="jinan")

    assert "支持状态：未直接验证支持关系。" in answer
    assert "unverifiable" not in answer


def test_policy_status_followup_uses_deterministic_display_labels() -> None:
    state = _state(
        evidence=[
            PersistedPolicyEvidence(
                evidence_id="evidence-followup-status",
                document_id="document-followup-status",
                title="济南市低空政策资料",
                evidence_summary="公开摘要。",
                support_status="unverifiable",
            )
        ]
    )
    answer = ConversationAgentService._compose_agent_answer(
        AgentChatTurnRequest(
            conversation_id=state.conversation_id,
            message="请再次说明当前政策证据的支持状态。",
            conversation_state=state,
        ),
        ConversationDecision(action="answer", answer="支持状态为 unverifiable。"),
    )

    assert "未直接验证支持关系" in answer
    assert "unverifiable" not in answer


def test_consistency01_validator_rejects_composite_conflict_invention() -> None:
    context = AnswerContext(
        current_user_message="分析两个任务",
        conclusion_status="冲突分析已完成",
        conflict_assessment_possible=True,
        conflict_detected=False,
        dimension_comparison=DimensionComparison(
            time_overlap=True,
            time_overlap_range="10:00–11:00",
            altitude_overlap=True,
            altitude_overlap_range="100–120m",
            spatial_overlap=True,
            spatial_description="同一低空应用示范区域",
            composite_conflict=False,
            composite_relation_count=0,
        ),
    )

    result = GroundingValidator().validate("系统判定存在确定性综合运行冲突。", context)
    assert result.passed is False
    assert any("综合冲突" in failure for failure in result.failures)


def test_consistency01_validator_rejects_false_policy_sufficiency() -> None:
    context = AnswerContext(
        current_user_message="分析两个任务",
        conclusion_status="冲突分析已完成",
        conflict_assessment_possible=True,
        conflict_detected=False,
        policy_evidence=[],
        policy_evidence_sufficient=False,
    )

    result = GroundingValidator().validate("本轮检索到的政策证据充分。", context)

    assert result.passed is False
    assert any("政策证据" in failure for failure in result.failures)

    for answer in (
        "政策合规性方面，现有证据足以支撑判断。",
        "政策合规性方面，当前检索到的证据足以支撑本次判断。",
        "未发现与调整后方案相抵触的适用依据。",
    ):
        assert GroundingValidator().validate(answer, context).passed is False


def test_consistency03_validator_rejects_operational_authorization() -> None:
    context = AnswerContext(
        current_user_message="重新分析",
        conclusion_status="冲突分析已完成",
        conflict_assessment_possible=True,
        conflict_detected=False,
    )

    for answer in ("调整后的方案可以按此执行。", "两项任务可以并行执行，无需额外协调。"):
        result = GroundingValidator().validate(answer, context)

        assert result.passed is False
        assert any("批准/保证" in failure for failure in result.failures)


def test_consistency03_validator_rejects_modified_parallel_execution_claim() -> None:
    context = AnswerContext(
        current_user_message="reanalyze",
        conclusion_status="analysis completed",
        conflict_assessment_possible=True,
        conflict_detected=False,
    )
    live_model_wording = (
        "\u4e24\u9879\u4efb\u52a1\u53ef\u4ee5\u5728\u5404\u81ea\u7684"
        "\u9ad8\u5ea6\u5c42\u5185\u5e76\u884c\u6267\u884c\u3002"
    )

    assert GroundingValidator().validate(live_model_wording, context).passed is False


def test_consistency04_history_altitude_diff_excludes_time_constraint() -> None:
    state = _state()
    first_update = state.analysis_snapshots[1]["normalized_requirements"][1]
    first_update["constraints"] = ["执行时间：2026-08-20 10:00-12:00", "80米以下"]

    answer = render_history_summary(state)

    assert "高度 120米以下 → 80米以下" in answer
    assert "高度 120米以下 → 执行时间" not in answer
    assert "高度 执行时间" not in answer


def test_consistency03_validator_rejects_false_spatial_resolution() -> None:
    context = AnswerContext(
        current_user_message="总结最终状态",
        conclusion_status="冲突分析已完成",
        conflict_assessment_possible=True,
        conflict_detected=False,
        dimension_comparison=DimensionComparison(
            time_overlap=False,
            altitude_overlap=False,
            spatial_overlap=True,
            spatial_description="同一低空应用示范区域",
            composite_conflict=False,
            composite_relation_count=0,
        ),
    )

    result = GroundingValidator().validate("最终时间、高度、空间均无重叠。", context)
    assert result.passed is False
    assert any("空间重叠" in failure for failure in result.failures)


def test_consistency05_06_policy_answer_uses_exact_adopted_documents() -> None:
    adopted = [
        PersistedPolicyEvidence(
            document_id="doc-jinan-1",
            title="济南市低空经济发展促进办法",
            issuer="济南市人民政府",
            jurisdiction="jinan",
            source_url="https://www.jinan.gov.cn/policy/1",
            evidence_summary="支持低空经济应用场景发展与服务保障体系建设。",
            support_status="supported",
        ),
        PersistedPolicyEvidence(
            document_id="doc-national-1",
            title="无人驾驶航空器飞行管理暂行条例",
            issuer="国务院、中央军委",
            jurisdiction="national",
            source_url="https://www.gov.cn/zhengce/2",
            evidence_summary="规定无人驾驶航空器飞行活动的基本管理框架。",
            support_status="partially_supported",
        ),
    ]

    answer = render_policy_answer(adopted)

    for item in adopted:
        assert f"《{item.title}》" in answer
        assert item.evidence_summary in answer
        assert str(item.source_url) in answer
    assert "相关出处以检索结果为准" not in answer
    assert "某相关实施方案" not in answer
    assert "时间高度航线错峰" not in answer

    scoped_answer = render_policy_answer(adopted, jurisdiction="jinan")
    assert "济南市及上位政策范围内" in scoped_answer


def test_consistency07_export_reads_same_persisted_evidence() -> None:
    evidence = PersistedPolicyEvidence(
        document_id="doc-jinan-1",
        title="济南市低空经济发展促进办法",
        issuer="济南市人民政府",
        jurisdiction="jinan",
        source_url="https://www.jinan.gov.cn/policy/1",
        evidence_summary="支持低空经济应用场景发展。",
        support_status="supported",
    )

    data = DeliveryExportBuilder().build(_state(evidence=[evidence]))

    assert data.evidence_count == 1
    assert data.policy_evidence[0].title == evidence.title
    assert data.policy_evidence[0].source_url == str(evidence.source_url)
    assert data.final_conflict_count == 0


def test_consistency07_exports_keep_urls_and_zero_conflict_wording() -> None:
    evidence = PersistedPolicyEvidence(
        document_id="doc-jinan-1",
        title="济南市低空经济发展促进办法",
        jurisdiction="jinan",
        source_url="https://www.jinan.gov.cn/policy/1",
        evidence_summary="公开政策原文摘要。",
        support_status="supported",
    )
    state = _state(evidence=[evidence])
    state.facts = [
        TrackedFact(
            id="old",
            fact=AtomicFact(
                source_text="120米以下",
                segment_id="seg-old",
                source_start=0,
                source_end=6,
                fact_type=FactType.ALTITUDE_CONSTRAINT,
                raw_value="120以下",
                unit="米",
            ),
            status="superseded",
            turn_added=0,
            requirement_index=1,
            superseded_by="new",
        ),
        TrackedFact(
            id="new",
            fact=AtomicFact(
                source_text="80米以下",
                segment_id="seg-new",
                source_start=0,
                source_end=5,
                fact_type=FactType.ALTITUDE_CONSTRAINT,
                raw_value="80米以下",
                unit="米",
            ),
            status="active",
            turn_added=1,
            requirement_index=1,
        ),
    ]
    data = DeliveryExportBuilder().build(state)

    assert data.coordination_actions[0].before_value == "120米以下"
    assert "相关冲突已解除" in data.coordination_actions[0].result_summary

    doc = Document(BytesIO(render_delivery_docx(data)))
    word_text = "\n".join(
        [p.text for p in doc.paragraphs]
        + [cell.text for table in doc.tables for row in table.rows for cell in row.cells]
    )
    workbook = load_workbook(BytesIO(render_delivery_xlsx(data)))
    excel_text = "\n".join(
        str(cell.value)
        for sheet in workbook.worksheets
        for row in sheet.iter_rows()
        for cell in row
        if cell.value is not None
    )
    for rendered in (word_text, excel_text):
        assert evidence.title in rendered
        assert str(evidence.source_url) in rendered


def test_consistency01_fact_state_backfills_missing_initial_altitude() -> None:
    class Analysis:
        normalized_requirements = [
            _normalized("police", "公安部门", "09:00", "11:00", "100-130米"),
            {
                **_normalized("logistics", "物流部门", "10:00", "12:00", ""),
                "constraints": [],
            },
        ]

    fact = AtomicFact(
        source_text="飞行高度控制在120米以下",
        segment_id="seg-logistics-altitude",
        source_start=0,
        source_end=13,
        fact_type=FactType.ALTITUDE_CONSTRAINT,
        raw_value="≤120",
        unit="米",
        actor="物流部门",
        subject="无人机配送",
    )

    _backfill_analysis_from_tracked_facts(
        Analysis(),
        [TrackedFact(id="altitude", fact=fact, turn_added=0, requirement_index=1)],
    )

    assert Analysis.normalized_requirements[1]["constraints"] == ["120米以下"]
    comparison = compare_snapshot_dimensions(
        {"normalized_requirements": Analysis.normalized_requirements, "merged_relations": []}
    )
    assert comparison.altitude_overlap is True
    assert comparison.altitude_overlap_range == "100–120m"


def test_consistency03_rebuild_does_not_reintroduce_superseded_altitude() -> None:
    facts = [
        AtomicFact(
            source_text="物流部门计划在同一区域开展配送，飞行高度120米以下。",
            segment_id="seg-0",
            source_start=0,
            source_end=25,
            fact_type=FactType.TASK_TYPE,
            raw_value="无人机配送",
            actor="物流部门",
            subject="物流配送",
        ),
        AtomicFact(
            source_text="物流任务飞行高度120米以下",
            segment_id="seg-2",
            source_start=0,
            source_end=14,
            fact_type=FactType.ALTITUDE_CONSTRAINT,
            raw_value="120以下",
            unit="米",
            actor="物流部门",
            subject="物流配送",
        ),
        AtomicFact(
            source_text="将物流配送任务的飞行高度调整为80米以下",
            segment_id="seg-1",
            source_start=0,
            source_end=22,
            fact_type=FactType.ALTITUDE_CONSTRAINT,
            raw_value="80米以下",
            unit="米",
            actor="物流部门",
            subject="物流配送",
        ),
    ]
    tracked = [
        TrackedFact(id=f"fact-{index}", fact=fact, turn_added=index, requirement_index=0)
        for index, fact in enumerate(facts)
    ]

    resolver = RequirementResolver()
    updated = [tracked[0], tracked[2]]
    requirements = resolver._requirements_to_texts([updated], updated)
    initial_height = resolver._requirements_to_texts([[tracked[1]]], [tracked[1]])

    assert "80米以下" in requirements[0]
    assert "120米以下" not in requirements[0]
    assert "80米以下米" not in requirements[0]
    assert "120米以下" in initial_height[0]
    assert "120以下米" not in initial_height[0]


def test_consistency02_altitude_backfill_deduplicates_semantic_equivalents() -> None:
    extracted = ExtractedRequirementFields(
        constraints=["飞行高度：80米以下"],
    )

    result = _backfill_clear_parameters("飞行高度：80米以下", extracted)

    assert result.constraints == ["80米以下"]
