"""F2.9 + F2.9.1 + F2.9.2 — planner action normalization and contract hardening.

Key regressions guarded here:

* F2.9: a missing ``requirements`` field is no longer backfilled by the planner
  (the RequirementResolver owns reconstruction);
* F2.9: a policy follow-up is never re-classified as ``reanalyze`` just because an
  ``analysis_summary`` exists;
* F2.9: an unclassifiable unknown action falls back to controlled ``clarify``, not
  silent ``answer`` guessing;
* F2.9.1: ``reanalyze`` on turn 0 (no prior analysis) is contract-forbidden;
* F2.9.1: ``reanalyze`` with prior analysis is allowed;
* F2.9.1: LLMRequest carries temperature=0, max_tokens=512,
  response_format={"type":"json_object"};
* F2.9.2: ``ConversationDecision`` no longer has a ``requirements`` field;
* F2.9.2: deprecated ``requirements`` key in LLM output is stripped safely
  by ``_strip_extra_fields`` (no ValidationError);
* F2.9.2: Pydantic ``ValidationError`` triggers one controlled retry;
* F2.9.2: second failure after retry → ``ModelInvocationError``;
* F2.9.2: any number of input requirements (4/6/20) passes through Planner
  without error since Planner no longer constrains requirement count.
"""

from __future__ import annotations

import json

import pytest

from app.agents.conversation_planner import (
    DeterministicConversationPlanner,
    LLMConversationPlanner,
    _is_readonly_summary_request,
    _strip_extra_fields,
    _validate_and_enforce,
)
from app.llm.base import LLMRequest, LLMResponse, ModelInvocationError
from app.schemas.agent_chat import AgentChatTurnRequest
from app.schemas.conversation_state import ConversationState


class StaticLLMClient:
    """Returns the next content from ``contents`` on each call; the last item
    is reused if the list is exhausted."""

    def __init__(self, *contents: str) -> None:
        self._contents = list(contents)
        self._calls: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self._calls.append(request)
        content = self._contents.pop(0) if len(self._contents) > 1 else self._contents[0]
        return LLMResponse(content=content, model_name="test-model")


async def _decide(
    content: str,
    message: str,
    analysis_summary: str | None = None,
    conversation_state: ConversationState | None = None,
) -> object:
    planner = LLMConversationPlanner(StaticLLMClient(content))
    return await planner.decide(
        AgentChatTurnRequest(
            conversation_id="conv-norm",
            message=message,
            analysis_summary=analysis_summary,
            conversation_state=conversation_state,
        )
    )


# ── F2.9 (existing, preserved) ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_planner_no_longer_has_requirements_field() -> None:
    """F2.9.2: ConversationDecision has no requirements attribute."""
    decision = await _decide(
        '{"action":"analyze","execution_summary":"首次分析"}',
        "分析物流与公安冲突",
    )
    assert not hasattr(decision, "requirements")


@pytest.mark.asyncio
async def test_policy_follow_up_is_not_reclassified_as_reanalyze() -> None:
    decision = await _decide(
        '{"action":"search_policy","query":"机场净空保护政策","execution_summary":"检索政策"}',
        "上面这些判断，哪些已经有政策依据？",
        analysis_summary="已完成 2 项任务分析，检出 1 项冲突。",
    )

    assert decision.action == "search_policy"


@pytest.mark.asyncio
async def test_unknown_action_with_modification_keyword_becomes_reanalyze() -> None:
    decision = await _decide(
        '{"action":"modify_task","execution_summary":"调整"}',
        "公安的时间改成 14:00-15:00",
        analysis_summary="已完成分析。",
    )

    assert decision.action == "reanalyze"


@pytest.mark.asyncio
async def test_unknown_action_with_policy_keyword_becomes_search_policy() -> None:
    decision = await _decide(
        '{"action":"summarize","execution_summary":"归纳"}',
        "哪些判断有政策依据？",
        analysis_summary="已完成分析。",
    )

    assert decision.action == "search_policy"


@pytest.mark.asyncio
async def test_unknown_action_plain_question_becomes_clarify_not_reanalyze() -> None:
    decision = await _decide(
        '{"action":"whatever","execution_summary":"?"}',
        "现在还缺哪些信息？为什么这些信息会影响最终判断？",
        analysis_summary="已完成分析。",
    )

    assert decision.action == "clarify"


@pytest.mark.asyncio
async def test_answer_action_without_answer_field_validates() -> None:
    decision = await _decide(
        '{"action":"answer","execution_summary":"直接回答"}',
        "现在还缺哪些信息？",
        analysis_summary="已完成分析。",
    )

    assert decision.action == "answer"
    assert decision.answer is None


