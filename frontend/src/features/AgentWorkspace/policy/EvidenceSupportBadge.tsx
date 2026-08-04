import type { EvidenceSupportStatus } from '../../../types/policyEvidence'
import { SUPPORT_LABELS, SUPPORT_TONE } from './labels'
import { StatusPill } from '../shared'
import { toneClass } from '../tone'

export function EvidenceSupportBadge({ status }: { status: EvidenceSupportStatus | null }) {
  if (!status) {
    return <span className={`status ${toneClass('neutral')}`}>未判定</span>
  }
  return <StatusPill label={SUPPORT_LABELS[status]} tone={SUPPORT_TONE[status]} />
}
