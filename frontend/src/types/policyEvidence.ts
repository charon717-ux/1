// Policy-evidence contract (mirrors `app/schemas/policy_evidence.py`).
//
// DTO shapes are snake_case (raw backend payloads). Components must only
// consume the `*ViewModel` shapes produced by `src/adapters/policyEvidenceAdapter`.
//
// Reviewed against the live OpenAPI (scripts/check_frontend_api_contract.py +
// app/schemas/policy_evidence.py) during F2.4: the three applicability dimension
// fields are `ApplicabilityStatus` enums (NOT date strings), `policy_id` is
// nullable, and `jurisdiction_scope` is a structured `JurisdictionScope` object
// (never a bare string).

export type PolicyStatus =
  | 'unknown'
  | 'draft'
  | 'published'
  | 'effective'
  | 'amended'
  | 'superseded'
  | 'repealed'
  | 'expired'

export type LocatorType =
  | 'page'
  | 'section'
  | 'paragraph'
  | 'character_range'
  | 'file'
  | 'unavailable'

export type ApplicabilityStatus =
  | 'applicable'
  | 'not_applicable'
  | 'uncertain'
  | 'superseded'
  | 'expired'
  | 'repealed'
  | 'future_effective'
  | 'jurisdiction_mismatch'
  | 'missing_metadata'

export type EvidenceSupportStatus =
  | 'supported'
  | 'partially_supported'
  | 'unsupported'
  | 'contradictory'
  | 'unverifiable'
  | 'inapplicable'

// Directed relationship between two policy versions (PolicyVersionRelationType).
export type PolicyVersionRelationType =
  | 'supersedes'
  | 'superseded_by'
  | 'amends'
  | 'amended_by'
  | 'repeals'
  | 'repealed_by'
  | 'implements'
  | 'references'
  | 'unknown'

export type EvidenceReviewSeverity = 'info' | 'warning' | 'error'

// ---- DTOs (snake_case, raw backend payloads) ----

export interface JurisdictionScopeDTO {
  country_code: string | null
  province_codes: string[]
  city_codes: string[]
  district_codes: string[]
  named_regions: string[]
  organization_scope: string | null
  scope_description: string | null
  extraction_source: string | null
  confidence: number | null
  requires_human_review: boolean
}

export interface EvidenceLocatorDTO {
  locator_type: LocatorType
  page_start: number | null
  page_end: number | null
  section_title: string | null
  paragraph_start: number | null
  paragraph_end: number | null
  chunk_id: string | null
  character_start: number | null
  character_end: number | null
  source_document_hash: string | null
  parser_version: string | null
  locator_confidence: number | null
}

export interface PolicyApplicabilityDTO {
  status: ApplicabilityStatus
  // These three are ApplicabilityStatus enums (NOT date strings). The backend
  // returns a verdict per dimension.
  date_applicability: ApplicabilityStatus
  jurisdiction_applicability: ApplicabilityStatus
  version_applicability: ApplicabilityStatus
  reasons: string[]
  confidence: number | null
  requires_human_review: boolean
}

// A single evidence-review finding (mirrors EvidenceReviewFinding).
export interface EvidenceReviewFindingDTO {
  code: string
  severity: EvidenceReviewSeverity
  message: string
  evidence_id: string | null
}

// Aggregate policy-evidence review (mirrors EvidenceReviewResult).
export interface EvidenceReviewResultDTO {
  approved: boolean
  support_status: EvidenceSupportStatus | null
  // The real backend returns finding objects; the mock may send strings.
  findings: Array<EvidenceReviewFindingDTO | string>
  applicable_count: number
  uncertain_count: number
  rejected_count: number
  rejection_reasons: string[]
  requires_human_review: boolean
  // When true the model claim must be downgraded to an abstention because no
  // applicable + supported evidence exists.
  force_abstention: boolean
}

export interface EvidenceReferenceV2DTO {
  evidence_id: string
  document_id: string
  // Nullable: synthetic/search results may not resolve a logical policy id.
  policy_id: string | null
  version_id: string | null
  title: string
  document_number: string | null
  issuing_authorities: string[]
  locator: EvidenceLocatorDTO | null
  excerpt: string | null
  // Structured JurisdictionScope object (real backend); mock may send string.
  jurisdiction_scope: unknown | null
  publication_date: string | null
  effective_from: string | null
  effective_to: string | null
  policy_status: PolicyStatus | null
  applicability: PolicyApplicabilityDTO | null
  retrieval_score: number | null
  rerank_score: number | null
  source_url: string | null
  source_document_hash: string | null
  evidence_support_status: EvidenceSupportStatus | null
  requires_human_review: boolean
}

