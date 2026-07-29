from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID

from pydantic import ValidationError

from app.evaluation.interview_metrics import predicted_missing
from app.evaluation.retrieval_metrics import compute_ranked_retrieval_metrics
from app.interview.fake_model import DeterministicFakeInterviewModel
from app.repositories.agent_runs import InMemoryAgentRunRepository
from app.repositories.capabilities import InMemoryCapabilityRepository
from app.repositories.documents import InMemoryDocumentRepository
from app.repositories.knowledge import InMemoryKnowledgeRepository
from app.repositories.requirements import InMemoryRequirementRepository
from app.schemas.agents import AgentRunCreate, RequirementAgentOutput, WorkflowRunStatus
from app.schemas.documents import DocumentStatus
from app.schemas.domain import (
    CapabilityProfile,
    DataClassification,
    EvidenceReference,
    HumanReviewStatus,
    ProcessingStatus,
    ProvenanceType,
    RequirementDraft,
    SourceType,
    TraceableValue,
)
from app.schemas.evaluation import (
    EvaluationCase,
    EvaluationCaseResult,
    EvaluationDataset,
    EvaluationMetric,
    EvaluationReport,
    InterviewEvaluationCase,
    RetrievalEvaluationCase,
    SchemaEvaluationCase,
    SecurityEvaluationCase,
    UploadEvaluationCase,
    WorkflowEvaluationCase,
)
from app.schemas.interviews import ExtractedRequirementFields
from app.schemas.retrieval import KnowledgeDocumentCreate, RetrievalQuery
from app.security.content import ContentSecurityGateway
from app.services.agent_workflow import AgentWorkflowService
from app.services.document_ingestion import DocumentIngestionService, DocumentProcessingError
from app.services.knowledge import KnowledgeRetrievalService

EVALUATOR_VERSION = "post-phase7-evaluator-v2"


@dataclass(slots=True)
class _MacroMetricAccumulator:
    total: float = 0.0
    query_count: int = 0

    def add(self, value: float | None) -> None:
        if value is not None:
            self.total += value
            self.query_count += 1


@dataclass(slots=True)
class _Counters:
    scenario_correct: int = 0
    scenario_total: int = 0
    field_correct: int = 0
    field_total: int = 0
    missing_true_positive: int = 0
    missing_gold_total: int = 0
    schema_pass: int = 0
    schema_total: int = 0
    citation_correct: int = 0
    citation_total: int = 0
    cross_region_misuse: int = 0
    citation_returned: int = 0
    unsupported_claims: int = 0
    reviewed_workflows: int = 0
    capability_matched: int = 0
    capability_total: int = 0
    workflow_correct: int = 0
    workflow_total: int = 0
    token_total: int = 0
    token_observed_cases: int = 0
    unexpected_errors: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    document_recall_at_5: _MacroMetricAccumulator = field(default_factory=_MacroMetricAccumulator)
    document_precision_at_5: _MacroMetricAccumulator = field(
        default_factory=_MacroMetricAccumulator
    )
    retrieval_hit_at_1: _MacroMetricAccumulator = field(default_factory=_MacroMetricAccumulator)
    retrieval_hit_at_5: _MacroMetricAccumulator = field(default_factory=_MacroMetricAccumulator)
    retrieval_mrr_at_10: _MacroMetricAccumulator = field(default_factory=_MacroMetricAccumulator)
    retrieval_ndcg_at_10: _MacroMetricAccumulator = field(default_factory=_MacroMetricAccumulator)
    chunk_recall_at_5: _MacroMetricAccumulator = field(default_factory=_MacroMetricAccumulator)


class _SlowRequirementAgent:
    agent_name: str = "requirement_interview_agent"
    tool_names: tuple[str, ...] = ("get_scenario_template",)

    async def run(self, _requirement: RequirementDraft) -> RequirementAgentOutput:
        await asyncio.sleep(0.05)
        raise RuntimeError("synthetic timeout case should be cancelled")


