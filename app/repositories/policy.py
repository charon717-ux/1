"""SQLAlchemy policy-evidence repository (Phase 4A API).

Reads the policy document / version tables and implements the
:class:`PolicyVersionProvider` seam so the production API (and the evaluation
runner) can resolve a retrieval ``document_id`` to its policy version without
guessing. All mapping is explicit and never fabricates a value.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.db.models import PolicyDocumentRecord, PolicyVersionRecord
from app.schemas.policy_evidence import (
    JurisdictionScope,
    PolicyDocument,
    PolicyStatus,
    PolicyVersion,
)


def _to_jurisdiction_scope(raw: object) -> JurisdictionScope | None:
    if not raw or not isinstance(raw, dict):
        return None
    try:
        return JurisdictionScope(**raw)
    except Exception:
        # A malformed stored scope must not crash reads; mark it for review.
        return JurisdictionScope(requires_human_review=True)


def _to_policy_document(record: PolicyDocumentRecord) -> PolicyDocument:
    return PolicyDocument(
        policy_id=record.policy_id,
        policy_family_id=record.policy_family_id,
        title=record.title,
        normalized_title=record.normalized_title,
        document_number=record.document_number,
        knowledge_document_id=record.knowledge_document_id,
        issuing_authorities=list(record.issuing_authorities or []),
        policy_level=record.policy_level,
        jurisdiction_scope=_to_jurisdiction_scope(record.jurisdiction_scope),
        source_url=record.source_url,
        source_type=record.source_type,
        original_file_name=record.original_file_name,
        media_type=record.media_type,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _to_policy_version(record: PolicyVersionRecord) -> PolicyVersion:
    return PolicyVersion(
        version_id=record.version_id,
        policy_id=record.policy_id,
        version_label=record.version_label,
        document_number=None,
        publication_date=record.publication_date,
        effective_from=record.effective_from,
        effective_to=record.effective_to,
        status=PolicyStatus(record.status),
        status_as_of=record.status_as_of,
        issuing_authorities=list(record.issuing_authorities or []),
        jurisdiction_scope=_to_jurisdiction_scope(record.jurisdiction_scope),
        source_document_hash=record.source_document_hash,
        parser_version=record.parser_version,
        extraction_method=record.extraction_method,
        metadata_confidence=float(record.metadata_confidence or 0.0),
        requires_human_review=bool(record.requires_human_review),
        review_status=record.review_status,
        supersedes_version_ids=list(record.supersedes_version_ids or []),
        superseded_by_version_ids=list(record.superseded_by_version_ids or []),
        amends_version_ids=list(record.amends_version_ids or []),
        amended_by_version_ids=list(record.amended_by_version_ids or []),
        repeals_version_ids=list(record.repeals_version_ids or []),
        repealed_by_version_ids=list(record.repealed_by_version_ids or []),
        # NOTE: `candidate_relations` is an additive, optional field populated
        # only by the in-memory seeded E2E repository (which builds PolicyVersion
        # objects directly). The production SQL model stores no such column, so
        # the SQL path intentionally omits it and lets the DTO's
        # `default_factory=list` supply an empty list. This keeps the production
        # default repo untouched.
        references_version_ids=list(record.references_version_ids or []),
    )


class SqlAlchemyPolicyRepository:
    """Async repository over the policy document / version tables."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_policy(self, policy_id: str) -> PolicyDocument | None:
        record = await self._session.get(PolicyDocumentRecord, policy_id)
        return _to_policy_document(record) if record is not None else None

    async def list_versions(self, policy_id: str) -> list[PolicyVersion]:
        result = await self._session.execute(
            select(PolicyVersionRecord)
            .where(PolicyVersionRecord.policy_id == policy_id)
            .order_by(
                PolicyVersionRecord.effective_from.is_(None),
                PolicyVersionRecord.effective_from,
            )
        )
        return [_to_policy_version(row) for row in result.scalars().all()]

    async def get_version(self, version_id: str) -> PolicyVersion | None:
        record = await self._session.get(PolicyVersionRecord, version_id)
        return _to_policy_version(record) if record is not None else None

    async def resolve_for_document(self, document_id: UUID) -> PolicyVersion | None:
        """Resolve the policy version for a retrieval document_id.

        Returns the version with the most recent ``effective_from`` (a
        superseded/expired version is intentionally *not* hidden here -- the
        deterministic applicability review decides whether it applies under the
        query context). Returns ``None`` when no link exists (callers must then
        treat the evidence as ``missing_metadata`` and never guess).
        """
        doc = await self._session.execute(
            select(PolicyDocumentRecord).where(
                PolicyDocumentRecord.knowledge_document_id == document_id
            )
        )
        record = doc.scalars().first()
        if record is None:
            return None
        versions = await self.list_versions(record.policy_id)
        if not versions:
            return None
        return versions[0]


class SyncPolicyVersionProvider:
    """Synchronous :class:`PolicyVersionProvider` backed by the SQL DB.

    The upgraded ``search_policy_evidence`` tool is invoked from an async
    endpoint but resolves the version *synchronously*, so this provider uses a
    sync ``Session`` over the same database. It never fabricates a version:
    a missing link yields ``None`` (callers treat that as ``missing_metadata``).
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def resolve_for_document(self, document_id: UUID) -> PolicyVersion | None:
        doc = (
            self._session.execute(
                select(PolicyDocumentRecord).where(
                    PolicyDocumentRecord.knowledge_document_id == document_id
                )
            )
            .scalars()
            .first()
        )
        if doc is None:
            return None
        versions = (
            self._session.execute(
                select(PolicyVersionRecord)
                .where(PolicyVersionRecord.policy_id == doc.policy_id)
                .order_by(
                    PolicyVersionRecord.effective_from.is_(None),
                    PolicyVersionRecord.effective_from,
                )
            )
            .scalars()
            .all()
        )
        if not versions:
            return None
        return _to_policy_version(versions[0])
