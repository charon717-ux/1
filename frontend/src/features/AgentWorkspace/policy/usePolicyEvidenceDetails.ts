import { useCallback, useState } from 'react'

import { ApiClientError, ContractMismatchError } from '../../../api/errors'
import {
  evaluateVersionApplicability,
  getPolicyVersion,
  getPolicyVersions,
} from '../../../api/policyEvidence'
import type { PolicyApplicabilityRequestDTO } from '../../../types/policyApplicability'
import type { PolicyApplicabilityViewModel } from '../../../types/policyEvidence'
import type { PolicyVersionViewModel } from '../../../types/policyVersions'
import type { PolicyWithVersionsViewModel } from '../../../types/policyVersions'

export type DetailStatus = 'idle' | 'loading' | 'success' | 'error'

// UI-error taxonomy from the F2.4 spec (Section 14).
export type PolicyEvidenceErrorKind =
  | 'policy_not_found'
  | 'version_not_found'
  | 'validation_error'
  | 'network_error'
  | 'timeout'
  | 'contract_mismatch'
  | 'unknown'

export interface DetailState<T> {
  status: DetailStatus
  data: T | null
  error: PolicyEvidenceErrorKind | null
  errorDetail?: string
}

function mapError(err: unknown): { kind: PolicyEvidenceErrorKind; detail?: string } {
  if (err instanceof ContractMismatchError) {
    return { kind: 'contract_mismatch', detail: err.detail }
  }
  if (err instanceof ApiClientError) {
    if (err.status === 404) {
      // Backend messages distinguish "policy X not found" vs "policy version X not found".
      return { kind: /version/i.test(err.message) ? 'version_not_found' : 'policy_not_found', detail: err.message }
    }
    if (err.code === 'NETWORK_UNAVAILABLE') return { kind: 'network_error', detail: err.message }
    if (err.code === 'REQUEST_TIMEOUT') return { kind: 'timeout', detail: err.message }
    if (err.status === 400) return { kind: 'validation_error', detail: err.message }
    return { kind: 'unknown', detail: err.message }
  }
  return { kind: 'unknown', detail: String(err) }
}

const idle = <T,>(): DetailState<T> => ({ status: 'idle', data: null, error: null })

/**
 * Loads and caches policy versions + applicability verdicts for the lifetime of
 * the component that uses it (the drawer). Cache keys:
 *   * versions: `policy:{policyId}` and `version:{versionId}`
 *   * applicability: `{versionId}|{query_date}|{jurisdiction_id}`
 * Nothing is persisted beyond the current page; a failed detail fetch never
 * crashes the base evidence card. The guard reads the current state BEFORE
 * issuing a request so an already-loaded (or in-flight) key is never refetched.
 */
export function usePolicyEvidenceDetails() {
  const [versionsByPolicy, setVersionsByPolicy] = useState<Record<string, DetailState<PolicyWithVersionsViewModel>>>({})
  const [versionById, setVersionById] = useState<Record<string, DetailState<PolicyVersionViewModel>>>({})
  const [applicability, setApplicability] = useState<Record<string, DetailState<PolicyApplicabilityViewModel>>>({})

  const loadVersions = useCallback(
    async (policyId: string) => {
      const key = `policy:${policyId}`
      const existing = versionsByPolicy[key]
      if (existing?.status === 'success' || existing?.status === 'loading') return
      setVersionsByPolicy((prev) => ({ ...prev, [key]: { status: 'loading', data: null, error: null } }))
      try {
        const data = await getPolicyVersions(policyId)
        setVersionsByPolicy((prev) => ({ ...prev, [key]: { status: 'success', data, error: null } }))
      } catch (err) {
        const mapped = mapError(err)
        setVersionsByPolicy((prev) => ({ ...prev, [key]: { status: 'error', data: null, error: mapped.kind, errorDetail: mapped.detail } }))
      }
    },
    [versionsByPolicy],
  )

  const loadVersion = useCallback(
    async (versionId: string) => {
      const key = `version:${versionId}`
      const existing = versionById[key]
      if (existing?.status === 'success' || existing?.status === 'loading') return
      setVersionById((prev) => ({ ...prev, [key]: { status: 'loading', data: null, error: null } }))
      try {
        const data = await getPolicyVersion(versionId)
        setVersionById((prev) => ({ ...prev, [key]: { status: 'success', data, error: null } }))
      } catch (err) {
        const mapped = mapError(err)
        setVersionById((prev) => ({ ...prev, [key]: { status: 'error', data: null, error: mapped.kind, errorDetail: mapped.detail } }))
      }
    },
    [versionById],
  )

  const loadApplicability = useCallback(
    async (versionId: string, args: PolicyApplicabilityRequestDTO) => {
      const key = `${versionId}|${args.query_date}|${args.jurisdiction_id}`
      const existing = applicability[key]
      if (existing?.status === 'success' || existing?.status === 'loading') return
      setApplicability((prev) => ({ ...prev, [key]: { status: 'loading', data: null, error: null } }))
      try {
        const data = await evaluateVersionApplicability(versionId, args)
        setApplicability((prev) => ({ ...prev, [key]: { status: 'success', data, error: null } }))
      } catch (err) {
        const mapped = mapError(err)
        setApplicability((prev) => ({ ...prev, [key]: { status: 'error', data: null, error: mapped.kind, errorDetail: mapped.detail } }))
      }
    },
    [applicability],
  )

  return { versionsByPolicy, versionById, applicability, loadVersions, loadVersion, loadApplicability, idle }
}
