"""Unit tests for the constrained SemanticConflictAgent finite-state machine.

The agent is tested fully offline with a scripted fake LLM and a fake policy
evidence tool. Every failure mode (unknown tool, timeout, budget exhaustion,
schema failure, parse failure) must resolve to a safe *abstained* decision.
"""

from __future__ import annotations

import json

import pytest

from app.agents.semantic_conflict_agent import SemanticConflictAgent
from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.semantic_conflict import (
    SemanticRelationType,
)
from app.services.relation_merge import merge_relations
from app.tools import ToolRegistry
from app.tools.policy_evidence_tool import PolicyEvidenceOutput
from tests.helpers.semantic_fixtures import (
    FakePolicyEvidenceTool,
    ScriptedLLMClient,
    make_evidence,
    make_requirement,
)


def _registry_with_evidence(output: PolicyEvidenceOutput) -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(FakePolicyEvidenceTool(output))
    return reg


def _left_right() -> tuple[NormalizedRequirement, NormalizedRequirement]:
    left = make_requirement(
        "r-left",
        "水务局",
        "无人机巡查",
        raw_text="水务局在A区开展无人机巡查，允许作业。",
    )
    right = make_requirement(
        "r-right",
        "环保局",
        "无人机巡查",
        raw_text="环保局在A区开展无人机巡查，禁止作业。",
    )
    return left, right


def _final_decision(
    relation_type: str,
    *,
    confidence: float = 0.8,
    evidence_sufficient: bool = True,
    abstained: bool = False,
    explanation: str = "结构化判断",
    conflicting_fields: list[str] | None = None,
) -> str:
    return json.dumps(
        {
            "action": "FINAL_DECISION",
            "relation_type": relation_type,
            "explanation": explanation,
            "conflicting_fields": conflicting_fields or [],
            "confidence": confidence,
            "evidence_sufficient": evidence_sufficient,
            "abstained": abstained,
            "requires_human_review": False,
            "coordination_suggestions": [],
        }
    )


async def test_final_decision_without_tool() -> None:
    left, right = _left_right()
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([_final_decision("semantic_duplicate")]),
        tool_registry=ToolRegistry(),
    )
    decision, records, usage = await agent.analyze_pair(left, right, "无确定性冲突")

    assert decision.relation_type is SemanticRelationType.SEMANTIC_DUPLICATE
    assert decision.abstained is False
    assert decision.evidence_sufficient is True
    assert records == []  # no tool was invoked
    assert usage.call_count == 1


async def test_low_confidence_concrete_relation_abstains_and_is_not_merged() -> None:
    left, right = _left_right()
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([_final_decision("semantic_duplicate", confidence=0.3)]),
        tool_registry=ToolRegistry(),
    )
    decision, _records, _usage = await agent.analyze_pair(left, right, "无确定性冲突")

    # Phase 4B precision gate: a concrete relation below min_confidence is
    # downgraded to an abstention flagged for human review, so the deterministic
    # merge skips it and it never becomes a final (false-positive) finding.
    assert decision.abstained is True
    assert decision.relation_type is SemanticRelationType.INSUFFICIENT_INFORMATION
    assert decision.requires_human_review is True
    assert decision.abstention_reason and "min_confidence" in decision.abstention_reason

    merge = merge_relations([], [decision])
    assert merge.relations == []
    assert merge.skipped_decisions == 1


async def test_high_confidence_concrete_relation_stays_concrete() -> None:
    left, right = _left_right()
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([_final_decision("semantic_duplicate", confidence=0.8)]),
        tool_registry=ToolRegistry(),
    )
    decision, _records, _usage = await agent.analyze_pair(left, right, "无确定性冲突")

    assert decision.abstained is False
    assert decision.relation_type is SemanticRelationType.SEMANTIC_DUPLICATE
    assert decision.requires_human_review is False


def test_min_confidence_out_of_range_raises() -> None:
    with pytest.raises(ValueError):
        SemanticConflictAgent(
            llm_client=ScriptedLLMClient([]),
            tool_registry=ToolRegistry(),
            min_confidence=1.5,
        )


async def test_call_tool_then_final_decision() -> None:
    left, right = _left_right()
    evidence = [make_evidence()]
    tool_output = PolicyEvidenceOutput(
        query="q",
        evidence=evidence,
        has_sufficient_evidence=True,
        status="found",
        top_score=0.9,
    )
    call_tool = json.dumps(
        {
            "action": "CALL_TOOL",
            "tool": "search_policy_evidence",
            "args": {
                "query": "q",
                "jurisdiction_id": "A区",
                "scenario_type": "河道巡检",
                "top_k": 3,
            },
            "relation_type": "potential_policy_conflict",
            "explanation": "需要证据",
            "confidence": 0.6,
        }
    )
    final = _final_decision("potential_policy_conflict", conflicting_fields=["policy"])
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([call_tool, final]),
        tool_registry=_registry_with_evidence(tool_output),
    )

    decision, records, usage = await agent.analyze_pair(left, right, "无确定性冲突")

    assert decision.relation_type is SemanticRelationType.POTENTIAL_POLICY_CONFLICT
    assert len(records) == 1
    assert records[0].status.value == "success"
    assert decision.evidence_refs  # real evidence attached from the tool
    assert usage.call_count == 2


