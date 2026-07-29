from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import RequirementDraftRecord
from app.schemas.domain import RequirementDraft


class RequirementRepository(Protocol):
    async def save(self, requirement: RequirementDraft) -> None: ...

    async def get(self, requirement_id: UUID) -> RequirementDraft | None: ...


class InMemoryRequirementRepository:
    def __init__(self) -> None:
        self.requirements: dict[UUID, RequirementDraft] = {}

    async def save(self, requirement: RequirementDraft) -> None:
        self.requirements[requirement.id] = requirement.model_copy(deep=True)

    async def get(self, requirement_id: UUID) -> RequirementDraft | None:
        requirement = self.requirements.get(requirement_id)
        return requirement.model_copy(deep=True) if requirement is not None else None


class SqlAlchemyRequirementRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, requirement: RequirementDraft) -> None:
        await self._session.merge(_record_from_requirement(requirement))
        await self._session.flush()

    async def get(self, requirement_id: UUID) -> RequirementDraft | None:
        record = await self._session.get(RequirementDraftRecord, requirement_id)
        if record is None:
            return None
        return RequirementDraft.model_validate(record.requirement_data)


def _record_from_requirement(requirement: RequirementDraft) -> RequirementDraftRecord:
    return RequirementDraftRecord(
        id=requirement.id,
        title=requirement.title.model_dump(mode="json"),
        source_type=requirement.source_type.value,
        department_alias=requirement.department_alias.model_dump(mode="json"),
        jurisdiction_id=requirement.jurisdiction_id.value,
        jurisdiction_value=requirement.jurisdiction_id.model_dump(mode="json"),
        scenario_type=requirement.scenario_type.value,
        scenario_value=requirement.scenario_type.model_dump(mode="json"),
        business_problem=requirement.business_problem.model_dump(mode="json"),
        requirement_data=requirement.model_dump(mode="json"),
        data_classification=requirement.data_classification.value,
        processing_status=requirement.processing_status.value,
        human_review_status=requirement.human_review_status.value,
        workflow_version=requirement.workflow_version,
        created_at=requirement.created_at,
        updated_at=requirement.updated_at,
    )
