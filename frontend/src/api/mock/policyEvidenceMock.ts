// Mock fixtures for the Phase 4A policy-version and applicability endpoints.
// Used only when VITE_API_MODE === 'mock'. Shaped exactly like the backend
// DTOs so the adapters are exercised identically to the real path.

import type {
  PolicyApplicabilityRequestDTO,
  PolicyApplicabilityDTO,
} from '../../types/policyApplicability'
import type {
  PolicyDocumentDTO,
  PolicyVersionDTO,
  PolicyWithVersionsDTO,
} from '../../types/policyVersions'
import type { ApplicabilityStatus, PolicyStatus } from '../../types/policyEvidence'

const URSAR_DOCUMENT: PolicyDocumentDTO = {
  policy_id: 'POL-CAAC-URSAR',
  policy_family_id: 'FAM-CAAC-URSAR',
  title: '民用无人驾驶航空器运行安全管理规则',
  normalized_title: '民用无人驾驶航空器运行安全管理规则',
  document_number: 'CCAR-92',
  knowledge_document_id: null,
  issuing_authorities: ['中国民用航空局'],
  policy_level: '部门规章',
  jurisdiction_scope: {
    country_code: 'CN',
    province_codes: [],
    city_codes: [],
    district_codes: [],
    named_regions: ['全国'],
    organization_scope: null,
    scope_description: null,
    extraction_source: 'deterministic',
    confidence: 0.9,
    requires_human_review: false,
  },
  source_url: null,
  source_type: null,
  original_file_name: 'CCAR-92.pdf',
  media_type: 'application/pdf',
  created_at: '2024-01-01T00:00:00Z',
  updated_at: '2024-01-01T00:00:00Z',
}

const URSAR_2018: PolicyVersionDTO = {
  version_id: 'VER-URSAR-2018',
  policy_id: 'POL-CAAC-URSAR',
  version_label: '2018年版',
  document_number: 'CCAR-92',
  publication_date: '2018-03-01',
  effective_from: '2018-03-01',
  effective_to: '2024-01-01',
  status: 'superseded',
  status_as_of: '2024-01-01',
  issuing_authorities: ['中国民用航空局'],
  jurisdiction_scope: {
    country_code: 'CN',
    province_codes: [],
    city_codes: [],
    district_codes: [],
    named_regions: ['全国'],
    organization_scope: null,
    scope_description: null,
    extraction_source: 'deterministic',
    confidence: 0.9,
    requires_human_review: false,
  },
  source_document_hash: null,
  parser_version: '1.0.0',
  extraction_method: 'deterministic',
  metadata_confidence: 0.9,
  requires_human_review: false,
  review_status: 'human_confirmed',
  supersedes_version_ids: [],
  superseded_by_version_ids: ['VER-URSAR-2024'],
  amends_version_ids: [],
  amended_by_version_ids: [],
  repeals_version_ids: [],
  repealed_by_version_ids: [],
  references_version_ids: [],
}

const URSAR_2024: PolicyVersionDTO = {
  version_id: 'VER-URSAR-2024',
  policy_id: 'POL-CAAC-URSAR',
  version_label: '2024年版',
  document_number: 'CCAR-92',
  publication_date: '2024-01-01',
  effective_from: '2024-01-01',
  effective_to: null,
  status: 'effective',
  status_as_of: '2024-01-01',
  issuing_authorities: ['中国民用航空局'],
  jurisdiction_scope: {
    country_code: 'CN',
    province_codes: [],
    city_codes: [],
    district_codes: [],
    named_regions: ['全国'],
    organization_scope: null,
    scope_description: null,
    extraction_source: 'deterministic',
    confidence: 0.9,
    requires_human_review: false,
  },
  source_document_hash: null,
  parser_version: '1.0.0',
  extraction_method: 'deterministic',
  metadata_confidence: 0.95,
  requires_human_review: false,
  review_status: 'human_confirmed',
  supersedes_version_ids: ['VER-URSAR-2018'],
  superseded_by_version_ids: [],
  amends_version_ids: [],
  amended_by_version_ids: [],
  repeals_version_ids: [],
  repealed_by_version_ids: [],
  references_version_ids: [],
}

// A second policy family with a repealed version to exercise that status.
const PROVINCIAL_DOCUMENT: PolicyDocumentDTO = {
  policy_id: 'POL-PROV-LOWALT-2020',
  policy_family_id: 'FAM-PROV-LOWALT',
  title: '某省低空空域管理试行办法',
  normalized_title: null,
  document_number: '省政发〔2020〕12号',
  knowledge_document_id: null,
  issuing_authorities: ['某省人民政府'],
  policy_level: '地方规章',
  jurisdiction_scope: {
    country_code: 'CN',
    province_codes: ['31'],
    city_codes: [],
    district_codes: [],
    named_regions: [],
    organization_scope: null,
    scope_description: null,
    extraction_source: 'deterministic',
    confidence: 0.85,
    requires_human_review: false,
  },
  source_url: null,
  source_type: null,
  original_file_name: 'prov-lowalt-2020.pdf',
  media_type: 'application/pdf',
  created_at: '2020-06-01T00:00:00Z',
  updated_at: '2023-06-01T00:00:00Z',
}

