// Policy document (logical identity) and version DTOs/ViewModels.
// Mirrors `app/schemas/policy_evidence.py` (PolicyDocument, PolicyVersion,
// PolicyVersionRelation, PolicyWithVersions).

import type {
  JurisdictionScopeViewModel,
  PolicyStatus,
  PolicyVersionRelationType,
} from './policyEvidence'

// ---- DTOs (snake_case, raw backend payloads) ----

export interface PolicyDocumentDTO {
  policy_id: string
  policy_family_id: string
  title: string
  normalized_title: string | null
  document_number: string | null
  knowledge_document_id: string | null
  issuing_authorities: string[]
  policy_level: string | null
  jurisdiction_scope: unknown | null
  source_url: string | null
  source_type: string | null
  original_file_name: string | null
  media_type: string | null
  created_at: string
  updated_at: string
}

export interface PolicyVersionDTO {
  version_id: string
  policy_id: string
  version_label: string
  document_number: string | null
  publication_date: string | null
  effective_from: string | null
  effective_to: string | null
  status: PolicyStatus
  status_as_of: string | null
  issuing_authorities: string[]
  jurisdiction_scope: unknown | null
  source_document_hash: string | null
  parser_version: string | null
  extraction_method: string
  metadata_confidence: number
  requires_human_review: boolean
  review_status: string
  supersedes_version_ids: string[]
  superseded_by_version_ids: string[]
  amends_version_ids: string[]
  amended_by_version_ids: string[]
  repeals_version_ids: string[]
  repealed_by_version_ids: string[]
  references_version_ids: string[]
  // Phase 4A: inferred candidate relations (flagged "待确认" in the UI).
  candidate_relations?: PolicyVersionRelationDTO[]
}

export interface PolicyVersionRelationDTO {
  relation_id: string
  source_version_id: string
  target_version_id: string
  relation_type: PolicyVersionRelationType
  evidence_reference: string | null
  extraction_method: string
  confidence: number
  confirmed_by_human: boolean
  is_candidate: boolean
  created_at: string
}

export interface PolicyWithVersionsDTO {
  policy: PolicyDocumentDTO
  versions: PolicyVersionDTO[]
}

// ---- ViewModels (camelCase) ----

export interface PolicyDocumentViewModel {
  policyId: string
  policyFamilyId: string
  title: string
  normalizedTitle: string | null
  documentNumber: string | null
  issuingAuthorities: string[]
  policyLevel: string | null
  jurisdictionScope: JurisdictionScopeViewModel | null
  sourceUrl: string | null
  sourceType: string | null
  originalFileName: string | null
}

export interface PolicyVersionRelationViewModel {
  relationId: string
  sourceVersionId: string
  targetVersionId: string
  relationType: PolicyVersionRelationType
  evidenceReference: string | null
  confidence: number
  confirmedByHuman: boolean
  isCandidate: boolean
}

export interface PolicyVersionViewModel {
  versionId: string
  policyId: string
  versionLabel: string
  documentNumber: string | null
  publicationDate: string | null
  effectiveFrom: string | null
  effectiveTo: string | null
  status: PolicyStatus
  statusAsOf: string | null
  issuingAuthorities: string[]
  jurisdictionScope: JurisdictionScopeViewModel | null
  metadataConfidence: number
  requiresHumanReview: boolean
  reviewStatus: string
  relations: PolicyVersionRelationViewModel[]
  supersedesVersionIds: string[]
  supersededByVersionIds: string[]
  amendedByVersionIds: string[]
  amendsVersionIds: string[]
  repealsVersionIds: string[]
  repealedByVersionIds: string[]
  referencesVersionIds: string[]
}

export interface PolicyWithVersionsViewModel {
  policy: PolicyDocumentViewModel
  versions: PolicyVersionViewModel[]
}
