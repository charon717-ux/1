"""Delivery export viewmodel — unified structured data for Word/Excel rendering.

Design rules:
* Pure data transfer object — no model calls, no fabrication.
* Built exclusively from persisted ``ConversationState`` (snapshot + facts).
* Every field maps to a known source; ``None`` means genuinely unavailable.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.domain import StrictModel


class ExportRequirement(StrictModel):
    """A single requirement for export display."""

    index: int = Field(ge=0)
    requirement_id: str = Field(default="", max_length=128)
    display_name: str = Field(default="", max_length=512)
    department: str = Field(default="", max_length=200)
    task_type: str = Field(default="", max_length=128)
    area: str = Field(default="", max_length=500)
    date_text: str = Field(default="", max_length=128)
    start_time: str = Field(default="", max_length=64)
    end_time: str = Field(default="", max_length=64)
    min_altitude_m: float | None = None
    max_altitude_m: float | None = None
    altitude_description: str = Field(default="", max_length=256)
    original_text: str = Field(default="", max_length=4000)
    status: str = Field(default="active", max_length=32)
    is_final: bool = False


class ExportConflict(StrictModel):
    """A single conflict relation for export display."""

    conflict_id: str = Field(default="", max_length=128)
    relation_type: str = Field(default="", max_length=64)
    relation_type_label: str = Field(default="", max_length=64)
    requirement_ids: list[str] = Field(default_factory=list, max_length=2)
    requirement_display_names: list[str] = Field(default_factory=list, max_length=2)
    explanation: str = Field(default="", max_length=2000)
    severity: str = Field(default="", max_length=32)
    severity_label: str = Field(default="", max_length=32)
    judgment_source: str = Field(default="", max_length=32)
    judgment_source_label: str = Field(default="", max_length=64)
    overlapping_range: str = Field(default="", max_length=256)
    status: str = Field(default="active", max_length=32)
    status_label: str = Field(default="存在", max_length=32)
    requires_human_review: bool = False


class ExportCoordinationAction(StrictModel):
    """A single coordination / modification action for export display."""

    turn_index: int = Field(ge=0)
    action_description: str = Field(default="", max_length=1000)
    field_changed: str = Field(default="", max_length=128)
    before_value: str = Field(default="", max_length=500)
    after_value: str = Field(default="", max_length=500)
    result_summary: str = Field(default="", max_length=1000)


class ExportHistoryStage(StrictModel):
    """One immutable structured state in the coordination timeline."""

    label: str = Field(max_length=32)
    requirements: list[ExportRequirement] = Field(default_factory=list)
    time_comparison: str = Field(default="", max_length=256)
    altitude_comparison: str = Field(default="", max_length=256)
    spatial_comparison: str = Field(default="", max_length=512)
    conflict_count: int = Field(default=0, ge=0)
    conflict_status: str = Field(default="", max_length=128)


class ExportEvidence(StrictModel):
    """A single policy evidence reference for export display."""

    evidence_id: str = Field(default="", max_length=128)
    document_id: str = Field(default="", max_length=128)
    level: str = Field(default="", max_length=64)
    jurisdiction: str = Field(default="", max_length=128)
    title: str = Field(default="", max_length=512)
    issuing_authorities: list[str] = Field(default_factory=list)
    document_number: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    locator_type: str = Field(default="unavailable", max_length=32)
    excerpt: str = Field(default="", max_length=2000)
    support_status: str = Field(default="unverifiable", max_length=32)
    support_status_label: str = Field(default="未直接验证支持关系", max_length=64)
    source_url: str | None = None


class DeliveryExportData(StrictModel):
    """Unified export viewmodel built from persisted analysis state.

    This is the single source of truth for both Word and Excel renderers.
    Built by :class:`DeliveryExportBuilder` from ``ConversationState``
    without re-running any model provider.
    """

    project_title: str = Field(default="", max_length=256)
    conversation_id: str = Field(default="", max_length=128)
    generated_at: datetime = Field(default_factory=datetime.now)
    jurisdiction: str | None = None

    # Requirements (original and final)
    # ``requirements`` carries the FINAL state; ``original_requirements``
    # reconstructs the INITIAL state (restored from the first pipeline
    # snapshot) so the report can express the full coordination arc.
    requirements: list[ExportRequirement] = Field(default_factory=list)
    original_requirements: list[ExportRequirement] = Field(default_factory=list)

    # Conflicts
    original_conflicts: list[ExportConflict] = Field(default_factory=list)
    final_conflicts: list[ExportConflict] = Field(default_factory=list)

    # Coordination / modification history
    coordination_actions: list[ExportCoordinationAction] = Field(default_factory=list)
    history_stages: list[ExportHistoryStage] = Field(default_factory=list)

    # Policy evidence
    policy_evidence: list[ExportEvidence] = Field(default_factory=list)

    # Pending / uncertain items
    pending_items: list[str] = Field(default_factory=list)

    # Analysis status
    analysis_status: str = Field(default="unknown", max_length=64)
    analysis_status_label: str = Field(default="", max_length=64)
    requirement_count: int = Field(default=0, ge=0)
    original_conflict_count: int = Field(default=0, ge=0)
    coordination_count: int = Field(default=0, ge=0)
    final_conflict_count: int = Field(default=0, ge=0)
    evidence_count: int = Field(default=0, ge=0)
    departments: list[str] = Field(default_factory=list)
