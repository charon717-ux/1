import type {
  EvidenceLocatorDTO,
  EvidenceLocatorViewModel,
  EvidenceReferenceV2DTO,
  EvidenceReferenceViewModel,
  EvidenceReviewFindingDTO,
  EvidenceReviewFindingViewModel,
  EvidenceReviewResultDTO,
  EvidenceReviewResultViewModel,
  JurisdictionScopeDTO,
  JurisdictionScopeViewModel,
  PolicyApplicabilityDTO,
  PolicyApplicabilityViewModel,
  PolicyEvidenceOutputDTO,
  PolicyEvidenceSearchViewModel,
  PolicyVersionRelationType,
} from '../types/policyEvidence'
import type {
  PolicyDocumentDTO,
  PolicyDocumentViewModel,
  PolicyVersionDTO,
  PolicyVersionRelationDTO,
  PolicyVersionRelationViewModel,
  PolicyVersionViewModel,
  PolicyWithVersionsDTO,
} from '../types/policyVersions'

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

// Real backend returns a `JurisdictionScope` OBJECT; the mock may still send a
// bare string. Normalize both into the structured `JurisdictionScopeViewModel`.
// A bare string is treated as an unknown scope (requires human review) because
// it carries no administrative-division codes we can reason about.
export function adaptJurisdictionScope(scope: unknown): JurisdictionScopeViewModel | null {
  if (scope === null || scope === undefined) return null
  if (typeof scope === 'string') {
    return {
      countryCode: null,
      provinceCodes: [],
      cityCodes: [],
      districtCodes: [],
      namedRegions: [],
      organizationScope: null,
      scopeDescription: scope,
      extractionSource: null,
      confidence: null,
      requiresHumanReview: true,
    }
  }
  if (typeof scope === 'object') {
    const s = scope as JurisdictionScopeDTO
    return {
      countryCode: s.country_code ?? null,
      provinceCodes: s.province_codes ?? [],
      cityCodes: s.city_codes ?? [],
      districtCodes: s.district_codes ?? [],
      namedRegions: s.named_regions ?? [],
      organizationScope: s.organization_scope ?? null,
      scopeDescription: s.scope_description ?? null,
      extractionSource: s.extraction_source ?? null,
      confidence: s.confidence ?? null,
      requiresHumanReview: s.requires_human_review ?? false,
    }
  }
  return null
}

// Compact single-line label for cards/badges. Never claims a region the data
// does not support; falls back to the description or an explicit unknown.
export function jurisdictionLabel(vm: JurisdictionScopeViewModel | null): string | null {
  if (!vm) return null
  const parts: string[] = []
  if (vm.countryCode) parts.push(vm.countryCode)
  if (vm.provinceCodes.length) parts.push(vm.provinceCodes.join('/'))
  if (vm.cityCodes.length) parts.push(vm.cityCodes.join('/'))
  if (vm.districtCodes.length) parts.push(vm.districtCodes.join('/'))
  if (vm.namedRegions.length) parts.push(vm.namedRegions.join('/'))
  if (vm.organizationScope) parts.push(vm.organizationScope)
  if (parts.length === 0 && vm.scopeDescription) return vm.scopeDescription
  return parts.length ? parts.join(' ') : null
}

// Adapt a single review finding, tolerating the mock's string form.
export function adaptReviewFinding(
  finding: EvidenceReviewFindingDTO | string,
): EvidenceReviewFindingViewModel {
  if (typeof finding === 'string') {
    return { code: 'note', severity: 'info', message: finding, evidenceId: null }
  }
  return {
    code: finding.code,
    severity: finding.severity ?? 'info',
    message: finding.message ?? '',
    evidenceId: finding.evidence_id ?? null,
  }
}

export function adaptReviewFindings(
  findings: Array<EvidenceReviewFindingDTO | string> | null | undefined,
): EvidenceReviewFindingViewModel[] {
  if (!Array.isArray(findings)) return []
  return findings.map(adaptReviewFinding)
}

export function adaptReviewResult(
  dto: EvidenceReviewResultDTO | null,
): EvidenceReviewResultViewModel | null {
  if (!dto) return null
  return {
    approved: dto.approved,
    supportStatus: dto.support_status,
    findings: adaptReviewFindings(dto.findings),
    applicableCount: dto.applicable_count,
    uncertainCount: dto.uncertain_count,
    rejectedCount: dto.rejected_count,
    rejectionReasons: dto.rejection_reasons ?? [],
    requiresHumanReview: dto.requires_human_review,
    forceAbstention: dto.force_abstention,
  }
}

