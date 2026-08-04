import type { EvidenceReferenceViewModel } from '../../../types/policyEvidence'
import {
  APPLICABILITY_LABELS,
  APPLICABILITY_TONE,
  locatorDescription,
  SUPPORT_LABELS,
  SUPPORT_TONE,
} from './labels'
import { toneClass } from '../tone'

// Base, always-rendered evidence card. Opening the detail drawer never depends
// on the version fetch, so a failed detail load cannot break this card.
export function PolicyEvidenceCard({
  evidence,
  versionLabel,
  onOpen,
}: {
  evidence: EvidenceReferenceViewModel
  versionLabel?: string | null
  onOpen: (evidence: EvidenceReferenceViewModel) => void
}) {
  const applicability = evidence.applicability?.status ?? null
  const support = evidence.evidenceSupportStatus
  const loc = locatorDescription(evidence.locator)

  return (
    <article className="ws-card ws-evidence-card pe-card">
      <header className="ws-card__header">
        <strong>{evidence.title}</strong>
        {applicability && (
          <span className={`status ${toneClass(APPLICABILITY_TONE[applicability])}`}>
            {APPLICABILITY_LABELS[applicability]}
          </span>
        )}
      </header>

      <div className="ws-evidence-card__doc">
        {evidence.documentNumber && <span>{evidence.documentNumber}</span>}
        {versionLabel && <span>{versionLabel}</span>}
        {evidence.issuingAuthorities.length > 0 && <span>{evidence.issuingAuthorities.join('、')}</span>}
      </div>

      {evidence.excerpt && (
        <blockquote className="ws-evidence-card__excerpt">{evidence.excerpt}</blockquote>
      )}

      <div className="ws-card__meta">
        {support && (
          <span>
            支持状态：
            <span className={`status ${toneClass(SUPPORT_TONE[support])}`}>{SUPPORT_LABELS[support]}</span>
          </span>
        )}
        {loc && <span>定位：{loc}</span>}
      </div>

      {evidence.requiresHumanReview && <span className="manual-tag">需人工复核</span>}

      <div className="pe-card__actions">
        <button type="button" className="pe-card__open" onClick={() => onOpen(evidence)}>
          查看证据详情
        </button>
      </div>
    </article>
  )
}