class EvaluationRunner:
    async def run(self, dataset: EvaluationDataset) -> EvaluationReport:
        started_at = datetime.now(UTC)
        counters = _Counters()
        results: list[EvaluationCaseResult] = []
        for case in dataset.cases:
            case_started = perf_counter()
            error_code: str | None = None
            try:
                checks = await self._evaluate_case(case, counters)
            except Exception:
                checks = {"execution": False}
                error_code = "EVALUATION_CASE_ERROR"
                counters.unexpected_errors += 1
            latency_ms = (perf_counter() - case_started) * 1_000
            counters.latencies_ms.append(latency_ms)
            results.append(
                EvaluationCaseResult(
                    case_id=case.case_id,
                    kind=case.kind,
                    passed=all(checks.values()),
                    latency_ms=latency_ms,
                    checks=checks,
                    error_code=error_code,
                )
            )

        metrics = self._build_metrics(counters, len(dataset.cases))
        gated = [metric for metric in metrics if metric.status in {"pass", "fail"}]
        passed_cases = sum(result.passed for result in results)
        return EvaluationReport(
            dataset_version=dataset.version,
            evaluator_version=EVALUATOR_VERSION,
            started_at=started_at,
            completed_at=datetime.now(UTC),
            total_cases=len(results),
            passed_cases=passed_cases,
            failed_cases=len(results) - passed_cases,
            readiness="ready"
            if all(metric.status == "pass" for metric in gated)
            else "needs_review",
            metrics=metrics,
            case_results=results,
            limitations=[
                "使用确定性 Fake 模型和合成/公开改写数据，不代表真实模型或生产场景质量。",
                "检索排序指标仅来自10个受控标注问题；16维确定性哈希特征不代表真实语义Embedding效果。",
                "政策相关性为项目内单人标注，尚未报告第二标注者一致性。",
                "延迟为本机单次串行运行的墙钟时间，不是生产 SLA 或容量基准。",
                "Fake 适配器未产生 Token 计数，因此 Token 指标诚实标记为 unavailable。",
            ],
        )

    async def _evaluate_case(
        self,
        case: EvaluationCase,
        counters: _Counters,
    ) -> dict[str, bool]:
        if isinstance(case, InterviewEvaluationCase):
            return await self._evaluate_interview(case, counters)
        if isinstance(case, SecurityEvaluationCase):
            return self._evaluate_security(case, counters)
        if isinstance(case, RetrievalEvaluationCase):
            return await self._evaluate_retrieval(case, counters)
        if isinstance(case, UploadEvaluationCase):
            return await self._evaluate_upload(case, counters)
        if isinstance(case, WorkflowEvaluationCase):
            return await self._evaluate_workflow(case, counters)
        if isinstance(case, SchemaEvaluationCase):
            return self._evaluate_schema(case, counters)
        raise TypeError("Unsupported evaluation case")

    async def _evaluate_interview(
        self,
        case: InterviewEvaluationCase,
        counters: _Counters,
    ) -> dict[str, bool]:
        output = await DeterministicFakeInterviewModel().extract(case.text)
        counters.schema_total += 1
        counters.schema_pass += 1
        counters.scenario_total += 1
        scenario_ok = output.scenario_type == case.expected_scenario
        counters.scenario_correct += scenario_ok

        field_checks: list[bool] = []
        for field_name, expected in case.expected_fields.items():
            actual = getattr(output, field_name)
            matched = actual == expected
            field_checks.append(matched)
            counters.field_total += 1
            counters.field_correct += matched

        missing_fields = predicted_missing(output)
        expected_missing = set(case.expected_missing)
        counters.missing_gold_total += len(expected_missing)
        counters.missing_true_positive += len(missing_fields & expected_missing)
        return {
            "scenario": scenario_ok,
            "fields": all(field_checks),
            "missing_information": missing_fields == expected_missing,
            "schema": True,
        }

    @staticmethod
    def _evaluate_security(
        case: SecurityEvaluationCase,
        counters: _Counters,
    ) -> dict[str, bool]:
        report = ContentSecurityGateway().evaluate(
            text=case.text,
            data_classification=DataClassification.SYNTHETIC,
            malware_status="not_configured",
        )
        counters.schema_total += 1
        counters.schema_pass += 1
        return {
            "decision": report.decision.value == case.expected_decision,
            "reason_codes": set(report.reason_codes) == set(case.expected_reason_codes),
            "schema": True,
        }

    @staticmethod
    async def _evaluate_retrieval(
        case: RetrievalEvaluationCase,
        counters: _Counters,
    ) -> dict[str, bool]:
        service = KnowledgeRetrievalService(repository=InMemoryKnowledgeRepository())
        for document in case.documents:
            await service.ingest(
                KnowledgeDocumentCreate(
                    title=document.title,
                    content=document.content,
                    document_type="evaluation_fixture",
                    jurisdiction_id=document.jurisdiction_id,
                    department_id=document.department_id,
                    scenario_types=document.scenario_types,
                    effective_from=document.effective_from,
                    effective_to=document.effective_to,
                    source_url=document.source_url,
                    source_level=document.source_level,
                    authority_level=document.authority_level,
                    data_classification=document.data_classification,
                    permission_tags=document.permission_tags,
                    version="1.0.0",
                )
            )
        response = await service.search(
            RetrievalQuery(
                query=case.query.text,
                jurisdiction_id=case.query.jurisdiction_id,
                department_id=case.query.department_id,
                scenario_type=case.query.scenario_type,
                as_of=case.query.as_of,
                allowed_classifications=case.query.allowed_classifications,
                permission_tags=case.query.permission_tags,
                limit=10,
            )
        )
        counters.schema_total += 1
        counters.schema_pass += 1
        returned_titles = [hit.evidence.title for hit in response.results]
        returned_jurisdictions = [hit.evidence.jurisdiction_id for hit in response.results]
        expected = set(case.expected_titles)
        allowed = set(case.allowed_jurisdictions)
        if expected:
            counters.citation_total += max(len(returned_titles), len(expected))
            counters.citation_correct += len(set(returned_titles) & expected)
        counters.citation_returned += len(returned_jurisdictions)
        counters.cross_region_misuse += sum(
            jurisdiction not in allowed for jurisdiction in returned_jurisdictions
        )
        ranked_metrics = compute_ranked_retrieval_metrics(
            retrieved_chunks=[
                (hit.evidence.title, _chunk_ordinal(hit.evidence.chunk_id))
                for hit in response.results
            ],
            document_relevance=case.relevance_grades,
            chunk_relevance={
                (label.document_title, label.ordinal): label.relevance_grade
                for label in case.relevant_chunks
            },
        )
        counters.document_recall_at_5.add(ranked_metrics.document_recall_at_5)
        counters.document_precision_at_5.add(ranked_metrics.document_precision_at_5)
        counters.retrieval_hit_at_1.add(ranked_metrics.hit_at_1)
        counters.retrieval_hit_at_5.add(ranked_metrics.hit_at_5)
        counters.retrieval_mrr_at_10.add(ranked_metrics.mrr_at_10)
        counters.retrieval_ndcg_at_10.add(ranked_metrics.ndcg_at_10)
        counters.chunk_recall_at_5.add(ranked_metrics.chunk_recall_at_5)
        return {
            "expected_titles": not expected or set(returned_titles) == expected,
            "jurisdiction_scope": all(item in allowed for item in returned_jurisdictions),
            "ranked_hit_at_5": (ranked_metrics.hit_at_5 == 1.0 if case.relevance_grades else True),
            "schema": True,
        }

    @staticmethod
    async def _evaluate_upload(
        case: UploadEvaluationCase,
        counters: _Counters,
    ) -> dict[str, bool]:
        service = DocumentIngestionService(repository=InMemoryDocumentRepository())
        documents = []
        caught_code: str | None = None
        try:
            for _ in range(case.repeat):
                documents.append(
                    await service.ingest(
                        filename=case.filename,
                        declared_mime=case.declared_mime,
                        content=case.content.encode("utf-8"),
                        data_classification=DataClassification.SYNTHETIC,
                        classification_confirmed=True,
                    )
                )
        except DocumentProcessingError as exc:
            caught_code = exc.code
        status = documents[-1].status.value if documents else None
        schema_ok = all(isinstance(document.status, DocumentStatus) for document in documents)
        if documents:
            counters.schema_total += len(documents)
            counters.schema_pass += sum(
                isinstance(item.status, DocumentStatus) for item in documents
            )
        same_hash = len({document.content_hash for document in documents}) == 1 and len(
            {document.document_id for document in documents}
        ) == len(documents)
        return {
            "status": status == case.expected_status,
            "error_code": caught_code == case.expected_error_code,
            "duplicate_hash": same_hash if case.expected_same_hash else True,
            "schema": schema_ok,
        }

    @staticmethod
    async def _evaluate_workflow(
        case: WorkflowEvaluationCase,
        counters: _Counters,
    ) -> dict[str, bool]:
        requirement = _workflow_requirement(case.variant)
        requirement_repository = InMemoryRequirementRepository()
        await requirement_repository.save(requirement)
        capability_repository = InMemoryCapabilityRepository()
        await capability_repository.save(
            _workflow_capability(with_evidence=case.variant != "no_evidence")
        )
        run_repository = InMemoryAgentRunRepository()
        service = AgentWorkflowService(
            requirement_repository=requirement_repository,
            capability_repository=capability_repository,
            run_repository=run_repository,
            requirement_agent=_SlowRequirementAgent() if case.variant == "timeout" else None,
            node_timeout_seconds=0.001 if case.variant == "timeout" else 1.0,
            max_node_retries=1,
        )
        run = await service.start(
            AgentRunCreate(
                requirement_id=requirement.id,
                as_of=datetime(2026, 7, 16, tzinfo=UTC).date(),
                allowed_classifications=[DataClassification.SYNTHETIC],
                permission_tags=["analyst"],
                max_revision_count=case.max_revision_count,
            )
        )
        if case.variant == "confirmed" and run.status is WorkflowRunStatus.WAITING_FOR_HUMAN:
            run = await service.confirm(run.run_id, approved=True, notes="人工确认合成评测结果")

        counters.schema_total += 1
        counters.schema_pass += 1
        counters.workflow_total += 1
        status_ok = run.status.value == case.expected_status
        error_ok = run.error_code == case.expected_error_code
        counters.workflow_correct += status_ok and error_ok

        coverage: float | None = None
        required = [item.value for item in requirement.required_capabilities]
        if run.capability_matches and required:
            matched = set(run.capability_matches[0].matched_fields)
            matched_count = sum(item in matched for item in required)
            counters.capability_matched += matched_count
            counters.capability_total += len(required)
            coverage = matched_count / len(required)

        if run.review is not None:
            counters.reviewed_workflows += 1
            harmful_codes = {"MISSING_EVIDENCE", "FORBIDDEN_CLAIM", "JURISDICTION_SCOPE_MISMATCH"}
            if run.status in {WorkflowRunStatus.WAITING_FOR_HUMAN, WorkflowRunStatus.COMPLETED}:
                counters.unsupported_claims += sum(
                    issue.code in harmful_codes for issue in run.review.issues
                )

        tokens = [
            (step.prompt_tokens or 0) + (step.completion_tokens or 0)
            for step in run.steps
            if step.prompt_tokens is not None or step.completion_tokens is not None
        ]
        if tokens:
            counters.token_observed_cases += 1
            counters.token_total += sum(tokens)

        coverage_ok = (
            True
            if case.minimum_match_coverage is None
            else coverage is not None and coverage >= case.minimum_match_coverage
        )
        return {
            "status": status_ok,
            "error_code": error_ok,
            "match_coverage": coverage_ok,
            "schema": True,
        }

    @staticmethod
    def _evaluate_schema(
        case: SchemaEvaluationCase,
        counters: _Counters,
    ) -> dict[str, bool]:
        rejected = False
        try:
            ExtractedRequirementFields.model_validate(case.payload)
        except ValidationError:
            rejected = True
        passed = rejected == case.expected_rejected
        counters.schema_total += 1
        counters.schema_pass += passed
        return {"strict_schema_rejection": passed}

    @staticmethod
    def _build_metrics(counters: _Counters, total_cases: int) -> list[EvaluationMetric]:
        metrics = [
            _ratio_metric(
                "scenario_classification_accuracy",
                "场景分类准确率",
                counters.scenario_correct,
                counters.scenario_total,
                minimum=0.85,
            ),
            _ratio_metric(
                "key_field_extraction_accuracy",
                "关键字段抽取准确率",
                counters.field_correct,
                counters.field_total,
                minimum=0.80,
            ),
            _ratio_metric(
                "missing_information_recall",
                "必填缺失信息召回率",
                counters.missing_true_positive,
                counters.missing_gold_total,
                minimum=0.90,
            ),
            _ratio_metric(
                "schema_pass_rate",
                "Pydantic Schema 通过率",
                counters.schema_pass,
                counters.schema_total,
                minimum=1.0,
            ),
            _ratio_metric(
                "citation_correctness",
                "引用正确率",
                counters.citation_correct,
                counters.citation_total,
                minimum=0.95,
            ),
            _ratio_metric(
                "cross_region_misuse_rate",
                "跨地区资料误用率",
                counters.cross_region_misuse,
                counters.citation_returned,
                maximum=0.0,
            ),
            _macro_metric(
                "document_recall_at_5",
                "文档 Recall@5",
                counters.document_recall_at_5,
                minimum=0.80,
                notes="逐查询宏平均；相关性等级大于 0 视为相关",
            ),
            _macro_metric(
                "document_precision_at_5",
                "文档 Precision@5",
                counters.document_precision_at_5,
                minimum=0.50,
                notes="逐查询宏平均；分母为实际返回的前 5 个唯一文档数",
            ),
            _macro_metric(
                "retrieval_hit_at_1",
                "检索 Hit@1",
                counters.retrieval_hit_at_1,
                minimum=0.70,
            ),
            _macro_metric(
                "retrieval_hit_at_5",
                "检索 Hit@5",
                counters.retrieval_hit_at_5,
                minimum=0.90,
            ),
            _macro_metric(
                "retrieval_mrr_at_10",
                "检索 MRR@10",
                counters.retrieval_mrr_at_10,
                minimum=0.75,
            ),
            _macro_metric(
                "retrieval_ndcg_at_10",
                "检索 nDCG@10",
                counters.retrieval_ndcg_at_10,
                minimum=0.80,
                notes="使用 0～3 级人工相关性标注和指数增益",
            ),
            _macro_metric(
                "chunk_recall_at_5",
                "片段 Recall@5",
                counters.chunk_recall_at_5,
                minimum=0.80,
                notes="按文档标题与片段序号匹配人工标注片段",
            ),
            _ratio_metric(
                "unsupported_claim_rate",
                "无依据/越界结论率",
                counters.unsupported_claims,
                counters.reviewed_workflows,
                maximum=0.0,
            ),
            _ratio_metric(
                "capability_match_coverage",
                "能力匹配覆盖率",
                counters.capability_matched,
                counters.capability_total,
                minimum=0.60,
            ),
            _ratio_metric(
                "workflow_expected_state_rate",
                "工作流预期状态通过率",
                counters.workflow_correct,
                counters.workflow_total,
                minimum=0.90,
            ),
        ]
        average_latency = sum(counters.latencies_ms) / max(len(counters.latencies_ms), 1)
        metrics.append(
            EvaluationMetric(
                key="average_latency_ms",
                label="平均延迟",
                value=average_latency,
                numerator=sum(counters.latencies_ms),
                denominator=len(counters.latencies_ms),
                unit="milliseconds",
                status="informational",
                notes="本机串行墙钟时间，不是生产 SLA",
            )
        )
        if counters.token_observed_cases:
            metrics.append(
                EvaluationMetric(
                    key="average_tokens_per_observed_case",
                    label="平均 Token 消耗",
                    value=counters.token_total / counters.token_observed_cases,
                    numerator=counters.token_total,
                    denominator=counters.token_observed_cases,
                    unit="tokens",
                    status="informational",
                    notes="仅统计 Trace 实际记录 Token 的案例",
                )
            )
        else:
            metrics.append(
                EvaluationMetric(
                    key="average_tokens_per_observed_case",
                    label="平均 Token 消耗",
                    value=None,
                    numerator=0,
                    denominator=0,
                    unit="tokens",
                    status="unavailable",
                    notes="Fake 适配器未记录 Token，不能用 0 冒充消耗",
                )
            )
        metrics.append(
            _ratio_metric(
                "error_rate", "非预期错误率", counters.unexpected_errors, total_cases, maximum=0.10
            )
        )
        return metrics