export function adaptEvidenceReference(
  dto: EvidenceReferenceV2DTO,
  opts: {
    reviewFindings?: EvidenceReviewFindingViewModel[]
    reviewResult?: EvidenceReviewResultViewModel | null
  } = {},
): EvidenceReferenceViewModel {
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
    jurisdictionScope: adaptJurisdictionScope(dto.jurisdiction_scope),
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
    reviewFindings: opts.reviewFindings ?? [],
    reviewResult: opts.reviewResult ?? null,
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
    policyEvidence: (dto.policy_evidence ?? []).map((e) => adaptEvidenceReference(e)),
    hasApplicableEvidence: dto.has_applicable_evidence,
    applicabilitySummary: dto.applicability_summary ?? {},
  }
}

// ---- Policy versions / relations (Phase 4A endpoints) ----

export function adaptPolicyDocument(dto: PolicyDocumentDTO): PolicyDocumentViewModel {
  return {
    policyId: dto.policy_id,
    policyFamilyId: dto.policy_family_id,
    title: dto.title,
    normalizedTitle: dto.normalized_title ?? null,
    documentNumber: dto.document_number ?? null,
    issuingAuthorities: dto.issuing_authorities ?? [],
    policyLevel: dto.policy_level ?? null,
    jurisdictionScope: adaptJurisdictionScope(dto.jurisdiction_scope),
    sourceUrl: dto.source_url ?? null,
    sourceType: dto.source_type ?? null,
    originalFileName: dto.original_file_name ?? null,
  }
}

export function adaptPolicyVersion(dto: PolicyVersionDTO): PolicyVersionViewModel {
  return {
    versionId: dto.version_id,
    policyId: dto.policy_id,
    versionLabel: dto.version_label,
    documentNumber: dto.document_number ?? null,
    publicationDate: dto.publication_date ?? null,
    effectiveFrom: dto.effective_from ?? null,
    effectiveTo: dto.effective_to ?? null,
    status: dto.status,
    statusAsOf: dto.status_as_of ?? null,
    issuingAuthorities: dto.issuing_authorities ?? [],
    jurisdictionScope: adaptJurisdictionScope(dto.jurisdiction_scope),
    metadataConfidence: dto.metadata_confidence ?? 0,
    requiresHumanReview: dto.requires_human_review,
    reviewStatus: dto.review_status,
    relations: [
      ...adaptPolicyVersionRelations(dto),
      ...(dto.candidate_relations ?? []).map(adaptPolicyVersionRelation),
    ],
    supersedesVersionIds: dto.supersedes_version_ids ?? [],
    supersededByVersionIds: dto.superseded_by_version_ids ?? [],
    amendsVersionIds: dto.amends_version_ids ?? [],
    amendedByVersionIds: dto.amended_by_version_ids ?? [],
    repealsVersionIds: dto.repeals_version_ids ?? [],
    repealedByVersionIds: dto.repealed_by_version_ids ?? [],
    referencesVersionIds: dto.references_version_ids ?? [],
  }
}

// Flatten the explicit *_version_ids lists into typed relation entries. The
// backend stores relations as parallel id lists; we surface them as a uniform
// list for the UI, preserving `candidate` as unknown (never auto-resolved).
export function adaptPolicyVersionRelations(
  dto: PolicyVersionDTO,
): PolicyVersionRelationViewModel[] {
  const out: PolicyVersionRelationViewModel[] = []
  const push = (type: PolicyVersionRelationType, targetId: string) =>
    out.push({
      relationId: `${dto.version_id}:${type}:${targetId}`,
      sourceVersionId: dto.version_id,
      targetVersionId: targetId,
      relationType: type,
      evidenceReference: null,
      confidence: 1,
      confirmedByHuman: false,
      isCandidate: false,
    })
  for (const id of dto.supersedes_version_ids ?? []) push('supersedes', id)
  for (const id of dto.superseded_by_version_ids ?? []) push('superseded_by', id)
  for (const id of dto.amends_version_ids ?? []) push('amends', id)
  for (const id of dto.amended_by_version_ids ?? []) push('amended_by', id)
  for (const id of dto.repeals_version_ids ?? []) push('repeals', id)
  for (const id of dto.repealed_by_version_ids ?? []) push('repealed_by', id)
  for (const id of dto.references_version_ids ?? []) push('references', id)
  return out
}

export function adaptPolicyVersionRelation(
  dto: PolicyVersionRelationDTO,
): PolicyVersionRelationViewModel {
  return {
    relationId: dto.relation_id,
    sourceVersionId: dto.source_version_id,
    targetVersionId: dto.target_version_id,
    relationType: dto.relation_type,
    evidenceReference: dto.evidence_reference ?? null,
    confidence: dto.confidence,
    confirmedByHuman: dto.confirmed_by_human,
    isCandidate: dto.is_candidate,
  }
}

export function adaptPolicyWithVersions(
  dto: PolicyWithVersionsDTO,
): { policy: PolicyDocumentViewModel; versions: PolicyVersionViewModel[] } {
  return {
    policy: adaptPolicyDocument(dto.policy),
    versions: (dto.versions ?? []).map(adaptPolicyVersion),
  }
}
