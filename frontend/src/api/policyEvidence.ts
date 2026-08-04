import {
  adaptApplicability,
  adaptPolicyEvidenceOutput,
  adaptPolicyVersion,
  adaptPolicyWithVersions,
} from '../adapters/policyEvidenceAdapter'
import type {
  PolicyApplicabilityViewModel,
  PolicyEvidenceOutputDTO,
  PolicyEvidenceSearchViewModel,
} from '../types/policyEvidence'
import type {
  PolicyVersionViewModel,
  PolicyWithVersionsViewModel,
  PolicyVersionDTO,
  PolicyWithVersionsDTO,
} from '../types/policyVersions'
import type { PolicyApplicabilityRequestDTO } from '../types/policyApplicability'
import { apiMode, delay, requestJson } from './client'
import { buildMockPolicyEvidence } from './mock/hybridAnalysisMock'
import {
  buildMockApplicability,
  buildMockPolicyVersion,
  buildMockPolicyVersions,
} from './mock/policyEvidenceMock'

// Standalone policy-evidence search (mirrors POST /api/policy-evidence/search).
export async function searchPolicyEvidence(
  args: import('../types/policyEvidence').SearchPolicyEvidenceArgsDTO,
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

// GET /api/policy-evidence/policies/{policy_id}/versions
export async function getPolicyVersions(
  policyId: string,
): Promise<PolicyWithVersionsViewModel> {
  if (apiMode === 'mock') {
    const dto = buildMockPolicyVersions(policyId)
    await delay(150)
    return adaptPolicyWithVersions(dto)
  }
  const dto = await requestJson<PolicyWithVersionsDTO>(
    `/api/policy-evidence/policies/${encodeURIComponent(policyId)}/versions`,
  )
  return adaptPolicyWithVersions(dto)
}

// GET /api/policy-evidence/versions/{version_id}
export async function getPolicyVersion(versionId: string): Promise<PolicyVersionViewModel> {
  if (apiMode === 'mock') {
    const v = buildMockPolicyVersion(versionId)
    await delay(120)
    // A synthetic fallback keeps the UI resilient if the mock has no entry.
    return adaptPolicyVersion(
      v ?? {
        version_id: versionId,
        policy_id: versionId,
        version_label: versionId,
        document_number: null,
        publication_date: null,
        effective_from: null,
        effective_to: null,
        status: 'unknown',
        status_as_of: null,
        issuing_authorities: [],
        jurisdiction_scope: null,
        source_document_hash: null,
        parser_version: null,
        extraction_method: 'deterministic',
        metadata_confidence: 0,
        requires_human_review: true,
        review_status: 'needs_review',
        supersedes_version_ids: [],
        superseded_by_version_ids: [],
        amends_version_ids: [],
        amended_by_version_ids: [],
        repeals_version_ids: [],
        repealed_by_version_ids: [],
        references_version_ids: [],
      },
    )
  }
  const dto = await requestJson<PolicyVersionDTO>(
    `/api/policy-evidence/versions/${encodeURIComponent(versionId)}`,
  )
  return adaptPolicyVersion(dto)
}

// POST /api/policy-evidence/versions/{version_id}/applicability
export async function evaluateVersionApplicability(
  versionId: string,
  args: PolicyApplicabilityRequestDTO,
): Promise<PolicyApplicabilityViewModel> {
  if (apiMode === 'mock') {
    const dto = buildMockApplicability(versionId, args)
    await delay(150)
    return adaptApplicability(dto) as PolicyApplicabilityViewModel
  }
  const body = JSON.stringify(args)
  const dto = await requestJson<import('../types/policyEvidence').PolicyApplicabilityDTO>(
    `/api/policy-evidence/versions/${encodeURIComponent(versionId)}/applicability`,
    { method: 'POST', body },
  )
  // The applicability endpoint always returns a full verdict object.
  return adaptApplicability(dto) as PolicyApplicabilityViewModel
}
