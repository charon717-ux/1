from __future__ import annotations

import re
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.llm.base import ModelInvocationError
from app.services.agent_workflow import AgentWorkflowError
from app.services.document_ingestion import DocumentProcessingError
from app.services.interviews import InterviewError
from app.services.knowledge import KnowledgeRetrievalError
from app.services.requirement_relation_service import RequirementRelationError


class ApiError(Exception):
    def __init__(self, *, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        _request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "REQUEST_VALIDATION_FAILED",
                    "message": "Request validation failed",
                }
            },
        )

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(DocumentProcessingError)
    async def handle_document_error(
        _request: Request, exc: DocumentProcessingError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(InterviewError)
    async def handle_interview_error(_request: Request, exc: InterviewError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(KnowledgeRetrievalError)
    async def handle_knowledge_error(
        _request: Request, exc: KnowledgeRetrievalError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(AgentWorkflowError)
    async def handle_agent_workflow_error(
        _request: Request, exc: AgentWorkflowError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequirementRelationError)
    async def handle_requirement_relation_error(
        _request: Request, exc: RequirementRelationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(ModelInvocationError)
    async def handle_model_invocation_error(
        request: Request, exc: ModelInvocationError
    ) -> JSONResponse:
        request_id = _safe_request_id(request)
        return JSONResponse(
            status_code=502,
            headers={"X-Request-ID": request_id},
            content={
                "error": {
                    "code": exc.code,
                    "message": "Model provider request failed",
                    "request_id": request_id,
                }
            },
        )


def _safe_request_id(request: Request) -> str:
    supplied = request.headers.get("X-Request-ID", "")
    if re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", supplied):
        return supplied
    return uuid4().hex
