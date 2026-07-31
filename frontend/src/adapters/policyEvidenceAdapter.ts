import type {
  EvidenceLocatorDTO,
  EvidenceLocatorViewModel,
  EvidenceReferenceV2DTO,
  EvidenceReferenceViewModel,
  PolicyApplicabilityDTO,
  PolicyApplicabilityViewModel,
  PolicyEvidenceOutputDTO,
  PolicyEvidenceSearchViewModel,
} from '../types/policyEvidence'

export function adaptLocator(dto: EvidenceLocatorDTO | null): EvidenceLocatorViewModel | null {
  if (!dto) return null
  return {
    locatorType: dto.locator_type,
    pageStart: dto.page_start,
    pageEnd: dto.page_end,
    sectionTitle: dto.section_title,
    paragraphStart: dto.paragraph_start,
    paragraphEnd: dto.paragraph_end,
    chunkId: dto.chunk_id,
    characterStart: dto.character_start,
    characterEnd: dto.character_end,
    sourceDocumentHash: dto.source_document_hash,
    parserVersion: dto.parser_version,
    locatorConfidence: dto.locator_confidence,
  }
}

export function adaptApplicability(
  dto: PolicyApplicabilityDTO | null,
): PolicyApplicabilityViewModel | null {
  if (!dto) return null
  return {
    status: dto.status,
    dateApplicability: dto.date_applicability,
    jurisdictionApplicability: dto.jurisdiction_applicability,
    versionApplicability: dto.version_applicability,
    reasons: dto.reasons ?? [],
    confidence: dto.confidence,
    requiresHumanReview: dto.requires_human_review,
  }
}

// Real backend returns a `JurisdictionScope` OBJECT; the mock returns a string.
// Normalize both into a short display string for the ViewModel.
function normalizeJurisdictionScope(scope: unknown): string | null {
  if (scope === null || scope === undefined) return null
  if (typeof scope === 'string') return scope
  if (typeof scope === 'object') {
    const s = scope as Record<string, unknown>
    const parts: string[] = []
    const pushList = (label: string, value: unknown) => {
      if (Array.isArray(value) && value.length > 0) parts.push(`${label}:${(value as unknown[]).join('/')}`)
    }
    if (typeof s.country_code === 'string') parts.push(s.country_code)
    pushList('省', s.province_codes)
    pushList('市', s.city_codes)
    pushList('区', s.district_codes)
    if (Array.isArray(s.named_regions) && s.named_regions.length > 0) {
      parts.push((s.named_regions as unknown[]).join('/'))
    }
    if (typeof s.organization_scope === 'string') parts.push(s.organization_scope)
    if (parts.length === 0 && typeof s.scope_description === 'string') return s.scope_description
    return parts.length ? parts.join(' ') : null
  }
  return String(scope)
}

export function adaptEvidenceReference(dto: EvidenceReferenceV2DTO): EvidenceReferenceViewModel {
  return {
    evidenceId: dto.evidence_id,
    documentId: dto.document_id,
    policyId: dto.policy_id,
    versionId: dto.version_id,
    title: dto.title,
    documentNumber: dto.document_number,
    issuingAuthorities: dto.issuing_authorities ?? [],
    locator: adaptLocator(dto.locator),
    excerpt: dto.excerpt,
    jurisdictionScope: normalizeJurisdictionScope(dto.jurisdiction_scope),
    publicationDate: dto.publication_date,
    effectiveFrom: dto.effective_from,
    effectiveTo: dto.effective_to,
    policyStatus: dto.policy_status,
    applicability: adaptApplicability(dto.applicability),
    retrievalScore: dto.retrieval_score,
    rerankScore: dto.rerank_score,
    sourceUrl: dto.source_url,
    sourceDocumentHash: dto.source_document_hash,
    evidenceSupportStatus: dto.evidence_support_status,
    requiresHumanReview: dto.requires_human_review,
  }
}

export function adaptPolicyEvidenceOutput(
  dto: PolicyEvidenceOutputDTO,
): PolicyEvidenceSearchViewModel {
  return {
    query: dto.query,
    hasSufficientEvidence: dto.has_sufficient_evidence,
    status: dto.status,
    topScore: dto.top_score,
    retrievalMode: dto.retrieval_mode,
    policyEvidence: (dto.policy_evidence ?? []).map(adaptEvidenceReference),
    hasApplicableEvidence: dto.has_applicable_evidence,
    applicabilitySummary: dto.applicability_summary ?? {},
  }
}
