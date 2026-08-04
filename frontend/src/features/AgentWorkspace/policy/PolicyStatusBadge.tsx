import type { PolicyStatus } from '../../../types/policyEvidence'
import { POLICY_STATUS_LABELS, POLICY_STATUS_TONE } from './labels'
import { StatusPill } from '../shared'
import { toneClass } from '../tone'

export function PolicyStatusBadge({ status }: { status: PolicyStatus | null }) {
  if (!status) {
    return <span className={`status ${toneClass('neutral')}`}>状态未知</span>
  }
  return <StatusPill label={POLICY_STATUS_LABELS[status]} tone={POLICY_STATUS_TONE[status]} />
}
