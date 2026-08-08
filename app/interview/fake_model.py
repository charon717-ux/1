from __future__ import annotations

import re
from typing import Protocol

from app.prompts.interview_v1 import INTERVIEW_PROMPT_VERSION
from app.schemas.interviews import ExtractedRequirementFields, ScenarioType


class InterviewExtractionModel(Protocol):
    prompt_version: str

    async def extract(self, text: str) -> ExtractedRequirementFields: ...


class DeterministicFakeInterviewModel:
    """Offline model double that only returns values directly supported by input text."""

    prompt_version = INTERVIEW_PROMPT_VERSION

    async def extract(self, text: str) -> ExtractedRequirementFields:
        scenario_type, confidence = _classify_scenario(text)
        objects = _find_terms(
            text,
            (
                "违法建设点位",
                "生活垃圾暴露点",
                "地质灾害隐患点",
                "高标准农田",
                "农作物",
                "火情风险点",
                "排污口",
                "河道",
                "堤防",
                "桥梁",
                "电力线路",
                "管线",
                "道路",
                "林区",
            ),
        )
        outputs = _find_terms(text, ("巡查报告", "标注影像", "现场影像", "问题清单", "灾情快报"))
        department = _first_term(
            text,
            (
                "城市管理部门",
                "水务部门",
                "应急部门",
                "防汛部门",
                "住建部门",
                "交通部门",
                "自然资源部门",
                "农业农村部门",
                "林业部门",
                "生态环境部门",
                "运维单位",
            ),
        )
        jurisdiction = _first_group(
            text,
            r"(?:区域(?:为|是)|位于|在)([A-Za-z0-9\u4e00-\u9fff]{1,20}(?:区|县|市|地区))",
        )
        area = _first_group(text, r"(?:范围(?:是|为))([^，。；]{2,80})")
        frequency = _first_group(text, r"((?:每天|每周|每月)\s*[一二两三四五六七八九十0-9]*\s*次)")
        timeliness = _first_group(text, r"(\d+\s*(?:分钟|小时|天)内)(?:告警|响应|处置|交付)")
        stakeholders = []
        stakeholder = _first_group(
            text,
            r"由([^，。；]{2,30}(?:部门|单位))处置",
        )
        if stakeholder:
            stakeholders.append(stakeholder)
        constraints = _find_terms(
            text,
            ("结果必须人工研判", "只提供辅助研判材料", "疑似火情必须人工确认"),
        )

        title = None
        business_problem = None
        if scenario_type and any(token in text for token in ("我们想", "拟", "需要", "希望")):
            title = {
                "urban_governance_inspection": "开展城市治理巡查需求",
                "emergency_flood_control": "开展应急防汛巡查需求",
                "infrastructure_inspection": "开展基础设施巡检需求",
            }[scenario_type]
            business_problem = text.strip()

        return ExtractedRequirementFields(
            title=title,
            scenario_type=scenario_type,
            scenario_confidence=confidence,
            department_alias=department,
            jurisdiction_id=jurisdiction,
            business_problem=business_problem,
            task_objects=objects,
            area_description=area,
            frequency=frequency.replace(" ", "") if frequency else None,
            timeliness_requirement=timeliness.replace(" ", "") if timeliness else None,
            expected_outputs=outputs,
            stakeholders=stakeholders,
            constraints=constraints,
        )


def _classify_scenario(text: str) -> tuple[ScenarioType | None, float | None]:
    if any(term in text for term in ("防汛", "洪涝", "应急")):
        return "emergency_flood_control", 0.95
    if any(term in text for term in ("桥梁", "电力线路", "管线", "基础设施")):
        return "infrastructure_inspection", 0.95
    if any(term in text for term in ("河道", "城市治理", "巡查")):
        return "urban_governance_inspection", 0.9
    return None, None


def _find_terms(text: str, terms: tuple[str, ...]) -> list[str]:
    return [term for term in terms if term in text]


def _first_term(text: str, terms: tuple[str, ...]) -> str | None:
    return next((term for term in terms if term in text), None)


def _first_group(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text)
    return match.group(1).strip() if match else None
