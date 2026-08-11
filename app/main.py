from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
    force=True,
)

from app.api.agent_chat_routes import router as agent_chat_router
from app.api.agent_routes import router as agent_router
from app.api.document_routes import router as document_router
from app.api.evaluation_routes import router as evaluation_router
from app.api.export_routes import router as export_router
from app.api.interview_routes import router as interview_router
from app.api.knowledge_routes import router as knowledge_router
from app.api.pipeline_routes import router as pipeline_router
from app.api.policy_evidence_routes import router as policy_evidence_router
from app.api.report_routes import router as report_router
from app.api.requirement_relation_routes import router as requirement_relation_router
from app.api.routes import router
from app.config import Settings, get_settings
from app.exceptions import register_exception_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()
    app = FastAPI(
        title="低空场景需求工程多智能体系统",
        description="面向公开与合成数据的需求工程辅助原型",
        version=app_settings.app_version,
    )
    app.state.settings = app_settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=app_settings.cors_allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    register_exception_handlers(app)
    app.include_router(router)
    app.include_router(document_router)
    app.include_router(interview_router)
    app.include_router(knowledge_router)
    app.include_router(agent_router)
    app.include_router(agent_chat_router)
    app.include_router(evaluation_router)
    app.include_router(requirement_relation_router)
    app.include_router(policy_evidence_router)
    app.include_router(report_router)
    app.include_router(export_router)
    app.include_router(pipeline_router)
    return app


app = create_app()
