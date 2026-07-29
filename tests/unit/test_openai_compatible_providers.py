from __future__ import annotations

import json

import httpx
import pytest

from app.interview.llm_model import LLMInterviewDialogueModel, LLMInterviewExtractionModel
from app.llm.base import LLMRequest, ModelInvocationError
from app.llm.openai_compatible import OpenAICompatibleLLMClient
from app.retrieval.embedding import EmbeddingProviderError
from app.retrieval.openai_compatible import OpenAICompatibleEmbeddingProvider
from app.retrieval.reranking import OpenAICompatibleReranker, RerankerError


def _mock_client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


@pytest.mark.asyncio
async def test_openai_compatible_chat_maps_usage_and_never_exposes_error_body() -> None:
    def success(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://models.example/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-secret"
        payload = json.loads(request.content)
        assert payload["model"] == "example-chat"
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["thinking"] == {"type": "disabled"}
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"title": "测试"}'}}],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 5,
                    "prompt_cache_hit_tokens": 7,
                    "prompt_cache_miss_tokens": 5,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                },
            },
        )

    client = OpenAICompatibleLLMClient(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-chat",
        thinking_mode="disabled",
        http_client=_mock_client(httpx.MockTransport(success)),
    )
    response = await client.generate(
        LLMRequest(
            prompt="提取字段",
            prompt_version="test-v1",
            metadata={"response_format": {"type": "json_object"}},
        )
    )

    assert response.content == '{"title": "测试"}'
    assert response.prompt_tokens == 12
    assert response.completion_tokens == 5
    assert response.prompt_cache_hit_tokens == 7
    assert response.prompt_cache_miss_tokens == 5
    assert response.reasoning_tokens == 0

    def failure(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="provider-secret-response")

    failing = OpenAICompatibleLLMClient(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-chat",
        max_retries=0,
        http_client=_mock_client(httpx.MockTransport(failure)),
    )
    with pytest.raises(ModelInvocationError) as exc_info:
        await failing.generate(LLMRequest(prompt="提取字段", prompt_version="test-v1"))
    assert "provider-secret-response" not in str(exc_info.value)
    assert "test-secret" not in str(exc_info.value)

    def no_usage(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"title": "测试"}'}}]},
        )

    no_usage_client = OpenAICompatibleLLMClient(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-chat",
        http_client=_mock_client(httpx.MockTransport(no_usage)),
    )
    no_usage_response = await no_usage_client.generate(
        LLMRequest(prompt="提取字段", prompt_version="test-v1")
    )
    assert no_usage_response.prompt_tokens is None
    assert no_usage_response.completion_tokens is None
    assert no_usage_response.prompt_cache_hit_tokens is None
    assert no_usage_response.prompt_cache_miss_tokens is None
    assert no_usage_response.reasoning_tokens is None


@pytest.mark.asyncio
async def test_llm_interview_model_validates_strict_json_without_silent_fallback() -> None:
    class StubClient:
        async def generate(self, request: LLMRequest):  # type: ignore[no-untyped-def]
            from app.llm.base import LLMResponse

            assert request.metadata["response_format"] == {"type": "json_object"}
            assert "城市管理部门" in request.prompt
            assert "urban_governance_inspection" in request.system_prompt
            assert "输入原词" in request.system_prompt
            assert "jurisdiction_id" in request.system_prompt
            assert "timeliness_requirement" in request.system_prompt
            assert "department_alias" in request.system_prompt
            return LLMResponse(
                content=json.dumps(
                    {
                        "title": "城市治理巡查需求",
                        "scenario_type": "urban_governance_inspection",
                        "scenario_confidence": 0.96,
                        "department_alias": "城市管理部门",
                        "jurisdiction_id": "A区",
                        "business_problem": "发现暴露垃圾点",
                        "task_objects": ["生活垃圾暴露点"],
                        "area_description": "A区重点街区",
                        "frequency": "每天2次",
                        "timeliness_requirement": "20分钟内告警",
                        "expected_outputs": ["问题清单"],
                        "stakeholders": ["城市管理部门"],
                        "constraints": ["必须人工复核"],
                    },
                    ensure_ascii=False,
                ),
                model_name="example-chat",
                prompt_tokens=20,
                completion_tokens=30,
            )

    model = LLMInterviewExtractionModel(StubClient())
    result, invocation = await model.extract_with_response(
        "城市管理部门希望在A区巡查生活垃圾暴露点。"
    )

    assert result.department_alias == "城市管理部门"
    assert result.task_objects == ["生活垃圾暴露点"]
    assert result.constraints == ["必须人工复核"]
    assert invocation.prompt_tokens == 20

    class InvalidClient:
        async def generate(self, request: LLMRequest):  # type: ignore[no-untyped-def]
            from app.llm.base import LLMResponse

            del request
            return LLMResponse(
                content="not-json",
                model_name="example-chat",
                prompt_tokens=1,
                completion_tokens=1,
            )

    with pytest.raises(ModelInvocationError, match="structured") as invalid_json:
        await LLMInterviewExtractionModel(InvalidClient()).extract("测试")
    assert invalid_json.value.__cause__ is None

    class InvalidScenarioClient:
        async def generate(self, request: LLMRequest):  # type: ignore[no-untyped-def]
            from app.llm.base import LLMResponse

            del request
            return LLMResponse(
                content=json.dumps({"scenario_type": "urban_governance_typo"}),
                model_name="example-chat",
                prompt_tokens=1,
                completion_tokens=1,
            )

    with pytest.raises(ModelInvocationError, match="structured") as invalid_scenario:
        await LLMInterviewExtractionModel(InvalidScenarioClient()).extract("测试")
    assert invalid_scenario.value.__cause__ is None


