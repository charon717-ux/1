from __future__ import annotations

from app.schemas.domain import ScenarioTemplate

QUESTION_BY_FIELD: dict[str, str] = {
    "scenario_type": "该需求属于城市治理巡查、应急防汛还是基础设施巡检？",
    "jurisdiction_id": "任务所在地区或管辖区域是什么？",
    "area_description": "具体作业区域和范围如何描述？",
    "frequency": "计划以什么频率执行任务？",
    "timeliness_requirement": "发现异常后要求多长时间内响应或交付？",
    "expected_outputs": "期望交付哪些成果或数据产品？",
    "stakeholders": "由哪些部门接收结果并负责后续处置？",
    "department_alias": "牵头部门或需求提出部门是哪个部门？",
    "business_problem": "当前需要解决的业务问题是什么？",
    "task_objects": "需要巡查或处置的具体对象是什么？",
    "constraints": "任务有哪些安全、时间或资源约束？",
}


def get_default_scenario_templates() -> list[ScenarioTemplate]:
    common_forbidden = [
        "不得假设真实空域可用或飞行审批已经完成",
        "不得假设设备、人员或数据接口已经具备",
        "不得把未确认目标描述为安全保证或正式决策",
    ]
    return [
        ScenarioTemplate(
            scenario_type="urban_governance_inspection",
            required_fields=[
                "jurisdiction_id",
                "area_description",
                "frequency",
                "timeliness_requirement",
                "expected_outputs",
                "stakeholders",
                "department_alias",
                "business_problem",
                "task_objects",
            ],
            optional_fields=[
                "objectives",
                "existing_resources",
                "required_integrations",
                "constraints",
                "expected_benefits",
            ],
            recommended_questions=[
                QUESTION_BY_FIELD[field]
                for field in (
                    "jurisdiction_id",
                    "area_description",
                    "frequency",
                    "timeliness_requirement",
                    "expected_outputs",
                    "stakeholders",
                )
            ],
            typical_stakeholders=["需求提出部门", "属地处置部门", "数据平台管理方"],
            typical_outputs=["巡查报告", "问题清单", "标注影像"],
            required_evidence_types=["需求访谈记录", "公开业务流程说明"],
            forbidden_assumptions=common_forbidden,
            version="1.0.0",
        ),
        ScenarioTemplate(
            scenario_type="emergency_flood_control",
            required_fields=[
                "jurisdiction_id",
                "area_description",
                "task_objects",
                "timeliness_requirement",
                "expected_outputs",
                "stakeholders",
                "department_alias",
                "business_problem",
                "constraints",
            ],
            optional_fields=["frequency", "existing_resources", "required_integrations"],
            recommended_questions=[
                QUESTION_BY_FIELD[field]
                for field in (
                    "jurisdiction_id",
                    "area_description",
                    "task_objects",
                    "timeliness_requirement",
                    "stakeholders",
                )
            ],
            typical_stakeholders=["应急部门", "防汛部门", "属地处置单位"],
            typical_outputs=["灾情快报", "风险点清单", "现场影像"],
            required_evidence_types=["公开应急预案", "需求访谈记录"],
            forbidden_assumptions=common_forbidden,
            version="1.0.0",
        ),
        ScenarioTemplate(
            scenario_type="infrastructure_inspection",
            required_fields=[
                "jurisdiction_id",
                "area_description",
                "task_objects",
                "frequency",
                "expected_outputs",
                "stakeholders",
                "department_alias",
                "business_problem",
            ],
            optional_fields=["timeliness_requirement", "constraints", "required_integrations"],
            recommended_questions=[
                QUESTION_BY_FIELD[field]
                for field in (
                    "jurisdiction_id",
                    "area_description",
                    "task_objects",
                    "frequency",
                    "expected_outputs",
                )
            ],
            typical_stakeholders=["设施权属单位", "运维单位", "属地管理部门"],
            typical_outputs=["缺陷清单", "巡检报告", "定位影像"],
            required_evidence_types=["公开运维规范", "需求访谈记录"],
            forbidden_assumptions=common_forbidden,
            version="1.0.0",
        ),
    ]


def get_template_map() -> dict[str, ScenarioTemplate]:
    return {template.scenario_type: template for template in get_default_scenario_templates()}
