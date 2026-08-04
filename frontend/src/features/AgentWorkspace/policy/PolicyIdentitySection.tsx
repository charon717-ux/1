import type { EvidenceReferenceViewModel } from '../../../types/policyEvidence'
import type { PolicyDocumentViewModel } from '../../../types/policyVersions'
import { formatDate, jurisdictionLabel, POLICY_STATUS_NOTE } from './labels'
import { PolicyStatusBadge } from './PolicyStatusBadge'

// Logical policy identity block. Prefers the fetched `PolicyDocumentViewModel`
// when available, but always falls back to the per-evidence fields so the base
// card survives a failed version fetch.
export function PolicyIdentitySection({
  evidence,
  policy,
}: {
  evidence: EvidenceReferenceViewModel
  policy: PolicyDocumentViewModel | null
}) {
  const title = policy?.title ?? evidence.title
  const documentNumber = policy?.documentNumber ?? evidence.documentNumber
  const authorities = policy?.issuingAuthorities?.length ? policy.issuingAuthorities : evidence.issuingAuthorities
  const scope = policy?.jurisdictionScope ?? evidence.jurisdictionScope
  const status = policy?.policyId ? evidence.policyStatus : evidence.policyStatus
  const scopeLabel = jurisdictionLabel(scope)

  return (
    <div className="pe-identity">
      <h4 className="pe-identity__title">{title}</h4>
      <div className="pe-identity__meta">
        {documentNumber && <span className="pe-identity__docnum">{documentNumber}</span>}
        {authorities.length > 0 && <span>{authorities.join('、')}</span>}
      </div>
      <div className="pe-identity__rows">
        {status && (
          <div className="pe-identity__row">
            <span className="pe-identity__label">效力状态</span>
            <PolicyStatusBadge status={status} />
          </div>
        )}
        {scopeLabel && (
          <div className="pe-identity__row">
            <span className="pe-identity__label">适用范围</span>
            <span>{scopeLabel}</span>
          </div>
        )}
        {evidence.publicationDate && (
          <div className="pe-identity__row">
            <span className="pe-identity__label">发布日期</span>
            <span>{formatDate(evidence.publicationDate) ?? evidence.publicationDate}</span>
          </div>
        )}
        {(evidence.effectiveFrom || evidence.effectiveTo) && (
          <div className="pe-identity__row">
            <span className="pe-identity__label">施行期间</span>
            <span>
              {formatDate(evidence.effectiveFrom) ?? evidence.effectiveFrom ?? '未知'}
              {' — '}
              {formatDate(evidence.effectiveTo) ?? evidence.effectiveTo ?? '至今'}
            </span>
          </div>
        )}
      </div>
      {status && POLICY_STATUS_NOTE[status] && (
        <p className="pe-identity__note">{POLICY_STATUS_NOTE[status]}</p>
      )}
    </div>
  )
}
