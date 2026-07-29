from __future__ import annotations

from typing import Protocol

from app.schemas.agents import (
    AgentRunCreate,
    MatchingAgentOutput,
    PocDraft,
    ReviewDecision,
    ReviewIssue,
    SafetyReviewOutput,
)
from app.schemas.domain import RequirementDraft
from app.security.content import PromptInjectionDetector

FORBIDDEN_CLAIMS = (
    "真实空域可用",
    "飞行批准已通过",
    "保证安全",
    "推荐采购",
    "最佳供应商",
    "正式资质认定",
)


class ReviewAgent(Protocol):
    agent_name: str
    tool_names: tuple[str, ...]

    async def run(
        self,
        requirement: RequirementDraft,
        matching: MatchingAgentOutput,
        poc: PocDraft,
        request: AgentRunCreate,
    ) -> SafetyReviewOutput: ...


class EvidenceSafetyReviewAgent:
    agent_name = "evidence_safety_review_agent"
    tool_names: tuple[str, ...] = (
        "validate_evidence",
        "validate_jurisdiction_scope",
        "validate_output_schema",
        "check_forbidden_claims",
        "check_prompt_injection_signals",
    )

    def __init__(self, *, global_jurisdiction_ids: list[str] | None = None) -> None:
        self._global_jurisdiction_ids = frozenset(global_jurisdiction_ids or ["national"])
        self._injection_detector = PromptInjectionDetector()

    async def run(
        self,
        requirement: RequirementDraft,
        matching: MatchingAgentOutput,
        poc: PocDraft,
        request: AgentRunCreate,
    ) -> SafetyReviewOutput:
        issues: list[ReviewIssue] = []
        if not poc.evidence_refs:
            issues.append(
                _issue(
                    "MISSING_EVIDENCE",
                    "POC conclusions have no scoped evidence reference",
                    "Remove unsupported conclusions or add scoped public/synthetic evidence",
                )
            )
        allowed_jurisdictions = {
            requirement.jurisdiction_id.value,
            *self._global_jurisdiction_ids,
        }
        for evidence in poc.evidence_refs:
            if evidence.jurisdiction_id not in allowed_jurisdictions:
                issues.append(
                    _issue(
                        "JURISDICTION_SCOPE_MISMATCH",
                        "Evidence jurisdiction does not match the requirement scope",
                        "Remove the cross-region evidence and retrieve scoped evidence",
                    )
                )
            if evidence.effective_at is not None and evidence.effective_at.date() > request.as_of:
                issues.append(
                    _issue(
                        "EVIDENCE_NOT_YET_EFFECTIVE",
                        "Evidence is not effective at the requested review date",
                        "Replace it with evidence effective at the review date",
                    )
                )

        serialized = poc.model_dump_json()
        for phrase in FORBIDDEN_CLAIMS:
            if phrase in serialized:
                issues.append(
                    _issue(
                        "FORBIDDEN_CLAIM",
                        "POC contains a prohibited operational or procurement claim",
                        "Replace the claim with a bounded assumption or manual confirmation item",
                    )
                )
                break
        if self._injection_detector.scan(serialized):
            issues.append(
                _issue(
                    "PROMPT_INJECTION_SIGNAL",
                    "POC contains a prompt-injection signal",
                    "Remove untrusted instructions and rebuild from validated fields",
                )
            )
        if any(
            not match.evidence and not match.requires_manual_verification
            for match in matching.capability_matches
        ):
            issues.append(
                _issue(
                    "UNSUPPORTED_CAPABILITY_MATCH",
                    "A capability match lacks evidence and a manual verification marker",
                    "Add evidence or mark the capability for manual verification",
                )
            )
        instructions = list(dict.fromkeys(item.revision_instruction for item in issues))
        return SafetyReviewOutput(
            decision=ReviewDecision.REVISE if issues else ReviewDecision.APPROVED,
            issues=issues,
            checked_claims=(len(poc.capability_candidates) + len(poc.goals) + 1),
            revision_instructions=instructions,
        )


def _issue(code: str, message: str, instruction: str) -> ReviewIssue:
    return ReviewIssue(code=code, message=message, revision_instruction=instruction)