# ── F2.9.1 (existing, preserved) ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_reanalyze_on_first_turn_is_rejected() -> None:
    """F2.9.1: reanalyze on turn 0 must be contract-forbidden.

    Even with a retry, the StaticLLMClient keeps returning 'reanalyze',
    so the planner must ultimately raise ModelInvocationError.
    """
    with pytest.raises(ModelInvocationError, match="after retry"):
        await _decide(
            '{"action":"reanalyze","execution_summary":"重新分析"}',
            "首次提交的低空任务需求",
            analysis_summary=None,
        )


@pytest.mark.asyncio
async def test_reanalyze_with_prior_analysis_is_allowed() -> None:
    decision = await _decide(
        '{"action":"reanalyze","execution_summary":"基于修改重建需求"}',
        "物流高度改成80米以下",
        analysis_summary="已完成 2 项任务分析。",
    )
    assert decision.action == "reanalyze"


# ── F2.9.2 regression ────────────────────────────────────────────────────


# A/B/C/D. Planner handles any number of input requirements without error
# because it no longer outputs or constrains requirements.

@pytest.mark.asyncio
async def test_four_explicit_requirements_planner_returns_analyze() -> None:
    """4 explicit requirements → Planner analyze → OK (no requirements field)."""
    decision = await _decide(
        '{"action":"analyze","execution_summary":"分析4项需求"}',
        "物流配送 09:00-11:00 120米以下。\n"
        "公安巡检 09:30-10:30 100-130米。\n"
        "城管执法 08:00-17:00 150米以下。\n"
        "应急监测 24小时待命 200米以下。",
    )
    assert decision.action == "analyze"


@pytest.mark.asyncio
async def test_six_requirements_no_max_length_error() -> None:
    """6 explicit requirements → Planner doesn't output requirements → no error."""
    decision = await _decide(
        '{"action":"analyze","execution_summary":"分析6项需求"}',
        "1) 物流配送 09:00-11:00 120米以下。\n"
        "2) 公安巡检 09:30-10:30 100-130米。\n"
        "3) 城管执法 08:00-17:00 150米以下。\n"
        "4) 应急监测 24小时待命 200米以下。\n"
        "5) 消防巡逻 06:00-20:00 100米以下。\n"
        "6) 电力巡线 08:00-18:00 80-150米。",
    )
    assert decision.action == "analyze"


@pytest.mark.asyncio
async def test_twenty_requirements_planner_normal() -> None:
    """20 requirements → Planner handles normally (no constraining field)."""
    items = [
        f"{i}) 部门{i}任务 每天08:00-18:00 {50+i*10}米以下"
        for i in range(1, 21)
    ]
    decision = await _decide(
        '{"action":"analyze","execution_summary":"分析20项需求"}',
        "。\n".join(items),
    )
    assert decision.action == "analyze"


@pytest.mark.asyncio
async def test_long_text_four_items_normal() -> None:
    """Long text with 4 implicit requirements → Planner OK."""
    decision = await _decide(
        '{"action":"analyze","execution_summary":"长文本分析"}',
        (
            "我是济南低空经济管理部门工作人员。起步区计划开展以下低空任务："
            "1) 物流配送 09:00-11:00 120米以下。"
            "2) 公安巡检 09:30-10:30 100-130米。"
            "3) 城管执法 08:00-17:00 150米以下。"
            "4) 应急监测 24小时待命 200米以下。"
            "请统一分析所有任务之间的冲突。"
        ),
    )
    assert decision.action == "analyze"


# E. Model returns deprecated ``requirements`` field → stripped safely.

def test_deprecated_requirements_key_is_stripped_safely() -> None:
    """_strip_extra_fields drops unknown 'requirements' key from LLM output."""
    payload = {
        "action": "analyze",
        "execution_summary": "分析",
        "requirements": [
            "物流配送 09:00-11:00",
            "公安巡检 10:00-11:00",
            "城管执法 全天",
            "应急监测 24h",
            "消防巡逻 早6晚8",
            "电力巡线 全天",
        ],
        "query": None,
    }
    stripped = _strip_extra_fields(payload)
    assert "requirements" not in stripped, (
        "Deprecated 'requirements' key must be stripped — Planner no longer owns it"
    )
    assert stripped["action"] == "analyze"
    assert stripped["execution_summary"] == "分析"

    # Full integration: LLM output with deprecated requirements key
    # → parse → strip → validate → success
    raw = json.dumps(payload, ensure_ascii=False)
    decision = _validate_and_enforce(
        raw,
        allowed_actions=["analyze", "answer", "clarify", "search_policy", "search_web"],
        request=AgentChatTurnRequest(
            conversation_id="conv-extra",
            message="分析多部门需求",
        ),
    )
    assert decision.action == "analyze"


