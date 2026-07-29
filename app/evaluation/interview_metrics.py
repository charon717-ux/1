from __future__ import annotations

from app.interview.templates import get_template_map
from app.schemas.interviews import ExtractedRequirementFields


def predicted_missing(output: ExtractedRequirementFields) -> set[str]:
    required = (
        get_template_map()[output.scenario_type].required_fields
        if output.scenario_type in get_template_map()
        else ["scenario_type", "jurisdiction_id", "business_problem", "task_objects"]
    )
    return {field_name for field_name in required if not getattr(output, field_name)}