// Search request / response (mirrors `SearchPolicyEvidenceArgs` + `PolicyEvidenceOutput`).
export interface SearchPolicyEvidenceArgsDTO {
  query: string
  jurisdiction_id: string | null
  scenario_type: string | null
  effective_at: string | null
  top_k: number
  permission_tags: string[]
  allowed_classifications: string[]
  version_id: string | null
  exclude_statuses: string[]
}

export interface PolicyEvidenceOutputDTO {
  query: string
  evidence: unknown
  scores: Record<string, number> | null
  has_sufficient_evidence: boolean
  status: string // "found" | "insufficient" | "none"
  top_score: number | null
  retrieval_mode: string | null
  policy_evidence: EvidenceReferenceV2DTO[]
  has_applicable_evidence: boolean
  applicability_summary: Record<string, number>
}

// ---- ViewModels (camelCase) ----

export interface JurisdictionScopeViewModel {
  countryCode: string | null
  provinceCodes: string[]
  cityCodes: string[]
  districtCodes: string[]
  namedRegions: string[]
  organizationScope: string | null
  scopeDescription: string | null
  extractionSource: string | null
  confidence: number | null
  requiresHumanReview: boolean
}

export interface EvidenceLocatorViewModel {
  locatorType: LocatorType
  pageStart: number | null
  pageEnd: number | null
  sectionTitle: string | null
  paragraphStart: number | null
  paragraphEnd: number | null
  chunkId: string | null
  characterStart: number | null
  characterEnd: number | null
  sourceDocumentHash: string | null
  parserVersion: string | null
  locatorConfidence: number | null
}

export interface PolicyApplicabilityViewModel {
  status: ApplicabilityStatus
  dateApplicability: ApplicabilityStatus
  jurisdictionApplicability: ApplicabilityStatus
  versionApplicability: ApplicabilityStatus
  reasons: string[]
  confidence: number | null
  requiresHumanReview: boolean
}

export interface EvidenceReviewFindingViewModel {
  code: string
  severity: EvidenceReviewSeverity
  message: string
  evidenceId: string | null
}

export interface EvidenceReviewResultViewModel {
  approved: boolean
  supportStatus: EvidenceSupportStatus | null
  findings: EvidenceReviewFindingViewModel[]
  applicableCount: number
  uncertainCount: number
  rejectedCount: number
  rejectionReasons: string[]
  requiresHumanReview: boolean
  forceAbstention: boolean
}

export interface EvidenceReferenceViewModel {
  evidenceId: string
  documentId: string
  policyId: string | null
  versionId: string | null
  title: string
  documentNumber: string | null
  issuingAuthorities: string[]
  locator: EvidenceLocatorViewModel | null
  excerpt: string | null
  jurisdictionScope: JurisdictionScopeViewModel | null
  publicationDate: string | null
  effectiveFrom: string | null
  effectiveTo: string | null
  policyStatus: PolicyStatus | null
  applicability: PolicyApplicabilityViewModel | null
  retrievalScore: number | null
  rerankScore: number | null
  sourceUrl: string | null
  sourceDocumentHash: string | null
  evidenceSupportStatus: EvidenceSupportStatus | null
  requiresHumanReview: boolean
  // Findings from the analysis-level review filtered to this evidence id.
  reviewFindings: EvidenceReviewFindingViewModel[]
  // Aggregate policy-evidence review result (analysis-level), when available.
  reviewResult: EvidenceReviewResultViewModel | null
}

// Spec-canonical alias for the per-evidence ViewModel (F2.4).
export type PolicyEvidenceViewModel = EvidenceReferenceViewModel

// Grouped policy evidence for the layered display:
// logical policy identity -> version -> evidence references.
export interface PolicyEvidenceGroupViewModel {
  policyId: string
  documentId: string | null
  title: string
  documentNumber: string | null
  issuingAuthorities: string[]
  versions: Array<{
    versionId: string | null
    versionLabel: string | null
    evidence: EvidenceReferenceViewModel[]
  }>
}

export interface PolicyEvidenceSearchViewModel {
  query: string
  hasSufficientEvidence: boolean
  status: string
  topScore: number | null
  retrievalMode: string | null
  policyEvidence: EvidenceReferenceViewModel[]
  hasApplicableEvidence: boolean
  applicabilitySummary: Record<string, number>
}