# F. reanalyze only uses ConversationState + delta, not Planner requirements.

@pytest.mark.asyncio
async def test_reanalyze_only_uses_state_not_planner_requirements() -> None:
    """reanalyze decision has no requirements field; Resolver owns the work."""
    decision = await _decide(
        '{"action":"reanalyze","execution_summary":"基于修改重建"}',
        "物流高度改成80米",
        analysis_summary="已完成 2 项任务分析。",
    )
    assert decision.action == "reanalyze"
    assert not hasattr(decision, "requirements")


# G. Pydantic ValidationError → controlled retry once.

@pytest.mark.asyncio
async def test_validation_error_triggers_controlled_retry() -> None:
    """When model returns invalid JSON schema (e.g. action as array not string),
    F2.9.2 catches ValidationError and retries once with corrective prompt."""
    client = StaticLLMClient(
        # First attempt: action is an array (not a string) → ValidationError
        '{"action":["analyze"],"execution_summary":"分析"}',
        # Retry: valid JSON
        '{"action":"analyze","execution_summary":"首次分析"}',
    )
    planner = LLMConversationPlanner(client)
    decision = await planner.decide(
        AgentChatTurnRequest(
            conversation_id="conv-ve",
            message="分析物流任务",
        )
    )
    assert decision.action == "analyze"
    # Verify two calls were made
    assert len(client._calls) == 2
    # First call metadata
    assert client._calls[0].metadata["operation"] == "conversation_agent_decision"
    # Retry call metadata
    assert client._calls[1].metadata["operation"] == "conversation_agent_decision_retry"
    # Retry prompt contains corrective instruction
    assert "JSON 输出不符合要求的格式" in client._calls[1].prompt
    assert "请根据以下错误修正" in client._calls[1].prompt


# H. Retry second failure → ModelInvocationError.

@pytest.mark.asyncio
async def test_validation_error_second_failure_raises_model_error() -> None:
    """Both attempts produce invalid JSON → ModelInvocationError after retry."""
    client = StaticLLMClient(
        '{"action":["analyze"],"execution_summary":"分析"}',
        '{"action":["analyze"],"execution_summary":"分析"}',
    )
    planner = LLMConversationPlanner(client)
    with pytest.raises(ModelInvocationError, match="after retry"):
        await planner.decide(
            AgentChatTurnRequest(
                conversation_id="conv-ve2",
                message="分析物流任务",
            )
        )
    assert len(client._calls) == 2


# F. LLMRequest carries temperature=0, max_tokens=512, response_format

@pytest.mark.asyncio
async def test_planner_llm_request_has_stability_params() -> None:
    client = StaticLLMClient('{"action":"analyze","execution_summary":"分析"}')
    planner = LLMConversationPlanner(client)
    await planner.decide(
        AgentChatTurnRequest(
            conversation_id="conv-params",
            message="分析低空任务冲突",
        )
    )
    assert len(client._calls) >= 1
    req = client._calls[0]
    assert req.metadata.get("temperature") == 0
    assert req.metadata.get("max_tokens") == 512
    assert req.metadata.get("response_format") == {"type": "json_object"}


# ── Long multi-department real regression (F2.9.2 — Planner passes through) ──

@pytest.mark.asyncio
async def test_long_multi_department_input_returns_analyze() -> None:
    """Regression: 5-department long input must return analyze (not fail).

    The Planner no longer outputs requirements; the RequirementResolver
    extracts actual requirements downstream without Planner constraints.
    """
    decision = await _decide(
        '{"action":"analyze","execution_summary":"收到多部门低空任务，开始分析"}',
        (
            "我是济南低空经济管理部门工作人员。起步区计划开展以下低空任务："
            "1) 物流配送 09:00-11:00 120米以下。"
            "2) 公安巡检 09:30-10:30 100-130米。"
            "3) 城管执法 08:00-17:00 150米以下。"
            "4) 应急监测 24小时待命 200米以下。"
            "5) 消防巡逻 06:00-20:00 100米以下。"
            "请统一分析所有任务之间的冲突。"
        ),
    )
    assert decision.action == "analyze"
    # F2.9.2: Planner is not the extractor — no requirements field at all
    assert not hasattr(decision, "requirements")


