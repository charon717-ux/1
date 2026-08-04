import type { PolicyApplicabilityViewModel } from '../../../types/policyEvidence'
import type { PolicyVersionViewModel } from '../../../types/policyVersions'
import {
  APPLICABILITY_LABELS,
  APPLICABILITY_TONE,
} from './labels'
import { StatusPill } from '../shared'
import { toneClass } from '../tone'

// Three-dimension applicability explanation plus the composite verdict.
//
// Honesty rules:
//   * confidence is labelled "规则判断置信度" — it is NOT a legal-validity odds.
//   * reasons are ALWAYS shown (even when empty, shown as "（无具体说明）").
//   * a `repealed` / `superseded` / `future_effective` / `jurisdiction_mismatch`
//     version axis is surfaced as an explicit abstention cue, never as a
//     "confirmed conflict" claim.
export function ApplicabilityExplanation({
  applicability,
  version,
}: {
  applicability: PolicyApplicabilityViewModel | null
  version?: PolicyVersionViewModel | null
}) {
  if (!applicability) {
    return (
      <div className="pe-applicability pe-applicability--empty">
        <p className="muted">该证据未附带适用性判定（可能来自未提供适用性维度的检索结果）。</p>
      </div>
    )
  }

  const dims: Array<{ key: string; label: string; value: PolicyApplicabilityViewModel['status'] }> = [
    { key: 'date', label: '日期适用性', value: applicability.dateApplicability },
    { key: 'jurisdiction', label: '地区适用性', value: applicability.jurisdictionApplicability },
    { key: 'version', label: '版本适用性', value: applicability.versionApplicability },
  ]

  const conflictCue =
    applicability.versionApplicability === 'repealed' ||
    applicability.versionApplicability === 'superseded' ||
    applicability.versionApplicability === 'expired'

  return (
    <div className="pe-applicability">
      <div className="pe-applicability__composite">
        <span className="pe-applicability__composite-label">综合适用性</span>
        <StatusPill label={APPLICABILITY_LABELS[applicability.status]} tone={APPLICABILITY_TONE[applicability.status]} />
      </div>

      <dl className="pe-applicability__dims">
        {dims.map((dim) => (
          <div className="pe-applicability__dim" key={dim.key}>
            <dt>{dim.label}</dt>
            <dd>
              <span className={`status ${toneClass(APPLICABILITY_TONE[dim.value])}`}>{APPLICABILITY_LABELS[dim.value]}</span>
            </dd>
          </div>
        ))}
      </dl>

      <div className="pe-applicability__reasons">
        <span className="pe-applicability__reasons-label">判定依据</span>
        {applicability.reasons.length > 0 ? (
          <ul>
            {applicability.reasons.map((reason, i) => (
              <li key={i}>{reason}</li>
            ))}
          </ul>
        ) : (
          <p className="muted">（无具体说明）</p>
        )}
      </div>

      <div className="pe-applicability__confidence">
        规则判断置信度：
        <strong>{applicability.confidence == null ? '未知' : `${Math.round(applicability.confidence * 100)}%`}</strong>
        <span className="pe-applicability__confidence-hint">（基于规则引擎，非法律意见）</span>
      </div>

      {conflictCue && (
        <p className="pe-applicability__cue">
          该版本在版本维度上不构成“现行有效”依据，系统未自动判定其正确性，请结合版本关系人工核实。
        </p>
      )}
      {version?.requiresHumanReview && (
        <p className="pe-applicability__cue">该版本元数据标注需人工复核，上述判定仅供参考。</p>
      )}
    </div>
  )
}
