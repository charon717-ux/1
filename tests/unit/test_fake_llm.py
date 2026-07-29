from __future__ import annotations

import pytest

from app.llm.base import LLMRequest, ModelInvocationError
from app.llm.fake import FakeLLMClient


@pytest.mark.asyncio
async def test_fake_llm_is_deterministic_and_reports_usage() -> None:
    client = FakeLLMClient(
        response_map={"提取需求": '{"business_problem":"巡查覆盖不足"}'},
        default_response="{}",
    )
    request = LLMRequest(prompt="提取需求", prompt_version="extract-v1")

    first = await client.generate(request)
    second = await client.generate(request)

    assert first == second
    assert first.content == '{"business_problem":"巡查覆盖不足"}'
    assert first.model_name == "fake-deterministic-v1"
    assert first.prompt_tokens > 0
    assert first.completion_tokens > 0


@pytest.mark.asyncio
async def test_fake_llm_can_reproduce_model_failure_without_network() -> None:
    client = FakeLLMClient(fail_on_prompts={"触发失败"})

    with pytest.raises(ModelInvocationError) as exc_info:
        await client.generate(LLMRequest(prompt="触发失败", prompt_version="test-v1"))

    assert exc_info.value.code == "MODEL_INVOCATION_FAILED"
    assert "触发失败" not in str(exc_info.value)
