import { describe, expect, it } from 'vitest'
import { adaptEvidenceReference, jurisdictionLabel } from './policyEvidenceAdapter'
import type { EvidenceReferenceV2DTO } from '../types/policyEvidence'

const baseRef: EvidenceReferenceV2DTO = {
  evidence_id: 'ev-1',
  document_id: 'doc-1',
  policy_id: 'pol-1',
  version_id: 'ver-1',
  title: '示例证据',
  document_number: null,
  issuing_authorities: ['中国民用航空局'],
  locator: {
    locator_type: 'section',
    page_start: null,
    page_end: null,
    section_title: null,
    paragraph_start: null,
    paragraph_end: null,
    chunk_id: null,
    character_start: null,
    character_end: null,
    source_document_hash: null,
    parser_version: null,
    locator_confidence: null,
  },
  excerpt: '示例摘录',
  jurisdiction_scope: null,
  publication_date: null,
  effective_from: null,
  effective_to: null,
  policy_status: 'effective',
  applicability: null,
  retrieval_score: null,
  rerank_score: null,
  source_url: null,
  source_document_hash: null,
  evidence_support_status: null,
  requires_human_review: false,
}

describe('policyEvidenceAdapter.jurisdictionScope', () => {
  it('normalizes a JurisdictionScope object into a structured ViewModel', () => {
    const vm = adaptEvidenceReference({
      ...baseRef,
      jurisdiction_scope: {
        country_code: 'CN',
        province_codes: ['31'],
        city_codes: [],
        district_codes: [],
        named_regions: [],
        organization_scope: null,
        scope_description: null,
        extraction_source: 'deterministic',
        confidence: 0.9,
        requires_human_review: false,
      },
    })
    expect(vm.jurisdictionScope).not.toBeNull()
    expect(vm.jurisdictionScope?.countryCode).toBe('CN')
    expect(vm.jurisdictionScope?.provinceCodes).toContain('31')
    expect(jurisdictionLabel(vm.jurisdictionScope)).toContain('CN')
    expect(jurisdictionLabel(vm.jurisdictionScope)).toContain('31')
  })

  it('treats a bare string jurisdiction_scope as an unknown scope', () => {
    const vm = adaptEvidenceReference({ ...baseRef, jurisdiction_scope: 'national' })
    expect(vm.jurisdictionScope?.scopeDescription).toBe('national')
    expect(vm.jurisdictionScope?.requiresHumanReview).toBe(true)
  })

  it('returns null for a missing jurisdiction_scope', () => {
    const vm = adaptEvidenceReference({ ...baseRef, jurisdiction_scope: null })
    expect(vm.jurisdictionScope).toBeNull()
  })
})

describe('policyEvidenceAdapter.applicability', () => {
  it('maps the three applicability dimensions as ApplicabilityStatus enums', () => {
    const vm = adaptEvidenceReference({
      ...baseRef,
      applicability: {
        status: 'applicable',
        date_applicability: 'applicable',
        jurisdiction_applicability: 'jurisdiction_mismatch',
        version_applicability: 'applicable',
        reasons: ['理由一', '理由二'],
        confidence: 0.7,
        requires_human_review: false,
      },
    })
    expect(vm.applicability?.dateApplicability).toBe('applicable')
    expect(vm.applicability?.jurisdictionApplicability).toBe('jurisdiction_mismatch')
    expect(vm.applicability?.versionApplicability).toBe('applicable')
    expect(vm.applicability?.reasons).toEqual(['理由一', '理由二'])
  })
})

describe('policyEvidenceAdapter.review', () => {
  it('attaches per-evidence review findings and the aggregate result', () => {
    const vm = adaptEvidenceReference(
      { ...baseRef },
      {
        reviewFindings: [
          { code: 'EVD-1', severity: 'warning', message: '需复核', evidenceId: 'ev-1' },
        ],
        reviewResult: {
          approved: true,
          supportStatus: 'supported',
          findings: [],
          applicableCount: 1,
          uncertainCount: 0,
          rejectedCount: 0,
          rejectionReasons: [],
          requiresHumanReview: false,
          forceAbstention: false,
        },
      },
    )
    expect(vm.reviewFindings).toHaveLength(1)
    expect(vm.reviewFindings[0].code).toBe('EVD-1')
    expect(vm.reviewResult?.supportStatus).toBe('supported')
  })
})
