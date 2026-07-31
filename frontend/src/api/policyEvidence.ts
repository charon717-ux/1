import { adaptPolicyEvidenceOutput } from '../adapters/policyEvidenceAdapter'
import type {
  PolicyEvidenceOutputDTO,
  PolicyEvidenceSearchViewModel,
  SearchPolicyEvidenceArgsDTO,
} from '../types/policyEvidence'
import { apiMode, delay, requestJson } from './client'
import { buildMockPolicyEvidence } from './mock/hybridAnalysisMock'

// Standalone policy-evidence search (mirrors POST /api/policy-evidence/search).
export async function searchPolicyEvidence(
  args: SearchPolicyEvidenceArgsDTO,
): Promise<PolicyEvidenceSearchViewModel> {
  if (apiMode === 'mock') {
    const dto = buildMockPolicyEvidence(args)
    await delay(200)
    return adaptPolicyEvidenceOutput(dto)
  }
  const body = JSON.stringify(args)
  const dto = await requestJson<PolicyEvidenceOutputDTO>('/api/policy-evidence/search', {
    method: 'POST',
    body,
  })
  return adaptPolicyEvidenceOutput(dto)
}
