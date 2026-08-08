"""In-memory requirement report provider (test / E2E harness use).

Resolves requirement ids to report display info from an in-memory requirement
repository. Used by the E2E backend harness and by unit tests; production uses
:class:`app.services.report_export.SqlAlchemyRequirementReportProvider`.
Unknown / invalid ids stay listed with blank text (honesty-first), never guessed.
"""

from __future__ import annotations

from uuid import UUID

from app.repositories.requirements import InMemoryRequirementRepository
from app.services.report_export import RequirementReportInfo


class InMemoryRequirementReportProvider:
    def __init__(self, repository: InMemoryRequirementRepository) -> None:
        self._repository = repository

    async def resolve(self, requirement_ids: list[str]) -> dict[str, RequirementReportInfo]:
        out: dict[str, RequirementReportInfo] = {}
        for raw_id in requirement_ids:
            try:
                requirement_id = UUID(raw_id)
            except ValueError:
                out[raw_id] = RequirementReportInfo(requirement_id=raw_id)
                continue
            draft = await self._repository.get(requirement_id)
            if draft is None:
                out[raw_id] = RequirementReportInfo(requirement_id=raw_id)
                continue
            out[raw_id] = RequirementReportInfo(
                requirement_id=raw_id,
                title=draft.title.value,
                description=draft.business_problem.value,
            )
        return out


def build_in_memory_report_provider(
    repository: InMemoryRequirementRepository,
) -> InMemoryRequirementReportProvider:
    return InMemoryRequirementReportProvider(repository)
