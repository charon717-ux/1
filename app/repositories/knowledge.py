from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy import cast, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KnowledgeChunkRecord, KnowledgeDocumentRecord
from app.schemas.domain import DataClassification
from app.schemas.retrieval import (
    IndexedKnowledgeDocument,
    KnowledgeChunk,
    RetrievalCandidate,
    RetrievalQuery,
    StoredKnowledgeDocument,
)


class KnowledgeRepository(Protocol):
    async def save(
        self,
        document: StoredKnowledgeDocument,
        chunks: list[KnowledgeChunk],
    ) -> None: ...

    async def list_candidates(
        self,
        query: RetrievalQuery,
        query_embedding: list[float],
        *,
        embedding_profile: str,
        embedding_model: str,
    ) -> list[RetrievalCandidate]: ...

    async def list_indexed_documents(
        self, *, limit: int, offset: int
    ) -> tuple[int, list[IndexedKnowledgeDocument]]: ...


def _scope_allows(
    document: StoredKnowledgeDocument,
    query: RetrievalQuery,
    *,
    global_jurisdiction_ids: frozenset[str],
    general_scenario_types: frozenset[str],
) -> bool:
    jurisdiction_allowed = document.jurisdiction_id == query.jurisdiction_id or (
        document.jurisdiction_id in global_jurisdiction_ids
    )
    department_allowed = document.department_id in {None, query.department_id}
    scenario_allowed = query.scenario_type in document.scenario_types or bool(
        general_scenario_types.intersection(document.scenario_types)
    )
    date_allowed = (document.effective_from is None or document.effective_from <= query.as_of) and (
        document.effective_to is None or document.effective_to >= query.as_of
    )
    classification_allowed = document.data_classification in query.allowed_classifications
    permission_allowed = set(document.permission_tags).issubset(query.permission_tags)
    return all(
        (
            jurisdiction_allowed,
            department_allowed,
            scenario_allowed,
            date_allowed,
            classification_allowed,
            permission_allowed,
        )
    )


class InMemoryKnowledgeRepository:
    def __init__(
        self,
        *,
        global_jurisdiction_ids: list[str] | None = None,
        general_scenario_types: list[str] | None = None,
    ) -> None:
        self.documents: dict[UUID, StoredKnowledgeDocument] = {}
        self.chunks: dict[str, KnowledgeChunk] = {}
        self.last_ranked_document_ids: list[UUID] = []
        self._global_jurisdiction_ids = frozenset(global_jurisdiction_ids or ["national"])
        self._general_scenario_types = frozenset(general_scenario_types or ["general"])

    async def save(
        self,
        document: StoredKnowledgeDocument,
        chunks: list[KnowledgeChunk],
    ) -> None:
        self.documents[document.document_id] = document.model_copy(deep=True)
        for chunk in chunks:
            self.chunks[chunk.chunk_id] = chunk.model_copy(deep=True)

    async def list_candidates(
        self,
        query: RetrievalQuery,
        query_embedding: list[float],
        *,
        embedding_profile: str,
        embedding_model: str,
    ) -> list[RetrievalCandidate]:
        del query_embedding
        candidates: list[RetrievalCandidate] = []
        ranked_document_ids: list[UUID] = []
        for chunk in self.chunks.values():
            document = self.documents[chunk.document_id]
            if not _scope_allows(
                document,
                query,
                global_jurisdiction_ids=self._global_jurisdiction_ids,
                general_scenario_types=self._general_scenario_types,
            ):
                continue
            ranking_embedding = (
                chunk.semantic_embedding
                if embedding_profile == "semantic_v2"
                and chunk.semantic_embedding_profile == embedding_profile
                and chunk.semantic_embedding_model == embedding_model
                else chunk.embedding
            )
            if embedding_profile == "semantic_v2" and (
                chunk.semantic_embedding is None
                or chunk.semantic_embedding_profile != embedding_profile
                or chunk.semantic_embedding_model != embedding_model
            ):
                continue
            candidates.append(
                RetrievalCandidate(
                    document=document.model_copy(deep=True),
                    chunk=chunk.model_copy(deep=True),
                    ranking_embedding=ranking_embedding,
                )
            )
            if document.document_id not in ranked_document_ids:
                ranked_document_ids.append(document.document_id)
        self.last_ranked_document_ids = ranked_document_ids
        return candidates

    async def list_indexed_documents(
        self, *, limit: int, offset: int
    ) -> tuple[int, list[IndexedKnowledgeDocument]]:
        indexed_ids = {chunk.document_id for chunk in self.chunks.values()}
        documents = [
            document
            for document_id, document in self.documents.items()
            if document_id in indexed_ids
            and document.data_classification
            in {DataClassification.PUBLIC, DataClassification.SYNTHETIC}
        ]
        documents.sort(
            key=lambda document: (document.created_at, document.document_id.hex), reverse=True
        )
        items = [
            IndexedKnowledgeDocument(
                document_id=document.document_id,
                title=document.title,
                document_type=document.document_type,
                jurisdiction_id=document.jurisdiction_id,
                version=document.version,
                source_url=document.source_url,
                effective_from=document.effective_from,
                effective_to=document.effective_to,
                indexed_chunk_count=sum(
                    1 for chunk in self.chunks.values() if chunk.document_id == document.document_id
                ),
                indexed_at=document.created_at,
            )
            for document in documents[offset : offset + limit]
        ]
        return len(documents), items