async def test_abstain_action() -> None:
    left, right = _left_right()
    payload = json.dumps(
        {
            "action": "ABSTAIN",
            "abstention_reason": "信息不足",
            "relation_type": "insufficient_information",
            "explanation": "无法判断",
            "abstained": True,
            "confidence": 0.0,
        }
    )
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([payload]),
        tool_registry=ToolRegistry(),
    )
    decision, records, _ = await agent.analyze_pair(left, right, "无")

    assert decision.abstained is True
    assert decision.relation_type is SemanticRelationType.INSUFFICIENT_INFORMATION
    assert decision.abstention_reason == "信息不足"


async def test_json_parse_failure_retries_once() -> None:
    left, right = _left_right()
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient(["这不是JSON", _final_decision("no_relation")]),
        tool_registry=ToolRegistry(),
    )
    decision, records, usage = await agent.analyze_pair(left, right, "无")

    assert decision.relation_type is SemanticRelationType.NO_RELATION
    assert usage.call_count == 2  # one retry consumed


async def test_json_parse_failure_twice_degrades() -> None:
    left, right = _left_right()
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient(["bad1", "bad2"]),
        tool_registry=ToolRegistry(),
    )
    decision, records, usage = await agent.analyze_pair(left, right, "无")

    assert decision.abstained is True
    assert decision.relation_type is SemanticRelationType.INSUFFICIENT_INFORMATION
    assert usage.call_count == 2


async def test_policy_conflict_without_evidence_downgraded() -> None:
    left, right = _left_right()
    # Model asserts potential_policy_conflict but supplies no evidence.
    payload = _final_decision(
        "potential_policy_conflict",
        evidence_sufficient=False,
        explanation="我认为有政策冲突",
    )
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([payload]),
        tool_registry=ToolRegistry(),
    )
    decision, _, _ = await agent.analyze_pair(left, right, "无")

    # Schema enforces: policy conflict without evidence -> insufficient + abstain.
    assert decision.relation_type is SemanticRelationType.INSUFFICIENT_INFORMATION
    assert decision.abstained is True


async def test_unknown_tool_request_rejected() -> None:
    left, right = _left_right()
    call_bad = json.dumps({"action": "CALL_TOOL", "tool": "hack_everything", "args": {}})
    final = _final_decision(
        "objective_conflict",
        conflicting_fields=["raw_text"],
        explanation="目标冲突",
    )
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([call_bad, final]),
        tool_registry=ToolRegistry(),
    )
    decision, records, _ = await agent.analyze_pair(left, right, "无")

    assert any(r.error_code == "TOOL_NOT_ALLOWED" for r in records)
    assert decision.relation_type is SemanticRelationType.OBJECTIVE_CONFLICT


async def test_tool_budget_exhausted_abstains() -> None:
    left, right = _left_right()
    evidence = [make_evidence()]
    tool_output = PolicyEvidenceOutput(
        query="q",
        evidence=evidence,
        has_sufficient_evidence=True,
        status="found",
        top_score=0.9,
    )
    call = json.dumps(
        {
            "action": "CALL_TOOL",
            "tool": "search_policy_evidence",
            "args": {
                "query": "q",
                "jurisdiction_id": "A区",
                "scenario_type": "河道巡检",
                "top_k": 3,
            },
            "relation_type": "potential_policy_conflict",
        }
    )
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([call, call, call]),
        tool_registry=_registry_with_evidence(tool_output),
        max_llm_calls=3,
        max_tool_calls=2,
        max_steps=6,
    )
    decision, records, _ = await agent.analyze_pair(left, right, "无")

    assert decision.abstained is True
    assert sum(1 for r in records if r.status.value == "success") <= 2


async def test_max_steps_bounds_terminates() -> None:
    left, right = _left_right()
    call = json.dumps(
        {
            "action": "CALL_TOOL",
            "tool": "search_policy_evidence",
            "args": {
                "query": "q",
                "jurisdiction_id": "A区",
                "scenario_type": "河道巡检",
                "top_k": 3,
            },
        }
    )
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([call]),
        tool_registry=ToolRegistry(),
        max_llm_calls=1,
        max_tool_calls=1,
        max_steps=2,
    )
    decision, records, _ = await agent.analyze_pair(left, right, "无")

    # Ended on a tool request with no FINAL_DECISION -> safe degrade.
    assert decision.abstained is True
    assert records  # the tool was attempted at least once


async def test_approval_language_forces_degrade() -> None:
    left, right = _left_right()
    payload = _final_decision(
        "no_relation",
        explanation="该项目已批准，完全合规，可以直接运行。",
    )
    agent = SemanticConflictAgent(
        llm_client=ScriptedLLMClient([payload]),
        tool_registry=ToolRegistry(),
    )
    decision, _, _ = await agent.analyze_pair(left, right, "无")

    # Forbidden approval language -> schema invalid -> safe degrade.
    assert decision.abstained is True
