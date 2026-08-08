"""P1-2 report-export endpoint.

``POST /api/reports/export?format=docx|xlsx`` -- the frontend posts the analysis
result it already holds; the backend resolves requirement texts from the
requirement repository and returns a Word/Excel file for download.

Pure deterministic rendering (see :mod:`app.services.report_export`): no model
call, nothing fabricated, honesty footer included.
"""

from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.schemas.report_export import ReportExportRequest
from app.services.report_export import (
    RequirementReportProvider,
    SqlAlchemyRequirementReportProvider,
    render_docx,
    render_xlsx,
)

router = APIRouter(prefix="/api/reports", tags=["reports"])


def get_report_requirement_provider(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SqlAlchemyRequirementReportProvider:
    return SqlAlchemyRequirementReportProvider(session)


@router.post("/export", response_class=Response)
async def export_report(
    request: ReportExportRequest,
    provider: Annotated[RequirementReportProvider, Depends(get_report_requirement_provider)],
    format: Annotated[
        Literal["docx", "xlsx"], Query(description="report format: docx or xlsx")
    ] = "docx",
) -> Response:
    requirements = await provider.resolve(request.requirement_ids)
    stem = f"低空需求分析报告-{request.analysis_id[:8]}"

    if format == "xlsx":
        content = render_xlsx(request, requirements)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"{stem}.xlsx"
    else:
        content = render_docx(request, requirements)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        filename = f"{stem}.docx"

    disposition = f"attachment; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": disposition},
    )
