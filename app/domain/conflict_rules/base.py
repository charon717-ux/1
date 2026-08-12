"""Rule protocol, helpers and the deterministic conflict engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.requirement_relations import (
    JudgmentSource,
    RelationSeverity,
    RelationType,
    RequirementIssue,
    RequirementRelation,
    deterministic_issue_id,
    deterministic_relation_id,
)

ENGINE_VERSION = "2.0.1"


@runtime_checkable
class ConflictRule(Protocol):
    """A pairwise deterministic rule."""

    rule_id: str
    relation_type: RelationType
    description: str

    def evaluate(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
    ) -> list[RequirementRelation]: ...


@runtime_checkable
class IssueRule(Protocol):
    """A unary deterministic rule producing findings on one requirement."""

    rule_id: str
    relation_type: RelationType
    description: str

    def evaluate_single(
        self,
        requirement: NormalizedRequirement,
    ) -> list[RequirementIssue]: ...


def ordered_pair(left: NormalizedRequirement, right: NormalizedRequirement) -> tuple[str, str]:
    """Stable requirement-id ordering so identical inputs give identical output."""

    ids = sorted((left.requirement_id, right.requirement_id))
    return (ids[0], ids[1])


def build_relation(
    *,
    rule_id: str,
    relation_type: RelationType,
    left: NormalizedRequirement,
    right: NormalizedRequirement,
    conflicting_fields: list[str],
    explanation: str,
    severity: RelationSeverity,
    confidence: float,
    evidence_values: dict[str, object],
    requires_human_review: bool = False,
) -> RequirementRelation:
    pair = ordered_pair(left, right)
    return RequirementRelation(
        relation_id=deterministic_relation_id(
            rule_id=rule_id,
            relation_type=relation_type,
            requirement_ids=pair,
            conflicting_fields=conflicting_fields,
        ),
        relation_type=relation_type,
        requirement_ids=pair,
        conflicting_fields=sorted(conflicting_fields),
        explanation=explanation,
        severity=severity,
        confidence=confidence,
        judgment_source=JudgmentSource.RULE,
        rule_id=rule_id,
        evidence_values=evidence_values,
        requires_human_review=requires_human_review,
    )


def build_issue(
    *,
    rule_id: str,
    relation_type: RelationType,
    requirement: NormalizedRequirement,
    affected_fields: list[str],
    explanation: str,
    severity: RelationSeverity,
    confidence: float,
    evidence_values: dict[str, object],
    requires_human_review: bool = True,
) -> RequirementIssue:
    return RequirementIssue(
        issue_id=deterministic_issue_id(
            rule_id=rule_id,
            requirement_id=requirement.requirement_id,
            affected_fields=affected_fields,
        ),
        relation_type=relation_type,
        requirement_id=requirement.requirement_id,
        affected_fields=sorted(affected_fields),
        explanation=explanation,
        severity=severity,
        confidence=confidence,
        judgment_source=JudgmentSource.RULE,
        rule_id=rule_id,
        evidence_values=evidence_values,
        requires_human_review=requires_human_review,
    )


class RuleEvaluationError(RuntimeError):
    """Raised when a rule fails; carries the offending rule id."""

    def __init__(self, rule_id: str, original: Exception) -> None:
        self.rule_id = rule_id
        self.original = original
        super().__init__(f"rule {rule_id} failed: {original!r}")


@dataclass
class EngineStats:
    pair_count: int = 0
    rule_invocations: int = 0
    relations_found: int = 0
    issues_found: int = 0
    duplicates_removed: int = 0
    rule_errors: list[str] = field(default_factory=list)


class DeterministicConflictEngine:
    """Runs every registered rule over every requirement pair.

    Execution order and output ordering are fully deterministic. Rule failures
    are isolated per rule invocation but never silently swallowed: by default
    a failing rule aborts the analysis with :class:`RuleEvaluationError` so
    programming errors surface immediately.
    """

    def __init__(
        self,
        rules: list[ConflictRule],
        issue_rules: list[IssueRule] | None = None,
        *,
        raise_on_rule_error: bool = True,
    ) -> None:
        self._rules = tuple(sorted(rules, key=lambda rule: rule.rule_id))
        self._issue_rules = tuple(sorted(issue_rules or [], key=lambda rule: rule.rule_id))
        self._raise_on_rule_error = raise_on_rule_error
        self.stats = EngineStats()

    @property
    def rules(self) -> tuple[ConflictRule, ...]:
        return self._rules

    @property
    def issue_rules(self) -> tuple[IssueRule, ...]:
        return self._issue_rules

    def analyze(
        self,
        requirements: list[NormalizedRequirement],
    ) -> tuple[list[RequirementRelation], list[RequirementIssue]]:
        self.stats = EngineStats()
        ordered = sorted(requirements, key=lambda item: item.requirement_id)

        relations: list[RequirementRelation] = []
        for index, left in enumerate(ordered):
            for right in ordered[index + 1 :]:
                self.stats.pair_count += 1
                for rule in self._rules:
                    self.stats.rule_invocations += 1
                    try:
                        relations.extend(rule.evaluate(left, right))
                    except Exception as exc:  # noqa: BLE001 — isolate per rule
                        self.stats.rule_errors.append(rule.rule_id)
                        if self._raise_on_rule_error:
                            raise RuleEvaluationError(rule.rule_id, exc) from exc

        issues: list[RequirementIssue] = []
        for requirement in ordered:
            for issue_rule in self._issue_rules:
                self.stats.rule_invocations += 1
                try:
                    issues.extend(issue_rule.evaluate_single(requirement))
                except Exception as exc:  # noqa: BLE001 — isolate per rule
                    self.stats.rule_errors.append(issue_rule.rule_id)
                    if self._raise_on_rule_error:
                        raise RuleEvaluationError(issue_rule.rule_id, exc) from exc

        deduplicated = self._deduplicate(relations)
        self.stats.duplicates_removed = len(relations) - len(deduplicated)
        self.stats.relations_found = len(deduplicated)
        unique_issues = self._deduplicate_issues(issues)
        self.stats.issues_found = len(unique_issues)
        return deduplicated, unique_issues

    @staticmethod
    def _deduplicate(
        relations: list[RequirementRelation],
    ) -> list[RequirementRelation]:
        by_id: dict[str, RequirementRelation] = {}
        for relation in relations:
            by_id.setdefault(relation.relation_id, relation)
        return sorted(
            by_id.values(),
            key=lambda item: (
                item.relation_type.value,
                item.rule_id,
                item.requirement_ids,
                item.relation_id,
            ),
        )

    @staticmethod
    def _deduplicate_issues(issues: list[RequirementIssue]) -> list[RequirementIssue]:
        by_id: dict[str, RequirementIssue] = {}
        for issue in issues:
            by_id.setdefault(issue.issue_id, issue)
        return sorted(
            by_id.values(),
            key=lambda item: (
                item.relation_type.value,
                item.rule_id,
                item.requirement_id,
                item.issue_id,
            ),
        )
