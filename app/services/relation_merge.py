"""Deterministic-first merge of rule relations and semantic decisions.

Merge rules (phase-3 contract):

* deterministic relations are the stable baseline — they are NEVER deleted,
  weakened or re-typed by the semantic layer;
* a semantic decision that AGREES with a deterministic relation upgrades the
  existing relation's ``judgment_source`` to ``rule_and_llm`` (id unchanged);
* a semantic-only assertion becomes a NEW relation with
  ``judgment_source=llm`` and ``requires_human_review=True`` — the model
  never silently overrides the rule engine;
* abstained / ``no_relation`` / ``insufficient_information`` decisions never
  produce a relation and are never faked as "no conflict";
* relation ids are stable (identical inputs -> identical ids) and the output
  ordering is deterministic.
"""

from __future__ import annotations

from pydantic import Field

from app.schemas.requirement_analysis import AnalysisModel
from app.schemas.requirement_relations import (
    JudgmentSource,
    RelationSeverity,
    RelationType,
    RequirementRelation,
    deterministic_relation_id,
)
from app.schemas.semantic_conflict import (
    CONCRETE_SEMANTIC_RELATIONS,
    SemanticConflictDecision,
    SemanticRelationType,
)

#: rule_id recorded on relations created from semantic decisions.
SEMANTIC_RULE_ID = "SEMANTIC_AGENT_V1"

#: Semantic relation vocabulary -> deterministic relation vocabulary.
SEMANTIC_TO_RELATION_TYPE: dict[SemanticRelationType, RelationType] = {
    SemanticRelationType.SEMANTIC_DUPLICATE: RelationType.DUPLICATE,
    SemanticRelationType.OBJECTIVE_CONFLICT: RelationType.OBJECTIVE_CONFLICT,
    SemanticRelationType.IMPLICIT_DEPENDENCY: RelationType.DEPENDENCY,
    SemanticRelationType.RESPONSIBILITY_AMBIGUITY: RelationType.RESPONSIBILITY_CONFLICT,
    SemanticRelationType.POTENTIAL_POLICY_CONFLICT: RelationType.POLICY_CONFLICT,
}


class MergeResult(AnalysisModel):
    relations: list[RequirementRelation] = Field(default_factory=list)
    upgraded_relation_ids: list[str] = Field(default_factory=list)
    added_semantic_relation_ids: list[str] = Field(default_factory=list)
    skipped_decisions: int = Field(default=0, ge=0)
    notes: list[str] = Field(default_factory=list)


def merge_relations(
    deterministic_relations: list[RequirementRelation],
    semantic_decisions: list[SemanticConflictDecision],
) -> MergeResult:
    """Merge semantic decisions into the deterministic baseline."""

    merged: dict[str, RequirementRelation] = {
        relation.relation_id: relation for relation in deterministic_relations
    }
    upgraded: list[str] = []
    added: list[str] = []
    skipped = 0
    notes: list[str] = []

    for decision in _stable_decisions(semantic_decisions):
        if decision.abstained or decision.relation_type not in CONCRETE_SEMANTIC_RELATIONS:
            skipped += 1
            if decision.relation_type is SemanticRelationType.INSUFFICIENT_INFORMATION:
                notes.append(
                    "语义层信息不足（"
                    f"{decision.left_requirement_id}/{decision.right_requirement_id}"
                    "）：不生成关系，也不视为无冲突"
                )
            continue
        # Guard: a policy conflict without evidence must never enter the merge.
        if (
            decision.relation_type is SemanticRelationType.POTENTIAL_POLICY_CONFLICT
            and not decision.evidence_refs
        ):
            skipped += 1
            notes.append("政策冲突断言缺少证据，已跳过（不允许无证据断言）")
            continue

        mapped_type = SEMANTIC_TO_RELATION_TYPE[decision.relation_type]
        pair = tuple(sorted((decision.left_requirement_id, decision.right_requirement_id)))
        agreement = _find_agreement(merged.values(), pair, mapped_type)
        if agreement is not None:
            update: dict[str, object] = {
                "judgment_source": JudgmentSource.RULE_AND_LLM,
                "confidence": max(agreement.confidence, decision.confidence),
            }
            merged[agreement.relation_id] = agreement.model_copy(update=update)
            if agreement.relation_id not in upgraded:
                upgraded.append(agreement.relation_id)
            continue

        relation = _semantic_relation(decision, mapped_type, pair)
        if relation.relation_id in merged:
            # Duplicate semantic assertion (same pair/type/fields) — dedup.
            skipped += 1
            continue
        merged[relation.relation_id] = relation
        added.append(relation.relation_id)

    ordered = sorted(merged.values(), key=lambda r: (r.relation_type.value, r.relation_id))
    return MergeResult(
        relations=ordered,
        upgraded_relation_ids=sorted(upgraded),
        added_semantic_relation_ids=sorted(added),
        skipped_decisions=skipped,
        notes=notes,
    )


# --------------------------------------------------------------------------- #
# internals
# --------------------------------------------------------------------------- #
def _stable_decisions(
    decisions: list[SemanticConflictDecision],
) -> list[SemanticConflictDecision]:
    return sorted(
        decisions,
        key=lambda d: (d.left_requirement_id, d.right_requirement_id, d.relation_type.value),
    )


def _find_agreement(
    relations: object,
    pair: tuple[str, ...],
    mapped_type: RelationType,
) -> RequirementRelation | None:
    for relation in relations:  # type: ignore[attr-defined]
        if not isinstance(relation, RequirementRelation):  # pragma: no cover
            continue
        # Only the deterministic baseline can be "upgraded". A semantic-only
        # relation already in ``merged`` must NOT be matched here — otherwise a
        # second identical semantic assertion would be mis-read as "agreement"
        # and silently re-typed instead of being deduplicated (skipped).
        if relation.judgment_source is not JudgmentSource.RULE:
            continue
        if (
            tuple(sorted(relation.requirement_ids)) == pair
            and relation.relation_type is mapped_type
        ):
            return relation
    return None


def _semantic_relation(
    decision: SemanticConflictDecision,
    mapped_type: RelationType,
    pair: tuple[str, ...],
) -> RequirementRelation:
    relation_id = deterministic_relation_id(
        rule_id=SEMANTIC_RULE_ID,
        relation_type=mapped_type,
        requirement_ids=pair,
        conflicting_fields=decision.conflicting_fields,
    )
    return RequirementRelation(
        relation_id=relation_id,
        relation_type=mapped_type,
        requirement_ids=(pair[0], pair[1]),
        conflicting_fields=sorted(decision.conflicting_fields),
        explanation=decision.explanation,
        severity=RelationSeverity.MEDIUM,
        confidence=decision.confidence,
        judgment_source=JudgmentSource.LLM,
        rule_id=SEMANTIC_RULE_ID,
        evidence_values={
            "model_name": decision.model_name,
            "prompt_version": decision.prompt_version,
            "evidence_ref_count": len(decision.evidence_refs),
        },
        requires_human_review=True,
    )
