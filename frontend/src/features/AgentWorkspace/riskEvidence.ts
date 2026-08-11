import type { RelationViewModel, SemanticDecisionViewModel } from '../../types/analysis'
import type { EvidenceReferenceViewModel } from '../../types/policyEvidence'

function sameRequirementPair(left: [string, string], right: [string, string]): boolean {
  return left[0] === right[0] && left[1] === right[1]
    || left[0] === right[1] && left[1] === right[0]
}

export function evidenceForRelation(
  relation: RelationViewModel,
  decisions: SemanticDecisionViewModel[],
): EvidenceReferenceViewModel[] {
  const evidence = new Map<string, EvidenceReferenceViewModel>()
  for (const decision of decisions) {
    if (decision.relationType !== relation.relationType) continue
    if (!sameRequirementPair(relation.requirementIds, [decision.leftRequirementId, decision.rightRequirementId])) continue
    for (const item of decision.policyEvidenceRefs) evidence.set(item.evidenceId, item)
  }
  return [...evidence.values()]
}