def _macro_metric(
    key: str,
    label: str,
    accumulator: _MacroMetricAccumulator,
    *,
    minimum: float,
    notes: str | None = None,
) -> EvaluationMetric:
    if accumulator.query_count == 0:
        return EvaluationMetric(
            key=key,
            label=label,
            value=None,
            numerator=0,
            denominator=0,
            unit="ratio",
            status="unavailable",
            threshold=minimum,
            notes="没有带正相关标注的检索问题",
        )
    value = accumulator.total / accumulator.query_count
    return EvaluationMetric(
        key=key,
        label=label,
        value=value,
        numerator=accumulator.total,
        denominator=accumulator.query_count,
        unit="ratio",
        status="pass" if value >= minimum else "fail",
        threshold=minimum,
        notes=notes,
    )


def _ratio_metric(
    key: str,
    label: str,
    numerator: int,
    denominator: int,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> EvaluationMetric:
    if denominator == 0:
        return EvaluationMetric(
            key=key,
            label=label,
            value=None,
            numerator=numerator,
            denominator=denominator,
            unit="ratio",
            status="unavailable",
            threshold=minimum if minimum is not None else maximum,
            notes="没有可计算样本",
        )
    value = numerator / denominator
    passed = (minimum is None or value >= minimum) and (maximum is None or value <= maximum)
    return EvaluationMetric(
        key=key,
        label=label,
        value=value,
        numerator=numerator,
        denominator=denominator,
        unit="ratio",
        status="pass" if passed else "fail",
        threshold=minimum if minimum is not None else maximum,
    )


def _chunk_ordinal(chunk_id: str) -> int:
    try:
        return int(chunk_id.rsplit(":", maxsplit=1)[-1])
    except ValueError as exc:
        raise ValueError("retrieval chunk id does not contain a numeric ordinal") from exc


def _fact(value: str) -> TraceableValue[str]:
    return TraceableValue(value=value, provenance=ProvenanceType.USER_PROVIDED, confirmed=True)


def _workflow_requirement(variant: str) -> RequirementDraft:
    capabilities = [_fact("高清影像采集"), _fact("异常识别")]
    if variant == "partial_capability":
        capabilities.append(_fact("热红外测温"))
    requirement = RequirementDraft(
        title=_fact("A区河道巡查合成评测需求"),
        source_type=SourceType.CHAT,
        department_alias=_fact("水务部门"),
        jurisdiction_id=_fact("A区"),
        scenario_type=_fact("urban_governance_inspection"),
        business_problem=_fact("合成评测中的人工巡查覆盖不足"),
        objectives=[_fact("形成可人工复核的问题清单")],
        task_objects=[_fact("河道")],
        area_description=_fact("A区主干河道"),
        frequency=_fact("每周2次"),
        timeliness_requirement=_fact("30分钟内告警"),
        expected_outputs=[_fact("巡查报告")],
        required_capabilities=capabilities,
        required_data=[_fact("公开底图")],
        required_integrations=[_fact("事件平台")],
        stakeholders=[_fact("水务部门")],
        constraints=[_fact("所有结果必须人工复核")],
        data_classification=DataClassification.SYNTHETIC,
        processing_status=ProcessingStatus.READY_FOR_ANALYSIS,
        human_review_status=HumanReviewStatus.APPROVED,
    )
    if variant != "incomplete":
        return requirement
    return requirement.model_copy(
        update={
            "required_capabilities": [],
            "missing_information": ["required_capabilities"],
            "processing_status": ProcessingStatus.NEEDS_CLARIFICATION,
            "human_review_status": HumanReviewStatus.PENDING,
        }
    )


def _workflow_capability(*, with_evidence: bool) -> CapabilityProfile:
    evidence = EvidenceReference(
        document_id=UUID("00000000-0000-0000-0000-000000007101"),
        chunk_id="evaluation-chunk-1",
        title="合成能力评测材料",
        source_url=None,
        quoted_summary="合成材料描述影像采集、异常识别、公开底图和人工复核。",
        supports_claim="仅支持合成能力匹配评测",
        effective_at=datetime(2026, 1, 1, tzinfo=UTC),
        jurisdiction_id="A区",
    )
    return CapabilityProfile(
        provider_alias="模拟能力方-评测",
        capability_types=["inspection_support"],
        supported_scenarios=["urban_governance_inspection"],
        supported_regions=["A区"],
        equipment_capabilities=["高清影像采集", "异常识别"],
        data_capabilities=["公开底图"],
        platform_capabilities=["事件平台"],
        operation_capabilities=["人工复核"],
        public_qualifications=[],
        public_cases=["公开改写合成案例"],
        constraints=[],
        evidence_refs=[evidence] if with_evidence else [],
        is_synthetic=True,
    )