# ── Recording Blocker Fix — SUM01: read-only summary → answer ───────────────


_GOLDEN_TURN4 = (
    "请基于当前最终状态，整理两项任务的完整需求、原始冲突、两次协调修改"
    "以及最终冲突状态。"
)

_GENERIC_SUMMARY_PHRASINGS = [
    "帮我总结当前方案",
    "整理最终状态",
    "汇总完整需求",
    "回顾原始冲突",
    "总结两次调整",
    "当前协调结果是什么",
    "把整个过程整理一下",
    "请基于当前最终状态，整理两项任务的完整需求、原始冲突、两次协调修改以及最终冲突状态。",
]

_GENUINE_REANALYZE_PHRASINGS = [
    "把物流高度调整到80米以下",
    "公安的时间改成 14:00-15:00",
    "请重新分析当前冲突",
    "降低到120米以下",
    "物流时间改为14:00-16:00，公安时间不修改",
]


@pytest.mark.asyncio
async def test_sum01_deterministic_planner_maps_summary_requests_to_answer() -> None:
    """SUM01: a complete-state summary request → action=answer (deterministic)."""
    planner = DeterministicConversationPlanner()
    for phrasing in _GENERIC_SUMMARY_PHRASINGS:
        decision = await planner.decide(
            AgentChatTurnRequest(
                conversation_id="conv-sum01",
                message=phrasing,
                analysis_summary="当前分析状态：completed。需求 2 条，关系 1 项。",
            )
        )
        assert decision.action == "answer", (
            f"Summary phrasing {phrasing!r} must map to 'answer', got {decision.action!r}"
        )


@pytest.mark.asyncio
async def test_sum01_deterministic_planner_keeps_genuine_reanalyze() -> None:
    """SUM01 guard: genuine mutation requests must NOT fall back to answer."""
    planner = DeterministicConversationPlanner()
    for phrasing in _GENUINE_REANALYZE_PHRASINGS:
        decision = await planner.decide(
            AgentChatTurnRequest(
                conversation_id="conv-sum01",
                message=phrasing,
                analysis_summary="当前分析状态：completed。需求 2 条，关系 1 项。",
            )
        )
        assert decision.action == "reanalyze", (
            f"Genuine reanalyze phrasing {phrasing!r} must stay reanalyze, "
            f"got {decision.action!r}"
        )


@pytest.mark.asyncio
async def test_sum01_valid_reanalyze_action_reclassified_to_answer() -> None:
    """SUM01: even a *valid* model reanalyze action is reclassified for a
    read-only summary request (prevents state mutation on Turn 4)."""
    decision = await _decide(
        '{"action":"reanalyze","execution_summary":"基于修改重建需求"}',
        _GOLDEN_TURN4,
        analysis_summary="当前分析状态：completed。需求 2 条，关系 1 项。",
    )
    assert decision.action == "answer"


@pytest.mark.asyncio
async def test_sum01_invalid_response_falls_back_to_answer() -> None:
    """SUM01: an unparseable model response on a summary request must NOT
    raise ModelInvocationError — it falls back to action=answer."""
    decision = await _decide(
        "抱歉，我无法理解这个请求，请换一种方式描述。",  # garbage, no JSON
        _GOLDEN_TURN4,
        analysis_summary="当前分析状态：completed。需求 2 条，关系 1 项。",
    )
    assert decision.action == "answer"


@pytest.mark.asyncio
async def test_sum01_unknown_action_maps_to_answer_not_reanalyze() -> None:
    """SUM01: an unknown action on a summary request resolves to answer,
    never to reanalyze (the "协调修改" token must not trigger reanalyze)."""
    decision = await _decide(
        '{"action":"summarize","execution_summary":"归纳总结"}',
        _GOLDEN_TURN4,
        analysis_summary="当前分析状态：completed。需求 2 条，关系 1 项。",
    )
    assert decision.action == "answer"


def test_is_readonly_summary_request_guard_cases() -> None:
    """Unit-level guard matrix for _is_readonly_summary_request."""
    assert _is_readonly_summary_request(_GOLDEN_TURN4)
    assert _is_readonly_summary_request("帮我总结当前方案")
    assert _is_readonly_summary_request("当前协调结果是什么")
    assert not _is_readonly_summary_request("把物流高度调整到80米以下")
    assert not _is_readonly_summary_request("请重新分析当前冲突")
    assert not _is_readonly_summary_request("物流时间改为14:00-16:00")
    assert not _is_readonly_summary_request("哪些判断有政策依据？")
    assert not _is_readonly_summary_request("现在还缺哪些信息？")
