// Policy-evidence contract (mirrors `app/schemas/policy_evidence.py`).
//
// DTO shapes are snake_case (raw backend payloads). Components must only
// consume the `*ViewModel` shapes produced by `src/adapters/policyEvidenceAdapter`.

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

// ---- DTOs (snake_case) ----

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
  date_applicability: string | null
  jurisdiction_applicability: string | null
  version_applicability: string | null
  reasons: string[]
  confidence: number | null
  requires_human_review: boolean
}

export interface EvidenceReferenceV2DTO {
  evidence_id: string
  document_id: string
  policy_id: string
  version_id: string | null
  title: string
  document_number: string | null
  issuing_authorities: string[]
  locator: EvidenceLocatorDTO | null
  excerpt: string | null
  // Real backend returns a `JurisdictionScope` OBJECT; the mock returns a plain
  // string. The adapter normalizes both into the `string | null` ViewModel.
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
  dateApplicability: string | null
  jurisdictionApplicability: string | null
  versionApplicability: string | null
  reasons: string[]
  confidence: number | null
  requiresHumanReview: boolean
}

export interface EvidenceReferenceViewModel {
  evidenceId: string
  documentId: string
  policyId: string
  versionId: string | null
  title: string
  documentNumber: string | null
  issuingAuthorities: string[]
  locator: EvidenceLocatorViewModel | null
  excerpt: string | null
  jurisdictionScope: string | null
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
