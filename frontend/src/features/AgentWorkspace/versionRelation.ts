import type { PolicyVersionRelationViewModel } from '../../types/policyVersions'

const NEWER_SOURCE_RELATIONS = new Set(['supersedes', 'amends', 'repeals'])

export function versionRelationDirection(relation: PolicyVersionRelationViewModel): {
  fromVersionId: string
  toVersionId: string
} {
  return NEWER_SOURCE_RELATIONS.has(relation.relationType)
    ? { fromVersionId: relation.targetVersionId, toVersionId: relation.sourceVersionId }
    : { fromVersionId: relation.sourceVersionId, toVersionId: relation.targetVersionId }
}
