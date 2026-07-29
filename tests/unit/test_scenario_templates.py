from __future__ import annotations

from app.interview.templates import get_default_scenario_templates


def test_default_templates_cover_three_required_scenario_families() -> None:
    templates = get_default_scenario_templates()

    assert {template.scenario_type for template in templates} == {
        "urban_governance_inspection",
        "emergency_flood_control",
        "infrastructure_inspection",
    }
    assert all(template.version == "1.0.0" for template in templates)
    assert all(template.required_fields for template in templates)
    assert all(template.recommended_questions for template in templates)
    assert all(template.forbidden_assumptions for template in templates)


def test_templates_require_scope_and_forbid_operational_assumptions() -> None:
    templates = get_default_scenario_templates()

    for template in templates:
        assert "jurisdiction_id" in template.required_fields
        assert "area_description" in template.required_fields
        assert any("空域" in item or "审批" in item for item in template.forbidden_assumptions)
