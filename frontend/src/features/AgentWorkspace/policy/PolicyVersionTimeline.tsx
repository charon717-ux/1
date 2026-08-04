import type { PolicyDocumentViewModel, PolicyVersionViewModel } from '../../../types/policyVersions'
import { formatDate, RELATION_TYPE_LABELS } from './labels'
import { PolicyStatusBadge } from './PolicyStatusBadge'
import { PolicyVersionRelationList } from './PolicyVersionRelationList'

interface TimelineProps {
  policy: PolicyDocumentViewModel
  versions: PolicyVersionViewModel[]
  selectedVersionId: string | null
  onSelectVersion: (versionId: string) => void
}

// Vertical version timeline. Degrades to a stacked list on narrow screens via
// CSS. Surfaces human-review warnings for:
//   * multiple effective/valid versions ("请勿默认最新上传即最新有效"),
//   * a relation whose target is outside the current list,
//   * a high-confidence relation carrying no evidence reference.
export function PolicyVersionTimeline({ policy, versions, selectedVersionId, onSelectVersion }: TimelineProps) {
  const sorted = [...versions].sort((a, b) => {
    const af = a.effectiveFrom ?? ''
    const bf = b.effectiveFrom ?? ''
    if (af === bf) return a.versionLabel.localeCompare(b.versionLabel)
    return af.localeCompare(bf)
  })

  const validCount = versions.filter(
    (v) => v.status === 'effective' || v.status === 'published' || v.status === 'amended',
  ).length
  const multiValid = validCount > 1

  const versionIds = new Set(versions.map((v) => v.versionId))
  const missingTargets = versions.some((v) =>
    v.relations.some((r) => !versionIds.has(r.targetVersionId)),
  )
  const strongNoEvidence = versions.some((v) =>
    v.relations.some((r) => !r.isCandidate && r.confidence >= 0.9 && !r.evidenceReference),
  )

  return (
    <div className="pe-timeline">
      <div className="pe-timeline__head">
        <h4>{policy.title}</h4>
        {policy.documentNumber && <span className="pe-timeline__docnum">{policy.documentNumber}</span>}
      </div>

      {(multiValid || missingTargets || strongNoEvidence) && (
        <div className="pe-timeline__warnings" role="alert">
          {multiValid && (
            <p>存在多个现行/有效版本，请勿默认“最新上传即最新有效”，请结合查询日期与地区人工确认适用版本。</p>
          )}
          {missingTargets && (
            <p>部分版本关系指向当前列表之外的版本（可能跨政策族），无法在此确认目标，请人工核实。</p>
          )}
          {strongNoEvidence && (
            <p>存在置信度较高但未附证据的关系，建议人工复核其依据。</p>
          )}
        </div>
      )}

      <ol className="pe-timeline__list">
        {sorted.map((version) => {
          const isSelected = version.versionId === selectedVersionId
          return (
            <li
              key={version.versionId}
              className={`pe-timeline__node${isSelected ? ' pe-timeline__node--selected' : ''}`}
            >
              <div className="pe-timeline__dot" aria-hidden="true" />
              <div className="pe-timeline__body">
                <button
                  type="button"
                  className="pe-timeline__select"
                  aria-pressed={isSelected}
                  onClick={() => onSelectVersion(version.versionId)}
                >
                  <strong>{version.versionLabel}</strong>
                  <PolicyStatusBadge status={version.status} />
                </button>
                <div className="pe-timeline__dates">
                  {formatDate(version.effectiveFrom) ?? '生效未知'}
                  {' — '}
                  {formatDate(version.effectiveTo) ?? '至今'}
                </div>
                {version.relations.length > 0 && (
                  <PolicyVersionRelationList
                    relations={version.relations}
                    labelOf={(id) =>
                      id === version.versionId
                        ? version.versionLabel
                        : (versions.find((v) => v.versionId === id)?.versionLabel ??
                          (version.relations.find((r) => r.targetVersionId === id)
                            ? `未知目标（${id.slice(0, 8)}…）`
                            : id))
                    }
                  />
                )}
              </div>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

export { RELATION_TYPE_LABELS }
