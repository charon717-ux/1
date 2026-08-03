"""Offline OpenAPI contract-drift check for the frontend F2 integration.

The frontend DTOs in ``frontend/src/types/analysis.ts`` (and friends) are derived
from the REAL backend contract. This script reads the live ``app.openapi()`` and
asserts that the ``POST /api/requirement-relations/analyze-hybrid`` request and
response schemas still match what the frontend expects.

It fails with a non-zero exit code on ANY drift, so it can gate CI / local
quality checks. No network, no database, no paid provider — it only builds the
FastAPI app and inspects its generated OpenAPI document.

Run:
    .venv/Scripts/python.exe scripts/check_frontend_api_contract.py
"""

from __future__ import annotations

import sys
from typing import Any

ENDPOINT = "/api/requirement-relations/analyze-hybrid"

# FinalStatus values the frontend treats as valid (lowercase, backend enum).
EXPECTED_FINAL_STATUS = {
    "completed",
    "waiting_for_human",
    "needs_more_information",
    "manual_intervention_required",
    "failed",
}

# Request fields the frontend sends (all optional/budget-nullable).
EXPECTED_REQUEST_PROPS = {
    "requirement_ids",
    "enable_semantic_analysis",
    "enable_policy_evidence",
    "require_human_confirmation",
    "max_llm_calls",
    "max_tool_calls",
    "max_workflow_steps",
    "include_information_gaps",
}

# Response fields the frontend requires (core contract).
EXPECTED_RESPONSE_PROPS = {
    "analysis_id",
    "requirement_count",
    "requirement_ids",
    "final_status",
    "error_code",
    "merged_relations",
    "issues",
    "semantic_decisions",
    "coordination_suggestions",
    "node_traces",
    "usage",
    "notes",
    "agent_trace",
}

ERRORS: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        ERRORS.append(message)


def _schema_for(properties: dict[str, Any], ref_name: str) -> dict[str, Any] | None:
    ref = f"#/components/schemas/{ref_name}"
    for schema in properties.values():
        if isinstance(schema, dict) and schema.get("$ref") == ref:
            return schema
    return None


def main() -> int:
    from app.config import Settings
    from app.main import create_app

    settings = Settings(_env_file=None, environment="test")
    app = create_app(settings)
    spec = app.openapi()
    paths = spec.get("paths", {})
    schemas = spec.get("components", {}).get("schemas", {})

    # --- endpoint exists ---
    check(ENDPOINT in paths, f"endpoint {ENDPOINT} missing from OpenAPI")
    if ENDPOINT not in paths:
        return _report()

    operation = paths[ENDPOINT]["post"]
    check(
        {"400", "403", "404", "422"} <= set(operation.get("responses", {})),
        f"{ENDPOINT} must document 400/403/404/422 responses",
    )

    # --- request contract ---
    request_body = operation.get("requestBody", {})
    req_content = request_body.get("content", {}).get("application/json", {})
    req_schema = req_content.get("schema", {})
    req_ref = req_schema.get("$ref")
    check(req_ref is not None, f"{ENDPOINT} request has no schema $ref")
    req_name = req_ref.split("/")[-1] if req_ref else None
    req_def = schemas.get(req_name, {}) if req_name else {}
    req_props = set(req_def.get("properties", {}))
    check(
        EXPECTED_REQUEST_PROPS <= req_props,
        f"request missing expected props: {sorted(EXPECTED_REQUEST_PROPS - req_props)}",
    )
    check(
        req_def.get("additionalProperties") is False,
        "request schema must forbid additional properties (no api_key/provider injection)",
    )
    for forbidden in ("api_key", "provider", "apiKey"):
        check(forbidden not in req_props, f"request must never accept '{forbidden}'")

    # budget caps must match the server caps the frontend relies on
    for field, cap in (("max_llm_calls", 3), ("max_tool_calls", 6), ("max_workflow_steps", 8)):
        prop = req_def.get("properties", {}).get(field, {})
        maximum = None
        for sub in prop.get("anyOf", [prop]):
            if "maximum" in sub:
                maximum = sub["maximum"]
                break
        check(maximum == cap, f"request.{field} maximum must be {cap}, got {maximum}")

    # --- response contract ---
    resp_200 = operation.get("responses", {}).get("200", {})
    resp_content = resp_200.get("content", {}).get("application/json", {})
    resp_schema = resp_content.get("schema", {})
    resp_ref = resp_schema.get("$ref")
    check(resp_ref is not None, f"{ENDPOINT} 200 response has no schema $ref")
    resp_name = resp_ref.split("/")[-1] if resp_ref else None
    resp_def = schemas.get(resp_name, {}) if resp_name else {}
    resp_props = set(resp_def.get("properties", {}))
    check(
        EXPECTED_RESPONSE_PROPS <= resp_props,
        f"response missing expected props: {sorted(EXPECTED_RESPONSE_PROPS - resp_props)}",
    )

    # final_status enum must be the lowercase set the frontend validates
    final_status_node = schemas.get(resp_name, {}).get("properties", {}).get("final_status", {})
    fs_ref = final_status_node.get("$ref")
    fs_def = schemas.get(fs_ref.split("/")[-1], {}) if fs_ref else final_status_node
    fs_enum = set(fs_def.get("enum", []))
    check(
        fs_enum == EXPECTED_FINAL_STATUS,
        f"final_status enum drift: have {sorted(fs_enum)} expected {sorted(EXPECTED_FINAL_STATUS)}",
    )

    # usage tokens must be nullable (fake provider returns null)
    usage_def = schemas.get(resp_name, {}).get("properties", {}).get("usage", {})
    usage_props = set(usage_def.get("properties", {})) if isinstance(usage_def, dict) else set()
    for tok in ("prompt_tokens", "completion_tokens", "total_tokens"):
        if tok in usage_props:
            tok_def = usage_def["properties"][tok]
            nullable = (
                tok_def.get("nullable") is True
                or "null" in tok_def.get("type", "")
                or any("null" in str(t.get("type", "")) for t in tok_def.get("anyOf", []))
            )
            check(nullable, f"usage.{tok} must be nullable (fake provider returns null)")

    return _report()


def _report() -> int:
    if ERRORS:
        print("CONTRACT DRIFT DETECTED:", file=sys.stderr)
        for err in ERRORS:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("OK: frontend/backend hybrid API contract is aligned (no drift).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
