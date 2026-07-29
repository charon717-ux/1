from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CapabilityProfileRecord
from app.schemas.domain import CapabilityProfile, EvidenceReference


class CapabilityRepository(Protocol):
    async def save(self, profile: CapabilityProfile) -> None: ...

    async def list_all(self) -> list[CapabilityProfile]: ...


class InMemoryCapabilityRepository:
    def __init__(self) -> None:
        self.profiles: dict[UUID, CapabilityProfile] = {}

    async def save(self, profile: CapabilityProfile) -> None:
        self.profiles[profile.id] = profile.model_copy(deep=True)

    async def list_all(self) -> list[CapabilityProfile]:
        return [profile.model_copy(deep=True) for profile in self.profiles.values()]


class SqlAlchemyCapabilityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, profile: CapabilityProfile) -> None:
        await self._session.merge(
            CapabilityProfileRecord(
                id=profile.id,
                provider_alias=profile.provider_alias,
                capability_types=profile.capability_types,
                supported_scenarios=profile.supported_scenarios,
                supported_regions=profile.supported_regions,
                equipment_capabilities=profile.equipment_capabilities,
                data_capabilities=profile.data_capabilities,
                platform_capabilities=profile.platform_capabilities,
                operation_capabilities=profile.operation_capabilities,
                public_qualifications=profile.public_qualifications,
                public_cases=profile.public_cases,
                constraints=profile.constraints,
                evidence_refs=[item.model_dump(mode="json") for item in profile.evidence_refs],
                is_synthetic=profile.is_synthetic,
            )
        )
        await self._session.flush()

    async def list_all(self) -> list[CapabilityProfile]:
        records = (await self._session.scalars(select(CapabilityProfileRecord))).all()
        return [
            CapabilityProfile(
                id=record.id,
                provider_alias=record.provider_alias,
                capability_types=record.capability_types,
                supported_scenarios=record.supported_scenarios,
                supported_regions=record.supported_regions,
                equipment_capabilities=record.equipment_capabilities,
                data_capabilities=record.data_capabilities,
                platform_capabilities=record.platform_capabilities,
                operation_capabilities=record.operation_capabilities,
                public_qualifications=record.public_qualifications,
                public_cases=record.public_cases,
                constraints=record.constraints,
                evidence_refs=[
                    EvidenceReference.model_validate(item) for item in record.evidence_refs
                ],
                is_synthetic=record.is_synthetic,
            )
            for record in records
        ]