@pytest.mark.asyncio
async def test_llm_interview_dialogue_only_rephrases_controlled_questions() -> None:
    class StubClient:
        async def generate(self, request: LLMRequest):  # type: ignore[no-untyped-def]
            from app.llm.base import LLMResponse

            assert request.metadata["response_format"] == {"type": "json_object"}
            assert "任务所在地区" in request.prompt
            assert "河道" in request.prompt
            assert "不得新增" in request.system_prompt
            assert "理解总结" in request.system_prompt
            assert "当前判断" in request.system_prompt
            return LLMResponse(
                content=json.dumps(
                    {"message": ("我已记录这是河道巡查需求。为了继续梳理，请告诉我任务所在地区。")},
                    ensure_ascii=False,
                ),
                model_name="example-chat",
            )

    model = LLMInterviewDialogueModel(StubClient())
    message = await model.compose_follow_up(
        questions=["任务所在地区或管辖区域是什么？"],
        known_facts=["作业对象：河道"],
    )

    assert message.startswith("我已记录")


@pytest.mark.asyncio
async def test_openai_compatible_embedding_batches_and_rejects_wrong_dimensions() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://models.example/v1/embeddings"
        payload = json.loads(request.content)
        assert payload["input"] in (["河道巡查", "桥梁巡检"], ["河道巡查"])
        if len(payload["input"]) == 1:
            return httpx.Response(
                200,
                json={"data": [{"index": 0, "embedding": [1.0, 0.0, 0.0, 0.0]}]},
            )
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0, 0.0, 0.0]},
                    {"index": 0, "embedding": [1.0, 0.0, 0.0, 0.0]},
                ]
            },
        )

    provider = OpenAICompatibleEmbeddingProvider(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-embedding",
        dimensions=4,
        http_client=_mock_client(httpx.MockTransport(handler)),
    )

    vectors = await provider.embed_documents(["河道巡查", "桥梁巡检"])
    assert vectors == [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
    assert await provider.embed_query("河道巡查") == [1.0, 0.0, 0.0, 0.0]

    def wrong_dimension(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0]}]})

    invalid = OpenAICompatibleEmbeddingProvider(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-embedding",
        dimensions=4,
        http_client=_mock_client(httpx.MockTransport(wrong_dimension)),
    )
    with pytest.raises(EmbeddingProviderError, match="dimension"):
        await invalid.embed_query("测试")

    def duplicate_index(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 0, "embedding": [1.0, 0.0, 0.0, 0.0]},
                    {"index": 0, "embedding": [0.0, 1.0, 0.0, 0.0]},
                ]
            },
        )

    duplicate = OpenAICompatibleEmbeddingProvider(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-embedding",
        dimensions=4,
        http_client=_mock_client(httpx.MockTransport(duplicate_index)),
    )
    with pytest.raises(EmbeddingProviderError, match="envelope"):
        await duplicate.embed_documents(["河道巡查", "桥梁巡检"])


@pytest.mark.asyncio
async def test_openai_compatible_reranker_validates_result_indices() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["query"] == "河道异常"
        assert payload["documents"] == ["桥梁巡检", "河道异常告警"]
        return httpx.Response(
            200,
            json={
                "results": [
                    {"index": 1, "relevance_score": 0.98},
                    {"index": 0, "relevance_score": 0.12},
                ]
            },
        )

    reranker = OpenAICompatibleReranker(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-reranker",
        http_client=_mock_client(httpx.MockTransport(handler)),
    )
    scores = await reranker.rerank("河道异常", ["桥梁巡检", "河道异常告警"], top_n=2)
    assert [(item.index, item.score) for item in scores] == [(1, 0.98), (0, 0.12)]

    def invalid(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": [{"index": 4, "relevance_score": 0.9}]})

    invalid_reranker = OpenAICompatibleReranker(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-reranker",
        http_client=_mock_client(httpx.MockTransport(invalid)),
    )
    with pytest.raises(RerankerError, match="index"):
        await invalid_reranker.rerank("测试", ["候选"], top_n=1)

    def partial(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"results": [{"index": 0, "relevance_score": 0.9}]},
        )

    partial_reranker = OpenAICompatibleReranker(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-reranker",
        http_client=_mock_client(httpx.MockTransport(partial)),
    )
    with pytest.raises(RerankerError, match="index"):
        await partial_reranker.rerank("测试", ["候选一", "候选二"], top_n=2)

    def protocol_failure(_: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("synthetic protocol failure")

    failing_reranker = OpenAICompatibleReranker(
        api_base="https://models.example/v1",
        api_key="test-secret",
        model_name="example-reranker",
        max_retries=0,
        http_client=_mock_client(httpx.MockTransport(protocol_failure)),
    )
    with pytest.raises(RerankerError, match="provider request failed"):
        await failing_reranker.rerank("测试", ["候选"], top_n=1)
