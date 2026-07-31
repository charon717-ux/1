import { describe, expect, it } from 'vitest'
import { adaptEvidenceReference } from './policyEvidenceAdapter'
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

describe('policyEvidenceAdapter.normalization', () => {
  it('normalizes a JurisdictionScope object into a display string', () => {
    const vm = adaptEvidenceReference({
      ...baseRef,
      jurisdiction_scope: {
        country_code: 'national',
        province_codes: ['31'],
        city_codes: [],
        district_codes: [],
        named_regions: [],
        organization_scope: null,
        scope_description: null,
      },
    })
    expect(typeof vm.jurisdictionScope).toBe('string')
    expect(vm.jurisdictionScope).toContain('national')
    expect(vm.jurisdictionScope).toContain('31')
  })

  it('passes through a string jurisdiction_scope unchanged', () => {
    const vm = adaptEvidenceReference({ ...baseRef, jurisdiction_scope: 'national' })
    expect(vm.jurisdictionScope).toBe('national')
  })

  it('returns null for a missing jurisdiction_scope', () => {
    const vm = adaptEvidenceReference({ ...baseRef, jurisdiction_scope: null })
    expect(vm.jurisdictionScope).toBeNull()
  })
})
