from __future__ import annotations

from app.agents.matching_agent import CapabilityMatcher
from app.agents.requirement_agent import RequirementInterviewAgent
from app.agents.review_agent import EvidenceSafetyReviewAgent
from app.schemas.agents import CapabilityMatchWeights
from tests.helpers.agents import capability_profile, complete_requirement, requirement_agent_output


def test_three_agents_have_distinct_names_tools_and_output_contracts() -> None:
    requirement_tools = set(RequirementInterviewAgent.tool_names)
    matching_tools = set(CapabilityMatcher.tool_names)
    review_tools = set(EvidenceSafetyReviewAgent.tool_names)

    assert RequirementInterviewAgent.agent_name == "requirement_interview_agent"
    assert CapabilityMatcher.agent_name == "regional_capability_matching_agent"
    assert EvidenceSafetyReviewAgent.agent_name == "evidence_safety_review_agent"
    assert requirement_tools
    assert matching_tools
    assert review_tools
    assert requirement_tools.isdisjoint(matching_tools)
    assert matching_tools.isdisjoint(review_tools)
    assert requirement_tools.isdisjoint(review_tools)


def test_explainable_matching_reports_coverage_gaps_evidence_and_manual_check() -> None:
    matcher = CapabilityMatcher(weights=CapabilityMatchWeights())

    match = matcher.score(
        requirement=complete_requirement(),
        analysis=requirement_agent_output(),
        profile=capability_profile(),
    )

    assert {"scenario_type", "jurisdiction_id", "高清影像采集", "公开底图", "事件平台"} <= set(
        match.matched_fields
    )
    assert match.uncovered_fields == ["异常识别"]
    assert match.conflicts == []
    assert match.evidence
    assert 0 < match.match_confidence < 1
    assert match.requires_manual_verification is True
    assert "采购" not in match.explanation


def test_matching_penalizes_region_mismatch_and_constraint_conflict() -> None:
    matcher = CapabilityMatcher(weights=CapabilityMatchWeights())
    profile = capability_profile(
        supported_regions=["B区"],
        constraints=["不支持事件平台"],
    )

    match = matcher.score(
        requirement=complete_requirement(),
        analysis=requirement_agent_output(),
        profile=profile,
    )

    assert "jurisdiction_id" in match.uncovered_fields
    assert "不支持事件平台" in match.conflicts
    assert match.requires_manual_verification is True
    assert match.score_components["region"] == 0
    assert match.score_components["conflict_penalty"] > 0
