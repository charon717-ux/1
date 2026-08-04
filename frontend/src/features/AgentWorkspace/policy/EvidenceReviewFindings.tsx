import type {
  EvidenceReviewFindingViewModel,
  EvidenceSupportStatus,
} from '../../../types/policyEvidence'
import {
  SEVERITY_LABELS,
  SEVERITY_TONE,
  SUPPORT_DESCRIPTIONS,
} from './labels'
import { EvidenceSupportBadge } from './EvidenceSupportBadge'
import { toneClass } from '../tone'

// Evidence-support status + per-evidence review findings.
//
// When a `contradictory` support status is present we render both sides and
// explicitly state the system did NOT auto-pick a "correct" version. A
// `forceAbstention` flag is shown as an abstention note, never as "confirmed
// conflict".
export function EvidenceReviewFindings({
  findings,
  supportStatus,
  forceAbstention,
}: {
  findings: EvidenceReviewFindingViewModel[]
  supportStatus?: EvidenceSupportStatus | null
  forceAbstention?: boolean
}) {
  const contradictory = supportStatus === 'contradictory'
  return (
    <div className="pe-review">
      {supportStatus && (
        <div className="pe-review__support">
          <span className="pe-review__support-label">证据支持状态</span>
          <EvidenceSupportBadge status={supportStatus} />
          <span className="pe-review__support-desc">{SUPPORT_DESCRIPTIONS[supportStatus]}</span>
        </div>
      )}

      {contradictory && (
        <p className="pe-review__contradiction">
          存在相互矛盾的证据。系统未自动判定哪条证据正确，请在人工复核中确认取舍。
        </p>
      )}

      {forceAbstention && (
        <p className="pe-review__abstention">
          无“适用且支持”的证据可支撑结论，系统已据此回避确定性判断（abstention），而非确认冲突。
        </p>
      )}

      {findings.length > 0 && (
        <div className="pe-review__findings">
          <span className="pe-review__findings-label">复核发现</span>
          <ul>
            {findings.map((finding, i) => (
              <li key={i} className="pe-review__finding">
                <span className={`status ${toneClass(SEVERITY_TONE[finding.severity])}`}>
                  {SEVERITY_LABELS[finding.severity]}
                </span>
                <code className="pe-review__finding-code">{finding.code}</code>
                <span className="pe-review__finding-msg">{finding.message}</span>
                {finding.evidenceId && <span className="pe-review__finding-ev">证据 {finding.evidenceId}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}

      {!supportStatus && findings.length === 0 && !forceAbstention && (
        <p className="muted">该证据未附带支持状态或复核发现。</p>
      )}
    </div>
  )
}