class SqlAlchemyKnowledgeRepository:
    def __init__(
        self,
        session: AsyncSession,
        *,
        global_jurisdiction_ids: list[str] | None = None,
        general_scenario_types: list[str] | None = None,
    ) -> None:
        self._session = session
        self._global_jurisdiction_ids = frozenset(global_jurisdiction_ids or ["national"])
        self._general_scenario_types = frozenset(general_scenario_types or ["general"])

    async def save(
        self,
        document: StoredKnowledgeDocument,
        chunks: list[KnowledgeChunk],
    ) -> None:
        self._session.add(
            KnowledgeDocumentRecord(
                id=document.document_id,
                title=document.title,
                document_type=document.document_type,
                jurisdiction_id=document.jurisdiction_id,
                department_id=document.department_id,
                scenario_types=document.scenario_types,
                effective_from=document.effective_from,
                effective_to=document.effective_to,
                source_url=str(document.source_url) if document.source_url is not None else None,
                source_level=document.source_level,
                authority_level=document.authority_level,
                data_classification=document.data_classification.value,
                permission_tags=document.permission_tags,
                version=document.version,
                checksum=document.checksum,
                created_at=document.created_at,
            )
        )
        await self._session.flush()
        self._session.add_all(
            [
                KnowledgeChunkRecord(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    ordinal=chunk.ordinal,
                    content=chunk.content,
                    start_char=chunk.start_char,
                    end_char=chunk.end_char,
                    embedding=chunk.embedding,
                    semantic_embedding=chunk.semantic_embedding,
                    semantic_embedding_profile=chunk.semantic_embedding_profile,
                    semantic_embedding_model=chunk.semantic_embedding_model,
                    permission_tags=chunk.permission_tags,
                )
                for chunk in chunks
            ]
        )
        await self._session.flush()

    async def list_candidates(
        self,
        query: RetrievalQuery,
        query_embedding: list[float],
        *,
        embedding_profile: str,
        embedding_model: str,
    ) -> list[RetrievalCandidate]:
        base_filters = (
            KnowledgeDocumentRecord.jurisdiction_id.in_(
                [query.jurisdiction_id, *sorted(self._global_jurisdiction_ids)]
            ),
            or_(
                KnowledgeDocumentRecord.department_id.is_(None),
                KnowledgeDocumentRecord.department_id == query.department_id,
            ),
            or_(
                KnowledgeDocumentRecord.effective_from.is_(None),
                KnowledgeDocumentRecord.effective_from <= query.as_of,
            ),
            or_(
                KnowledgeDocumentRecord.effective_to.is_(None),
                KnowledgeDocumentRecord.effective_to >= query.as_of,
            ),
            KnowledgeDocumentRecord.data_classification.in_(
                [classification.value for classification in query.allowed_classifications]
            ),
        )
        dialect_name = self._session.get_bind().dialect.name
        rows: list[
            tuple[
                KnowledgeDocumentRecord,
                KnowledgeChunkRecord,
                float | None,
                float | None,
            ]
        ]
        if dialect_name == "postgresql":
            scenario_values = cast(KnowledgeDocumentRecord.scenario_types, JSONB)
            required_permissions = cast(KnowledgeDocumentRecord.permission_tags, JSONB)
            scenario_filters = [scenario_values.contains([query.scenario_type])]
            scenario_filters.extend(
                scenario_values.contains([scenario_type])
                for scenario_type in sorted(self._general_scenario_types)
            )
            postgres_scope_filters = (
                or_(*scenario_filters),
                required_permissions.contained_by(query.permission_tags),
            )
            keyword_expression = func.ts_rank_cd(
                func.to_tsvector("simple", KnowledgeChunkRecord.content),
                func.plainto_tsquery("simple", query.query),
            ).label("keyword_score")
            active_embedding = (
                KnowledgeChunkRecord.semantic_embedding
                if embedding_profile == "semantic_v2"
                else KnowledgeChunkRecord.embedding
            )
            vector_expression = (1.0 - active_embedding.cosine_distance(query_embedding)).label(
                "vector_score"
            )
            profile_filters = (
                (
                    KnowledgeChunkRecord.semantic_embedding.is_not(None),
                    KnowledgeChunkRecord.semantic_embedding_profile == embedding_profile,
                    KnowledgeChunkRecord.semantic_embedding_model == embedding_model,
                )
                if embedding_profile == "semantic_v2"
                else ()
            )
            statement = (
                select(
                    KnowledgeDocumentRecord,
                    KnowledgeChunkRecord,
                    keyword_expression,
                    vector_expression,
                )
                .join(
                    KnowledgeChunkRecord,
                    KnowledgeChunkRecord.document_id == KnowledgeDocumentRecord.id,
                )
                .where(*base_filters, *postgres_scope_filters, *profile_filters)
            )
            result = await self._session.execute(statement)
            rows = [(row[0], row[1], row[2], row[3]) for row in result]
        else:
            statement = (
                select(KnowledgeDocumentRecord, KnowledgeChunkRecord)
                .join(
                    KnowledgeChunkRecord,
                    KnowledgeChunkRecord.document_id == KnowledgeDocumentRecord.id,
                )
                .where(*base_filters)
            )
            result = await self._session.execute(statement)
            rows = [(row[0], row[1], None, None) for row in result]

        candidates: list[RetrievalCandidate] = []
        for document_record, chunk_record, keyword_score, vector_score in rows:
            document = _document_from_record(document_record)
            if not _scope_allows(
                document,
                query,
                global_jurisdiction_ids=self._global_jurisdiction_ids,
                general_scenario_types=self._general_scenario_types,
            ):
                continue
            ranking_embedding = (
                list(chunk_record.semantic_embedding)
                if embedding_profile == "semantic_v2"
                and chunk_record.semantic_embedding is not None
                and chunk_record.semantic_embedding_profile == embedding_profile
                and chunk_record.semantic_embedding_model == embedding_model
                else list(chunk_record.embedding)
            )
            if embedding_profile == "semantic_v2" and (
                chunk_record.semantic_embedding is None
                or chunk_record.semantic_embedding_profile != embedding_profile
                or chunk_record.semantic_embedding_model != embedding_model
            ):
                continue
            candidates.append(
                RetrievalCandidate(
                    document=document,
                    chunk=KnowledgeChunk(
                        chunk_id=chunk_record.chunk_id,
                        document_id=chunk_record.document_id,
                        ordinal=chunk_record.ordinal,
                        content=chunk_record.content,
                        start_char=chunk_record.start_char,
                        end_char=chunk_record.end_char,
                        embedding=list(chunk_record.embedding),
                        semantic_embedding=(
                            list(chunk_record.semantic_embedding)
                            if chunk_record.semantic_embedding is not None
                            else None
                        ),
                        semantic_embedding_profile=chunk_record.semantic_embedding_profile,
                        semantic_embedding_model=chunk_record.semantic_embedding_model,
                        permission_tags=chunk_record.permission_tags,
                    ),
                    keyword_score=float(keyword_score) if keyword_score is not None else None,
                    vector_score=float(vector_score) if vector_score is not None else None,
                    ranking_embedding=ranking_embedding,
                )
            )
        return candidates

    async def list_indexed_documents(
        self, *, limit: int, offset: int
    ) -> tuple[int, list[IndexedKnowledgeDocument]]:
        safe_classifications = [
            DataClassification.PUBLIC.value,
            DataClassification.SYNTHETIC.value,
        ]
        indexed_documents = (
            select(KnowledgeDocumentRecord.id)
            .join(
                KnowledgeChunkRecord,
                KnowledgeChunkRecord.document_id == KnowledgeDocumentRecord.id,
            )
            .where(KnowledgeDocumentRecord.data_classification.in_(safe_classifications))
            .group_by(KnowledgeDocumentRecord.id)
        )
        total_result = await self._session.execute(
            select(func.count()).select_from(indexed_documents.subquery())
        )
        total = int(total_result.scalar_one())
        statement = (
            select(
                KnowledgeDocumentRecord,
                func.count(KnowledgeChunkRecord.chunk_id).label("indexed_chunk_count"),
            )
            .join(
                KnowledgeChunkRecord,
                KnowledgeChunkRecord.document_id == KnowledgeDocumentRecord.id,
            )
            .where(KnowledgeDocumentRecord.data_classification.in_(safe_classifications))
            .group_by(KnowledgeDocumentRecord.id)
            .order_by(KnowledgeDocumentRecord.created_at.desc(), KnowledgeDocumentRecord.id.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self._session.execute(statement)
        items = [
            IndexedKnowledgeDocument(
                document_id=record.id,
                title=record.title,
                document_type=record.document_type,
                jurisdiction_id=record.jurisdiction_id,
                version=record.version,
                source_url=record.source_url,
                effective_from=record.effective_from,
                effective_to=record.effective_to,
                indexed_chunk_count=int(chunk_count),
                indexed_at=record.created_at,
            )
            for record, chunk_count in result.all()
        ]
        return total, items


def _document_from_record(record: KnowledgeDocumentRecord) -> StoredKnowledgeDocument:
    return StoredKnowledgeDocument(
        document_id=record.id,
        title=record.title,
        document_type=record.document_type,
        jurisdiction_id=record.jurisdiction_id,
        department_id=record.department_id,
        scenario_types=record.scenario_types,
        effective_from=record.effective_from,
        effective_to=record.effective_to,
        source_url=record.source_url,
        source_level=record.source_level,
        authority_level=record.authority_level,
        data_classification=DataClassification(record.data_classification),
        permission_tags=record.permission_tags,
        version=record.version,
        checksum=record.checksum,
        created_at=record.created_at,
    )
