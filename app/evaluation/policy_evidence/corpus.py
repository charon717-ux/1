"""Offline, deterministic fakes for the policy-evidence evaluation harness.

These stand-ins let the four-strategy runner exercise the *real*
``SearchPolicyEvidenceTool`` (which itself calls the real
``build_evidence_reference_v2`` + ``review_policy_evidence``) without a database,
a network or a model:

* :class:`EvalKnowledgeService` implements the ``search`` interface the tool
  expects, filtering a self-contained synthetic corpus by the same
  jurisdiction / scenario / classification / permission rules the production
  service applies (coarse retrieval filter), then returning hits sorted by the
  dataset-provided ``final_score``.
* :class:`EvalVersionProvider` resolves a hit's ``document_id`` to the
  policy-version metadata declared in the dataset (or returns ``None`` to
  simulate a document with no linked version).

The retrieval filter is deliberately *coarser* than the applicability layer: a
national chunk (``CN``) passes for any ``CN-*`` query, while the finer
policy-version jurisdiction is judged afterwards.  That gap is what produces
the ``wrong_region`` rejection and is the whole point of the trust chain.
"""

from __future__ import annotations

from uuid import UUID

from app.schemas.domain import EvidenceReference
from app.schemas.policy_evidence import ApplicabilityStatus, PolicyVersion
from app.schemas.retrieval import (
    KnowledgeChunk,
    RetrievalHit,
    RetrievalQuery,
    RetrievalResponse,
)
from app.services.knowledge import KnowledgeRetrievalService
from app.services.policy_evidence import PolicyVersionProvider

from .schemas import EvalCorpusChunk


def _jurisdiction_passes(chunk_jurisdiction: str, query_jurisdiction: str) -> bool:
    """Coarse retrieval filter: a chunk passes when its jurisdiction is a prefix.

    ``CN`` (national) passes for ``CN-BJ`` / ``CN-SH`` / ``CN``; a province
    chunk ``CN-BJ`` passes only for ``CN-BJ``.
    """

    cparts = [p for p in chunk_jurisdiction.split("-") if p]
    qparts = [p for p in query_jurisdiction.split("-") if p]
    if not cparts or not qparts:
        return False
    if len(cparts) > len(qparts):
        return False
    return qparts[: len(cparts)] == cparts


class EvalKnowledgeService(KnowledgeRetrievalService):
    """A fake ``KnowledgeRetrievalService`` over a synthetic in-memory corpus."""

    def __init__(self, corpus: list[EvalCorpusChunk]) -> None:
        self._corpus = corpus

    async def search(self, query: RetrievalQuery) -> RetrievalResponse:
        allowed = {c.value for c in query.allowed_classifications}
        hits: list[RetrievalHit] = []
        for chunk in self._corpus:
            if not _jurisdiction_passes(chunk.retrieval_jurisdiction, query.jurisdiction_id):
                continue
            if chunk.scenario_type != query.scenario_type:
                continue
            if chunk.data_classification not in allowed:
                continue
            if not set(chunk.permission_tags) & set(query.permission_tags):
                continue
            hits.append(self._build_hit(chunk))
        # Highest score first; stable order for determinism.
        hits.sort(key=lambda h: (-h.final_score, h.chunk.chunk_id))
        limited = hits[: query.limit]
        return RetrievalResponse(
            filtered_candidate_count=len(hits),
            results=limited,
            retrieval_mode="hybrid",
        )

    @staticmethod
    def _build_hit(chunk: EvalCorpusChunk) -> RetrievalHit:
        document_id = UUID(chunk.document_id)
        evidence = EvidenceReference(
            document_id=document_id,
            chunk_id=chunk.chunk_id,
            title=chunk.title,
            source_url=None,
            quoted_summary=chunk.quoted_summary,
            supports_claim=chunk.supports_claim,
            effective_at=None,
            jurisdiction_id=chunk.retrieval_jurisdiction,
        )
        knowledge_chunk = KnowledgeChunk(
            chunk_id=chunk.chunk_id,
            document_id=document_id,
            ordinal=0,
            content=chunk.content,
            start_char=0,
            end_char=max(1, len(chunk.content)),
            page_start=chunk.page_start,
            page_end=chunk.page_start,
            embedding=[0.0, 0.0, 0.0, 0.0],
            permission_tags=list(chunk.permission_tags),
        )
        score = chunk.final_score
        return RetrievalHit(
            evidence=evidence,
            chunk=knowledge_chunk,
            keyword_score=score,
            vector_score=score,
            hybrid_score=score,
            final_score=score,
        )


class EvalVersionProvider(PolicyVersionProvider):
    """Resolves a document id to the dataset-declared policy version (or None)."""

    def __init__(self, versions: dict[str, PolicyVersion | None]) -> None:
        self._versions: dict[UUID, PolicyVersion] = {}
        for key, version in versions.items():
            if version is not None:
                self._versions[UUID(key)] = version

    def resolve_for_document(self, document_id: UUID) -> PolicyVersion | None:
        return self._versions.get(document_id)


def applicability_summary_from_result(
    result_applicability: dict[str, int],
) -> dict[str, int]:
    """Normalize an applicability summary to canonical status keys.

    The tool reports a ``applicability_summary`` keyed by status value; we keep
    it as-is but guard against unknown keys leaking in.
    """

    normalized: dict[str, int] = {}
    for key, value in result_applicability.items():
        if key in {s.value for s in ApplicabilityStatus}:
            normalized[key] = value
    return normalized
