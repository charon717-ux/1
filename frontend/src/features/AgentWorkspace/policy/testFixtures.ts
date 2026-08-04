// Shared factories for F2.4 unit/component tests. Builds minimal-but-valid
// ViewModels and a session/run so components render without a live backend.
import type { AnalysisRun, AnalysisSession } from '../../../state/sessionTypes'
import type {
  EvidenceReferenceViewModel,
  JurisdictionScopeViewModel,
  PolicyApplicabilityViewModel,
  PolicyEvidenceGroupViewModel,
} from '../../../types/policyEvidence'
import type {
  PolicyDocumentViewModel,
  PolicyVersionRelationViewModel,
  PolicyVersionViewModel,
} from '../../../types/policyVersions'

export function makeJurisdiction(overrides: Partial<JurisdictionScopeViewModel> = {}): JurisdictionScopeViewModel {
  return {
    countryCode: 'CN',
    provinceCodes: [],
    cityCodes: [],
    districtCodes: [],
    namedRegions: ['全国'],
    organizationScope: null,
    scopeDescription: null,
    extractionSource: null,
    confidence: 0.9,
    requiresHumanReview: false,
    ...overrides,
  }
}

export function makeApplicability(overrides: Partial<PolicyApplicabilityViewModel> = {}): PolicyApplicabilityViewModel {
  return {
    status: 'applicable',
    dateApplicability: 'applicable',
    jurisdictionApplicability: 'applicable',
    versionApplicability: 'applicable',
    reasons: ['查询日期处于版本有效期内'],
    confidence: 1.0,
    requiresHumanReview: false,
    ...overrides,
  }
}

export function makeEvidence(overrides: Partial<EvidenceReferenceViewModel> = {}): EvidenceReferenceViewModel {
  return {
    evidenceId: 'EVID-1',
    documentId: 'DOC-1',
    policyId: 'POL-CAAC-URSAR',
    versionId: 'VER-URSAR-2024',
    title: '民用无人驾驶航空器运行安全管理规则',
    documentNumber: 'CCAR-92',
    issuingAuthorities: ['中国民用航空局'],
    locator: {
      locatorType: 'page',
      pageStart: 12,
      pageEnd: null,
      sectionTitle: null,
      paragraphStart: null,
      paragraphEnd: null,
      chunkId: null,
      characterStart: null,
      characterEnd: null,
      sourceDocumentHash: null,
      parserVersion: null,
      locatorConfidence: 0.9,
    },
    excerpt: '无人机操控员应当具备相应资质。',
    jurisdictionScope: makeJurisdiction(),
    publicationDate: '2024-01-01',
    effectiveFrom: '2024-01-01',
    effectiveTo: null,
    policyStatus: 'effective',
    applicability: makeApplicability(),
    retrievalScore: 0.9,
    rerankScore: 0.9,
    sourceUrl: null,
    sourceDocumentHash: null,
    evidenceSupportStatus: 'supported',
    requiresHumanReview: false,
    reviewFindings: [],
    reviewResult: null,
    ...overrides,
  }
}

export function makeRelation(overrides: Partial<PolicyVersionRelationViewModel> = {}): PolicyVersionRelationViewModel {
  return {
    relationId: 'REL-1',
    sourceVersionId: 'VER-URSAR-2024',
    targetVersionId: 'VER-URSAR-2018',
    relationType: 'supersedes',
    evidenceReference: 'EVID-REL',
    confidence: 0.9,
    confirmedByHuman: false,
    isCandidate: false,
    ...overrides,
  }
}

export function makeVersion(overrides: Partial<PolicyVersionViewModel> = {}): PolicyVersionViewModel {
  return {
    versionId: 'VER-URSAR-2024',
    policyId: 'POL-CAAC-URSAR',
    versionLabel: '2024年版',
    documentNumber: 'CCAR-92',
    publicationDate: '2024-01-01',
    effectiveFrom: '2024-01-01',
    effectiveTo: null,
    status: 'effective',
    statusAsOf: null,
    issuingAuthorities: ['中国民用航空局'],
    jurisdictionScope: makeJurisdiction(),
    metadataConfidence: 0.95,
    requiresHumanReview: false,
    reviewStatus: 'human_confirmed',
    relations: [makeRelation()],
    supersedesVersionIds: ['VER-URSAR-2018'],
    supersededByVersionIds: [],
    amendsVersionIds: [],
    amendedByVersionIds: [],
    repealsVersionIds: [],
    repealedByVersionIds: [],
    referencesVersionIds: [],
    ...overrides,
  }
}

export function makeDocument(overrides: Partial<PolicyDocumentViewModel> = {}): PolicyDocumentViewModel {
  return {
    policyId: 'POL-CAAC-URSAR',
    policyFamilyId: 'FAM-CAAC-URSAR',
    title: '民用无人驾驶航空器运行安全管理规则',
    normalizedTitle: null,
    documentNumber: 'CCAR-92',
    issuingAuthorities: ['中国民用航空局'],
    policyLevel: '部门规章',
    jurisdictionScope: makeJurisdiction(),
    sourceUrl: null,
    sourceType: null,
    originalFileName: null,
    ...overrides,
  }
}

export function makeRun(overrides: Partial<AnalysisRun> = {}): AnalysisRun {
  return {
    runId: 'RUN-1',
    status: 'completed',
    startedAt: '2024-01-01T00:00:00Z',
    finishedAt: '2024-01-01T00:00:01Z',
    errorCode: null,
    errorMessage: null,
    errorSnapshot: null,
    requestSnapshot: {
      requirementIds: [],
      enableSemanticAnalysis: false,
      enablePolicyEvidence: false,
      requireHumanConfirmation: false,
      maxLlmCalls: null,
      maxToolCalls: null,
      maxWorkflowSteps: null,
      includeInformationGaps: false,
    },
    retryOfRunId: null,
    retryAttempt: 0,
    cancellation: null,
    reviewRecordIds: [],
    userActionHistory: [],
    ...overrides,
  }
}

export function makeSession(overrides: Partial<AnalysisSession> = {}, run: AnalysisRun = makeRun()): AnalysisSession {
  return {
    schemaVersion: 2,
    sessionId: 'SESSION-1',
    title: '测试会话',
    createdAt: '2024-01-01T00:00:00Z',
    updatedAt: '2024-01-01T00:00:00Z',
    lastOpenedAt: '2024-01-01T00:00:00Z',
    dataSource: 'mock',
    messages: [],
    analysis: null,
    runs: [run],
    reviewRecords: [],
    userActionAuditRecords: [],
    ui: { activeTab: 'evidence' },
    ...overrides,
  }
}

export function makeGroup(overrides: Partial<PolicyEvidenceGroupViewModel> = {}): PolicyEvidenceGroupViewModel {
  return {
    policyId: 'POL-CAAC-URSAR',
    documentId: 'DOC-1',
    title: '民用无人驾驶航空器运行安全管理规则',
    documentNumber: 'CCAR-92',
    issuingAuthorities: ['中国民用航空局'],
    versions: [{ versionId: 'VER-URSAR-2024', versionLabel: '2024年版', evidence: [makeEvidence()] }],
    ...overrides,
  }
}
