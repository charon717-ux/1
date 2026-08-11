from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from app.interview.dialogue import (
    DeterministicInterviewDialogueModel,
    InterviewDialogueModel,
)
from app.interview.fake_model import InterviewExtractionModel
from app.interview.templates import QUESTION_BY_FIELD, get_default_scenario_templates
from app.repositories.documents import DocumentRepository
from app.repositories.interviews import InterviewRepository
from app.schemas.documents import DocumentStatus
from app.schemas.domain import (
    DataClassification,
    HumanReviewStatus,
    ProcessingStatus,
    ProvenanceType,
    RequirementDraft,
    ScenarioTemplate,
    SourceType,
    TraceableValue,
    utc_now,
)
from app.schemas.interviews import (
    EditableValue,
    ExtractedRequirementFields,
    InterviewMessage,
    InterviewRole,
    InterviewSession,
    InterviewStatus,
)
from app.security.content import ContentSecurityGateway


class InterviewError(ValueError):
    def __init__(self, *, code: str, message: str, status_code: int) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class InterviewService:
    _deferral_markers = (
        "暂时无法确认",
        "暂时不能确认",
        "暂时不确定",
        "暂时不清楚",
        "目前无法确认",
        "目前不能确认",
        "目前不确定",
        "目前不清楚",
        "还无法确认",
        "没法确认",
        "没有办法确认",
        "无法提供",
        "暂时不知道",
        "待确认",
        "暂无信息",
    )
    _deferral_field_terms = {
        "scenario_type": ("场景类型", "应用场景", "具体场景"),
        "jurisdiction_id": ("地区", "区域", "地点"),
        "department_alias": ("牵头部门", "使用部门", "发起部门", "部门"),
        "business_problem": ("业务问题", "具体问题", "痛点"),
        "task_objects": ("作业对象", "巡查对象", "巡检对象"),
        "area_description": ("作业范围", "任务范围", "具体范围", "范围"),
        "frequency": ("执行频率", "任务频率", "巡查频率", "频率"),
        "timeliness_requirement": ("响应时效", "响应时间", "时效"),
        "expected_outputs": ("交付成果", "交付物", "输出成果", "报告"),
        "stakeholders": ("协同部门", "处置部门", "相关方"),
    }
    _scalar_fields = frozenset(
        {
            "title",
            "department_alias",
            "jurisdiction_id",
            "scenario_type",
            "business_problem",
            "area_description",
            "frequency",
            "timeliness_requirement",
        }
    )
    _list_fields = frozenset(
        {
            "objectives",
            "task_objects",
            "expected_outputs",
            "existing_resources",
            "required_capabilities",
            "required_data",
            "required_integrations",
            "stakeholders",
            "constraints",
            "expected_benefits",
        }
    )

    def __init__(
        self,
        *,
        repository: InterviewRepository,
        document_repository: DocumentRepository,
        extraction_model: InterviewExtractionModel,
        dialogue_model: InterviewDialogueModel | None = None,
        templates: list[ScenarioTemplate] | None = None,
        security_gateway: ContentSecurityGateway | None = None,
        max_questions_per_round: int = 3,
    ) -> None:
        self._repository = repository
        self._document_repository = document_repository
        self._extraction_model = extraction_model
        self._dialogue_model = dialogue_model or DeterministicInterviewDialogueModel()
        self._templates = {
            template.scenario_type: template
            for template in (templates or get_default_scenario_templates())
        }
        self._security_gateway = security_gateway or ContentSecurityGateway()
        self._max_questions_per_round = max_questions_per_round

    def list_templates(self) -> list[ScenarioTemplate]:
        return list(self._templates.values())

    async def start(
        self,
        *,
        initial_message: str | None,
        document_id: UUID | None,
        data_classification: DataClassification | None,
        max_question_rounds: int,
        single_shot: bool = False,
    ) -> InterviewSession:
        if (initial_message is None) == (document_id is None):
            raise InterviewError(
                code="INTERVIEW_SOURCE_REQUIRED",
                message="Provide exactly one initial message or accepted document",
                status_code=422,
            )

        if document_id is not None:
            document = await self._document_repository.get(document_id)
            if document is None:
                raise InterviewError(
                    code="DOCUMENT_NOT_FOUND",
                    message="Document not found",
                    status_code=404,
                )
            if document.status is not DocumentStatus.PARSED or not document.extracted_text:
                raise InterviewError(
                    code="DOCUMENT_NOT_AVAILABLE_FOR_INTERVIEW",
                    message="Document is not available for requirement extraction",
                    status_code=422,
                )
            source_text = document.extracted_text
            source_ref = f"document:{document.document_id}"
            source_type = SourceType(document.extension.removeprefix("."))
            classification = document.data_classification
            provenance = ProvenanceType.DOCUMENT_EXTRACTED
            confirmed = False
        else:
            if data_classification is None:
                raise InterviewError(
                    code="DATA_CLASSIFICATION_REQUIRED",
                    message="Chat interviews require a data classification",
                    status_code=422,
                )
            source_text = cast(str, initial_message)
            source_ref = None
            source_type = SourceType.CHAT
            classification = data_classification
            provenance = ProvenanceType.USER_PROVIDED
            confirmed = True

        self._validate_content(source_text, classification)
        extracted = await self._extraction_model.extract(source_text)
        now = utc_now()
        draft = self._create_draft(
            source_text=source_text,
            source_type=source_type,
            source_ref=source_ref,
            data_classification=classification,
            provenance=provenance,
            confirmed=confirmed,
            extracted=extracted,
            now=now,
        )
        session = InterviewSession(
            draft=draft,
            status=InterviewStatus.WAITING_FOR_USER,
            source_ref=source_ref,
            question_round=0,
            max_question_rounds=max_question_rounds,
            prompt_version=self._extraction_model.prompt_version,
            messages=[self._message(InterviewRole.USER, source_text, now)],
            created_at=now,
            updated_at=now,
        )
        self._refresh_state(session)
        if single_shot:
            # One-shot pipeline mode (``POST /api/pipeline/run``): proceed with
            # what was extracted, never interrogate the user. The draft is
            # persisted first, then finalized via ``auto_complete`` — missing
            # fields stay flagged and are deferred for honest human follow-up,
            # and no clarifying question is ever asked that would then be
            # ignored.
            await self._repository.save(session)
            return await self.auto_complete(session.session_id)
        await self._append_questions(session)
        await self._repository.save(session)
        return session

    async def get(self, session_id: UUID) -> InterviewSession:
        session = await self._repository.get(session_id)
        if session is None:
            raise InterviewError(
                code="INTERVIEW_NOT_FOUND",
                message="Interview session not found",
                status_code=404,
            )
        return session

    async def answer(self, session_id: UUID, message: str) -> InterviewSession:
        session = await self.get(session_id)
        if session.status is InterviewStatus.COMPLETED:
            raise InterviewError(
                code="INTERVIEW_ALREADY_COMPLETED",
                message="Interview session is already completed",
                status_code=409,
            )
        self._validate_content(message, session.draft.data_classification)
        now = utc_now()
        session.messages.append(self._message(InterviewRole.USER, message, now))
        deferred_fields = self._detect_deferred_fields(
            message,
            session.draft.missing_information,
        )
        extracted = await self._extraction_model.extract(message)
        self._merge_extracted(
            session.draft,
            extracted,
            provenance=ProvenanceType.USER_PROVIDED,
            source_ref=None,
            confirmed=True,
        )
        session.draft.deferred_information = list(
            dict.fromkeys([*session.draft.deferred_information, *deferred_fields])
        )
        session.question_round += 1
        session.updated_at = now
        session.draft.updated_at = now
        self._refresh_state(session)
        if (
            session.status is InterviewStatus.READY_FOR_REVIEW
            and session.draft.deferred_information
        ):
            session.messages.append(
                self._message(
                    InterviewRole.ASSISTANT,
                    "好的，暂时无法确认的信息已标记为待人工确认，我不会继续重复追问。"
                    "请核对右侧需求档案。",
                    utc_now(),
                )
            )
        else:
            await self._append_questions(session)
        await self._repository.save(session)
        return session

    async def edit_draft(
        self,
        session_id: UUID,
        changes: dict[str, EditableValue],
    ) -> InterviewSession:
        session = await self.get(session_id)
        if session.status is InterviewStatus.COMPLETED:
            raise InterviewError(
                code="INTERVIEW_ALREADY_COMPLETED",
                message="Completed requirements cannot be edited in this workflow",
                status_code=409,
            )
        for field_name, value in changes.items():
            if field_name in self._scalar_fields:
                if value is not None and not isinstance(value, str):
                    self._invalid_edit(field_name)
                setattr(
                    session.draft,
                    field_name,
                    self._human_scalar(field_name, cast(str | None, value)),
                )
            elif field_name in self._list_fields:
                if value is not None and not isinstance(value, list):
                    self._invalid_edit(field_name)
                values = cast(list[str] | None, value) or []
                if any(not isinstance(item, str) or not item.strip() for item in values):
                    self._invalid_edit(field_name)
                setattr(
                    session.draft,
                    field_name,
                    [
                        self._source_value(item.strip(), ProvenanceType.USER_PROVIDED, None, True)
                        for item in values
                    ],
                )
            else:
                raise InterviewError(
                    code="FIELD_NOT_EDITABLE",
                    message="Field is not editable through the interview API",
                    status_code=422,
                )
        now = utc_now()
        session.updated_at = now
        session.draft.updated_at = now
        self._refresh_state(session)
        await self._repository.save(session)
        return session

    async def confirm(self, session_id: UUID) -> InterviewSession:
        session = await self.get(session_id)
        self._refresh_state(session)
        unresolved = [
            field
            for field in session.draft.missing_information
            if field not in session.draft.deferred_information
        ]
        if unresolved:
            raise InterviewError(
                code="REQUIREMENT_INCOMPLETE",
                message="Requirement still has required missing information",
                status_code=409,
            )
        now = utc_now()
        session.status = InterviewStatus.COMPLETED
        session.draft.processing_status = ProcessingStatus.READY_FOR_ANALYSIS
        session.draft.human_review_status = HumanReviewStatus.APPROVED
        session.updated_at = now
        session.draft.updated_at = now
        await self._repository.save(session)
        return session

    async def auto_complete(self, session_id: UUID) -> InterviewSession:
        """One-shot pipeline finalization (``POST /api/pipeline/run``).

        The single-shot pipeline extracts what it can and then proceeds instead
        of interrogating the user: any still-missing required fields are marked
        deferred — they stay flagged in ``missing_information`` for honest
        display and human follow-up — and the draft is finalized to
        ``completed`` / ``ready_for_analysis`` so the conflict analysis can
        consume it.
        """
        session = await self.get(session_id)
        if session.status is InterviewStatus.COMPLETED:
            return session
        missing = list(session.draft.missing_information)
        if missing:
            session.draft.deferred_information = list(
                dict.fromkeys([*session.draft.deferred_information, *missing])
            )
            await self._repository.save(session)
        return await self.confirm(session_id)

    def _create_draft(
        self,
        *,
        source_text: str,
        source_type: SourceType,
        source_ref: str | None,
        data_classification: DataClassification,
        provenance: ProvenanceType,
        confirmed: bool,
        extracted: ExtractedRequirementFields,
        now: datetime,
    ) -> RequirementDraft:
        def source_value(value: str) -> TraceableValue[str]:
            return self._source_value(value, provenance, source_ref, confirmed)

        scenario = (
            TraceableValue[str](
                value=extracted.scenario_type,
                provenance=ProvenanceType.AGENT_INFERRED,
                confidence=extracted.scenario_confidence,
                confirmed=False,
            )
            if extracted.scenario_type
            else self._pending_scalar()
        )
        title = (
            TraceableValue[str](
                value=extracted.title,
                provenance=ProvenanceType.AGENT_INFERRED,
                confidence=(
                    extracted.scenario_confidence
                    if extracted.scenario_confidence is not None
                    else 0.5
                ),
                confirmed=False,
            )
            if extracted.title
            else source_value(source_text.strip()[:200])
        )
        draft = RequirementDraft(
            title=title,
            source_type=source_type,
            department_alias=(
                source_value(extracted.department_alias)
                if extracted.department_alias
                else self._pending_scalar()
            ),
            jurisdiction_id=(
                source_value(extracted.jurisdiction_id)
                if extracted.jurisdiction_id
                else self._pending_scalar()
            ),
            scenario_type=scenario,
            business_problem=(
                source_value(extracted.business_problem)
                if extracted.business_problem
                else self._pending_scalar()
            ),
            task_objects=[source_value(value) for value in extracted.task_objects],
            area_description=(
                source_value(extracted.area_description) if extracted.area_description else None
            ),
            frequency=source_value(extracted.frequency) if extracted.frequency else None,
            timeliness_requirement=(
                source_value(extracted.timeliness_requirement)
                if extracted.timeliness_requirement
                else None
            ),
            expected_outputs=[source_value(value) for value in extracted.expected_outputs],
            stakeholders=[source_value(value) for value in extracted.stakeholders],
            constraints=[source_value(value) for value in extracted.constraints],
            data_classification=data_classification,
            processing_status=ProcessingStatus.NEEDS_CLARIFICATION,
            human_review_status=HumanReviewStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        return draft

    def _merge_extracted(
        self,
        draft: RequirementDraft,
        extracted: ExtractedRequirementFields,
        *,
        provenance: ProvenanceType,
        source_ref: str | None,
        confirmed: bool,
    ) -> None:
        if extracted.scenario_type:
            draft.scenario_type = TraceableValue[str](
                value=extracted.scenario_type,
                provenance=ProvenanceType.AGENT_INFERRED,
                confidence=extracted.scenario_confidence,
                confirmed=False,
            )
        for field_name in (
            "department_alias",
            "jurisdiction_id",
            "area_description",
            "frequency",
            "timeliness_requirement",
        ):
            value = getattr(extracted, field_name)
            if value:
                setattr(
                    draft,
                    field_name,
                    self._source_value(value, provenance, source_ref, confirmed),
                )
        if extracted.business_problem and draft.business_problem.value == "unknown":
            draft.business_problem = self._source_value(
                extracted.business_problem, provenance, source_ref, confirmed
            )
        for field_name in ("task_objects", "expected_outputs", "stakeholders", "constraints"):
            values = getattr(extracted, field_name)
            if values:
                setattr(
                    draft,
                    field_name,
                    self._merge_values(
                        getattr(draft, field_name),
                        values,
                        provenance,
                        source_ref,
                        confirmed,
                    ),
                )

    def _refresh_state(self, session: InterviewSession) -> None:
        required_fields = self._required_fields(session.draft.scenario_type.value)
        missing = [
            field for field in required_fields if not self._field_present(session.draft, field)
        ]
        session.draft.missing_information = missing
        session.draft.deferred_information = [
            field for field in session.draft.deferred_information if field in missing
        ]
        if not missing:
            session.draft.clarification_questions = []
            session.draft.processing_status = ProcessingStatus.REVIEW_PENDING
            session.status = InterviewStatus.READY_FOR_REVIEW
            return
        actionable_missing = [
            field for field in missing if field not in session.draft.deferred_information
        ]
        if not actionable_missing:
            session.draft.clarification_questions = []
            session.draft.processing_status = ProcessingStatus.REVIEW_PENDING
            session.status = InterviewStatus.READY_FOR_REVIEW
            return
        session.draft.processing_status = ProcessingStatus.NEEDS_CLARIFICATION
        if session.question_round >= session.max_question_rounds:
            session.draft.clarification_questions = []
            session.status = InterviewStatus.QUESTION_LIMIT_REACHED
            return
        session.draft.clarification_questions = [
            QUESTION_BY_FIELD[field]
            for field in actionable_missing[: self._max_questions_per_round]
            if field in QUESTION_BY_FIELD
        ]
        session.status = InterviewStatus.WAITING_FOR_USER

    @classmethod
    def _detect_deferred_fields(cls, message: str, missing: list[str]) -> list[str]:
        normalized = "".join(message.split())
        if not any(marker in normalized for marker in cls._deferral_markers):
            return []
        specific = [
            field
            for field in missing
            if any(term in normalized for term in cls._deferral_field_terms.get(field, ()))
        ]
        return specific or missing.copy()

    async def _append_questions(self, session: InterviewSession) -> None:
        if not session.draft.clarification_questions:
            return
        content = await self._dialogue_model.compose_follow_up(
            questions=session.draft.clarification_questions,
            known_facts=self._known_facts(session.draft),
        )
        if session.messages and session.messages[-1].role is InterviewRole.ASSISTANT:
            session.messages[-1].content = content
            return
        session.messages.append(self._message(InterviewRole.ASSISTANT, content, utc_now()))

    @staticmethod
    def _known_facts(draft: RequirementDraft) -> list[str]:
        facts: list[str] = []
        scalar_facts = (
            ("需求主题", draft.title),
            ("场景", draft.scenario_type),
            ("地区", draft.jurisdiction_id),
            ("牵头部门", draft.department_alias),
            ("业务问题", draft.business_problem),
            ("作业范围", draft.area_description),
            ("执行频率", draft.frequency),
            ("响应时效", draft.timeliness_requirement),
        )
        for label, value in scalar_facts:
            if value is not None and value.value != "unknown":
                facts.append(f"{label}：{value.value}")
        if draft.task_objects:
            facts.append(f"作业对象：{'、'.join(item.value for item in draft.task_objects)}")
        return facts

    def _required_fields(self, scenario_type: str) -> list[str]:
        template = self._templates.get(scenario_type)
        if template is not None:
            return template.required_fields
        return ["scenario_type", "jurisdiction_id", "business_problem", "task_objects"]

    @staticmethod
    def _field_present(draft: RequirementDraft, field_name: str) -> bool:
        value = getattr(draft, field_name)
        if isinstance(value, TraceableValue):
            return bool(value.value != "unknown")
        if isinstance(value, list):
            return bool(value)
        return value is not None

    def _validate_content(self, text: str, classification: DataClassification) -> None:
        report = self._security_gateway.evaluate(
            text=text,
            data_classification=classification,
            malware_status="clean",
        )
        if report.decision != "accept":
            code = report.reason_codes[0] if report.reason_codes else "INTERVIEW_CONTENT_REJECTED"
            raise InterviewError(
                code=code,
                message="Interview content failed the security precheck",
                status_code=422,
            )

    @staticmethod
    def _source_value(
        value: str,
        provenance: ProvenanceType,
        source_ref: str | None,
        confirmed: bool,
    ) -> TraceableValue[str]:
        return TraceableValue[str](
            value=value,
            provenance=provenance,
            source_ref=source_ref,
            confirmed=confirmed,
        )

    @staticmethod
    def _pending_scalar() -> TraceableValue[str]:
        return TraceableValue[str](
            value="unknown",
            provenance=ProvenanceType.PENDING_CONFIRMATION,
            confirmed=False,
        )

    def _human_scalar(self, field_name: str, value: str | None) -> TraceableValue[str] | None:
        if value is None:
            if field_name in {
                "title",
                "department_alias",
                "jurisdiction_id",
                "scenario_type",
                "business_problem",
            }:
                return self._pending_scalar()
            return None
        normalized = value.strip()
        if not normalized:
            return self._pending_scalar()
        return self._source_value(normalized, ProvenanceType.USER_PROVIDED, None, True)

    def _merge_values(
        self,
        existing: list[TraceableValue[str]],
        new_values: list[str],
        provenance: ProvenanceType,
        source_ref: str | None,
        confirmed: bool,
    ) -> list[TraceableValue[str]]:
        seen = {item.value for item in existing}
        return existing + [
            self._source_value(value, provenance, source_ref, confirmed)
            for value in new_values
            if value not in seen
        ]

    @staticmethod
    def _message(role: InterviewRole, content: str, created_at: datetime) -> InterviewMessage:
        return InterviewMessage(role=role, content=content, created_at=created_at)

    @staticmethod
    def _invalid_edit(field_name: str) -> None:
        raise InterviewError(
            code="FIELD_VALUE_INVALID",
            message=f"Field value has an invalid type: {field_name}",
            status_code=422,
        )
