from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from app.evaluation.retrieval_metrics import compute_ranked_retrieval_metrics
from app.schemas.evaluation import RetrievalEvaluationCase


def test_ranked_retrieval_metrics_use_unique_documents_and_graded_relevance() -> None:
    metrics = compute_ranked_retrieval_metrics(
        retrieved_chunks=[("无关材料", 0), ("高相关材料", 0), ("相关材料", 0), ("相关材料", 1)],
        document_relevance={"高相关材料": 3, "相关材料": 2, "无关材料": 0},
        chunk_relevance={("高相关材料", 0): 3, ("相关材料", 0): 2},
    )

    assert metrics.document_recall_at_5 == 1.0
    assert metrics.document_precision_at_5 == 2 / 3
    assert metrics.hit_at_1 == 0.0
    assert metrics.hit_at_5 == 1.0
    assert metrics.mrr_at_10 == 0.5
    expected_dcg = 7 / math.log2(3) + 3 / math.log2(4)
    expected_idcg = 7 / math.log2(2) + 3 / math.log2(3)
    assert metrics.ndcg_at_10 == expected_dcg / expected_idcg
    assert metrics.chunk_recall_at_5 == 1.0


def test_ranked_retrieval_metrics_handle_empty_results_without_inventing_success() -> None:
    metrics = compute_ranked_retrieval_metrics(
        retrieved_chunks=[],
        document_relevance={"应命中材料": 3},
        chunk_relevance={("应命中材料", 0): 3},
    )

    assert metrics.document_recall_at_5 == 0.0
    assert metrics.document_precision_at_5 == 0.0
    assert metrics.hit_at_1 == 0.0
    assert metrics.hit_at_5 == 0.0
    assert metrics.mrr_at_10 == 0.0
    assert metrics.ndcg_at_10 == 0.0
    assert metrics.chunk_recall_at_5 == 0.0


def test_ranked_retrieval_metrics_are_unavailable_without_positive_labels() -> None:
    metrics = compute_ranked_retrieval_metrics(
        retrieved_chunks=[("无关材料", 0)],
        document_relevance={"无关材料": 0},
        chunk_relevance={},
    )

    assert metrics.document_recall_at_5 is None
    assert metrics.document_precision_at_5 is None
    assert metrics.hit_at_1 is None
    assert metrics.hit_at_5 is None
    assert metrics.mrr_at_10 is None
    assert metrics.ndcg_at_10 is None
    assert metrics.chunk_recall_at_5 is None


def test_retrieval_labels_cannot_reference_a_document_outside_the_case() -> None:
    with pytest.raises(ValidationError, match="relevance grades must reference documents"):
        RetrievalEvaluationCase.model_validate(
            {
                "case_id": "invalid-label",
                "kind": "retrieval",
                "documents": [
                    {
                        "title": "已入集材料",
                        "content": "合成评测内容",
                        "jurisdiction_id": "A区",
                        "scenario_types": ["general"],
                        "permission_tags": ["analyst"],
                    }
                ],
                "query": {
                    "text": "评测问题",
                    "jurisdiction_id": "A区",
                    "scenario_type": "general",
                    "as_of": "2026-07-16",
                    "permission_tags": ["analyst"],
                },
                "allowed_jurisdictions": ["A区", "national"],
                "relevance_grades": {"集外材料": 3},
            }
        )
