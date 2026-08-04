import type { PolicyVersionRelationViewModel } from '../../../types/policyVersions'
import { RELATION_TYPE_LABELS } from './labels'

// Flattened relation list for a single version. Targets are resolved to labels
// via `labelOf` (falls back to the raw id when unknown). Candidate relations are
// explicitly labelled "待确认" — never silently treated as confirmed.
export function PolicyVersionRelationList({
  relations,
  labelOf,
}: {
  relations: PolicyVersionRelationViewModel[]
  labelOf: (versionId: string) => string
}) {
  if (relations.length === 0) return null
  return (
    <ul className="pe-relations">
      {relations.map((rel) => (
        <li key={rel.relationId} className="pe-relations__item">
          <span className="pe-relations__type">{RELATION_TYPE_LABELS[rel.relationType]}</span>
          <span className="pe-relations__target">{labelOf(rel.targetVersionId)}</span>
          {rel.isCandidate && <span className="pe-relations__candidate">待确认</span>}
          {rel.confirmedByHuman && <span className="pe-relations__confirmed">人工已确认</span>}
          {rel.confidence != null && (
            <span className="pe-relations__confidence">置信度 {Math.round(rel.confidence * 100)}%</span>
          )}
        </li>
      ))}
    </ul>
  )
}
