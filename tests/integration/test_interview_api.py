from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_interview_service
from app.config import Settings
from app.interview.fake_model import DeterministicFakeInterviewModel
from app.llm.base import ModelInvocationError
from app.main import create_app
from app.repositories.documents import InMemoryDocumentRepository
from app.repositories.interviews import InMemoryInterviewRepository
from app.services.interviews import InterviewService


@pytest.fixture
async def interview_client() -> AsyncIterator[AsyncClient]:
    service = InterviewService(
        repository=InMemoryInterviewRepository(),
        document_repository=InMemoryDocumentRepository(),
        extraction_model=DeterministicFakeInterviewModel(),
    )
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_interview_service] = lambda: service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_interview_api_completes_editable_human_review_flow(
    interview_client: AsyncClient,
) -> None:
    created = await interview_client.post(
        "/api/interviews",
        json={
            "initial_message": "我们想用无人机巡查河道。",
            "data_classification": "synthetic",
            "max_question_rounds": 5,
        },
    )
    assert created.status_code == 201
    session_id = created.json()["session_id"]
    assert created.json()["status"] == "waiting_for_user"

    answered = await interview_client.post(
        f"/api/interviews/{session_id}/answers",
        json={
            "message": (
                "牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，"
                "发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。"
            )
        },
    )
    assert answered.status_code == 200
    assert answered.json()["status"] == "ready_for_review"

    edited = await interview_client.patch(
        f"/api/interviews/{session_id}/draft",
        json={"changes": {"jurisdiction_id": "B区"}},
    )
    assert edited.status_code == 200
    assert edited.json()["draft"]["jurisdiction_id"]["value"] == "B区"

    confirmed = await interview_client.post(f"/api/interviews/{session_id}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "completed"
    assert confirmed.json()["draft"]["human_review_status"] == "approved"

    fetched = await interview_client.get(f"/api/interviews/{session_id}")
    assert fetched.status_code == 200
    assert fetched.json() == confirmed.json()


@pytest.mark.asyncio
async def test_interview_api_lists_three_versioned_templates(
    interview_client: AsyncClient,
) -> None:
    response = await interview_client.get("/api/scenario-templates")

    assert response.status_code == 200
    assert len(response.json()) == 3
    assert {item["version"] for item in response.json()} == {"1.0.0"}


@pytest.mark.asyncio
async def test_interview_api_uses_stable_error_for_invalid_source(
    interview_client: AsyncClient,
) -> None:
    response = await interview_client.post(
        "/api/interviews",
        json={"data_classification": "synthetic", "max_question_rounds": 5},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INTERVIEW_SOURCE_REQUIRED"


@pytest.mark.asyncio
async def test_request_validation_error_does_not_echo_invalid_sensitive_input(
    interview_client: AsyncClient,
) -> None:
    raw_phone = "13800138000"
    response = await interview_client.post(
        "/api/interviews",
        json={
            "initial_message": raw_phone * 400,
            "data_classification": "synthetic",
            "max_question_rounds": 5,
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "REQUEST_VALIDATION_FAILED",
            "message": "Request validation failed",
        }
    }
    assert raw_phone not in response.text


@pytest.mark.asyncio
async def test_model_invocation_error_returns_stable_redacted_502() -> None:
    class FailingModel:
        prompt_version = "failing-model-v1"

        async def extract(self, text: str):  # type: ignore[no-untyped-def]
            del text
            raise ModelInvocationError("provider-secret-response-fragment")

    service = InterviewService(
        repository=InMemoryInterviewRepository(),
        document_repository=InMemoryDocumentRepository(),
        extraction_model=FailingModel(),
    )
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_interview_service] = lambda: service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/interviews",
            headers={"X-Request-ID": "request-model-1"},
            json={
                "initial_message": "这是匿名化合成需求。",
                "data_classification": "synthetic",
                "max_question_rounds": 5,
            },
        )

    assert response.status_code == 502
    assert response.headers["X-Request-ID"] == "request-model-1"
    assert response.json() == {
        "error": {
            "code": "MODEL_INVOCATION_FAILED",
            "message": "Model provider request failed",
            "request_id": "request-model-1",
        }
    }
    assert "provider-secret-response-fragment" not in response.text