const PROVINCIAL_REPEALED: PolicyVersionDTO = {
  version_id: 'VER-PROV-2020',
  policy_id: 'POL-PROV-LOWALT-2020',
  version_label: '2020年试行版',
  document_number: '省政发〔2020〕12号',
  publication_date: '2020-06-01',
  effective_from: '2020-06-01',
  effective_to: '2023-06-01',
  status: 'repealed',
  status_as_of: '2023-06-01',
  issuing_authorities: ['某省人民政府'],
  jurisdiction_scope: {
    country_code: 'CN',
    province_codes: ['31'],
    city_codes: [],
    district_codes: [],
    named_regions: [],
    organization_scope: null,
    scope_description: null,
    extraction_source: 'deterministic',
    confidence: 0.85,
    requires_human_review: false,
  },
  source_document_hash: null,
  parser_version: '1.0.0',
  extraction_method: 'deterministic',
  metadata_confidence: 0.85,
  requires_human_review: true,
  review_status: 'needs_review',
  supersedes_version_ids: [],
  superseded_by_version_ids: [],
  amends_version_ids: [],
  amended_by_version_ids: [],
  repeals_version_ids: [],
  repealed_by_version_ids: [],
  references_version_ids: [],
}

const POLICIES: Record<string, PolicyWithVersionsDTO> = {
  'POL-CAAC-URSAR': { policy: URSAR_DOCUMENT, versions: [URSAR_2024, URSAR_2018] },
  'POL-PROV-LOWALT-2020': { policy: PROVINCIAL_DOCUMENT, versions: [PROVINCIAL_REPEALED] },
}

function dateCompare(a: string, b: string): number {
  return a.localeCompare(b)
}

// Deterministic mock of the backend's applicability verdict.
export function buildMockApplicability(
  versionId: string,
  args: PolicyApplicabilityRequestDTO,
): PolicyApplicabilityDTO {
  const version =
    URSAR_2018.version_id === versionId
      ? URSAR_2018
      : URSAR_2024.version_id === versionId
        ? URSAR_2024
        : PROVINCIAL_REPEALED.version_id === versionId
          ? PROVINCIAL_REPEALED
          : null

  const reasons: string[] = []
  let versionApplicability: ApplicabilityStatus = 'applicable'
  let dateApplicability: ApplicabilityStatus = 'applicable'
  let jurisdictionApplicability: ApplicabilityStatus = 'applicable'
  let status: ApplicabilityStatus = 'applicable'
  let requiresHumanReview = false

  if (!version) {
    status = 'missing_metadata'
    versionApplicability = 'missing_metadata'
    dateApplicability = 'missing_metadata'
    jurisdictionApplicability = 'missing_metadata'
    reasons.push('未找到该版本，无法判定适用性')
    requiresHumanReview = true
  } else {
    const status_ = version.status as PolicyStatus
    if (status_ === 'superseded') {
      versionApplicability = 'superseded'
      status = 'superseded'
      reasons.push('该版本已被新版本替代，不推荐作为现行依据')
    } else if (status_ === 'repealed') {
      versionApplicability = 'repealed'
      status = 'repealed'
      reasons.push('该版本已被废止')
    } else if (status_ === 'expired') {
      versionApplicability = 'expired'
      status = 'expired'
      reasons.push('该版本已过期')
    }

    const from = version.effective_from
    const to = version.effective_to
    if (from && dateCompare(args.query_date, from) < 0) {
      dateApplicability = 'future_effective'
      status = 'future_effective'
      reasons.push(`查询日期早于生效日期 ${from}`)
    } else if (to && dateCompare(args.query_date, to) > 0) {
      dateApplicability = 'expired'
      status = 'expired'
      reasons.push(`查询日期晚于失效日期 ${to}`)
    } else {
      reasons.push('查询日期处于版本有效期内')
    }

    // Mock jurisdiction: only 'CN'/'national'/province '31' considered in scope.
    const scope = version.jurisdiction_scope as {
      country_code: string | null
      province_codes: string[]
      named_regions: string[]
    } | null
    const inScope =
      scope != null &&
      (scope.country_code === 'CN' ||
        scope.province_codes.includes(args.jurisdiction_id) ||
        scope.named_regions.includes(args.jurisdiction_id))
    if (!inScope) {
      jurisdictionApplicability = 'jurisdiction_mismatch'
      status = 'jurisdiction_mismatch'
      reasons.push(`查询地区 ${args.jurisdiction_id} 不在该版本适用范围内`)
    } else {
      reasons.push('查询地区在该版本适用范围内')
    }

    if (version.requires_human_review) {
      requiresHumanReview = true
      if (status === 'applicable') status = 'uncertain'
    }
  }

  return {
    status,
    date_applicability: dateApplicability,
    jurisdiction_applicability: jurisdictionApplicability,
    version_applicability: versionApplicability,
    reasons,
    confidence: 0.8,
    requires_human_review: requiresHumanReview,
  }
}

export function buildMockPolicyVersions(policyId: string) {
  const found = POLICIES[policyId]
  if (found) return found
  // Unknown policy: synthesize a single effective version so the UI can render.
  const synthetic: PolicyWithVersionsDTO = {
    policy: {
      ...URSAR_DOCUMENT,
      policy_id: policyId,
      policy_family_id: policyId,
      title: `政策 ${policyId}`,
      document_number: null,
    },
    versions: [
      {
        ...URSAR_2024,
        version_id: `${policyId}-v1`,
        policy_id: policyId,
      },
    ],
  }
  return synthetic
}

export function buildMockPolicyVersion(versionId: string): PolicyVersionDTO | null {
  for (const p of Object.values(POLICIES)) {
    const v = p.versions.find((x) => x.version_id === versionId)
    if (v) return v
  }
  return null
}
