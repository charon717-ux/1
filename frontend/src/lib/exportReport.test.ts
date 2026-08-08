import { afterEach, describe, expect, it, vi } from 'vitest'

import type { AnalysisViewModel } from '../types/analysis'
import type { EvidenceReferenceViewModel } from '../types/policyEvidence'
import {
  buildReportPayload,
  downloadReport,
  locatorText,
} from './exportReport'

const evidence = {
  evidenceId: 'ev-1',
  title: '济南市促进低空经济高质量发展若干规定',
  documentNumber: '济南市人民政府令第302号',
  excerpt: '飞行活动应当依法申报。',
  sourceUrl: 'https://example.com/policy',
  effectiveFrom: '2026-03-01',
  policyStatus: 'effective',
  applicability: { status: 'applicable', reasons: ['济南市行政区域'] },
  locator: { locatorType: 'page', pageStart: 3, pageEnd: 4 },
  requiresHumanReview: false,
} as unknown as EvidenceReferenceViewModel

function minimalAnalysis(): AnalysisViewModel {
  return {
    analysisId: 'a1b2c3d4e5f6',
    analyzedAt: '2026-08-08T12:00:00Z',
    finalStatus: 'completed',
    requirementIds: ['r1', 'r2'],
    notes: ['确定性规则命中 1 条冲突。'],
    engineVersions: { deterministic_rules: '2.0.0' },
    relations: [
      {
        relationId: 'rel-1',
        relationType: 'spatial_conflict',
        requirementIds: ['r1', 'r2'],
        conflictingFields: null,
        explanation: '两任务作业空域重叠。',
        severity: 'high',
        confidence: 0.95,
        judgmentSource: 'rule',
        ruleId: 'r1',
        evidenceValues: ['A区河道段'],
        requiresHumanReview: false,
      },
    ],
    issues: [
      {
        issueId: 'i-1',
        relationType: 'information_gap',
        requirementId: 'r1',
        affectedFields: null,
        explanation: '缺少作业坐标。',
        severity: 'medium',
        confidence: null,
        judgmentSource: 'rule',
        ruleId: null,
        evidenceValues: null,
        requiresHumanReview: false,
      },
    ],
    coordinationSuggestions: [
      {
        suggestionId: null,
        suggestionType: 'supplement_information',
        relatedRelationIds: ['rel-1'],
        suggestedAction: '补充作业坐标与起降点。',
        responsibleParties: ['水务部门'],
        evidenceRefs: [],
        requiresHumanConfirmation: true,
        generationSource: 'rule',
      },
    ],
    semanticDecisions: [
      {
        leftRequirementId: 'r1',
        rightRequirementId: 'r2',
        relationType: 'spatial_conflict',
        explanation: 'x',
        conflictingFields: null,
        confidence: 0.95,
        evidenceRefs: [],
        evidenceSufficient: true,
        policyEvidenceRefs: [evidence],
        abstained: false,
        abstentionReason: null,
        requiresHumanReview: false,
        coordinationSuggestions: [],
        modelName: null,
        promptVersion: null,
      },
    ],
    evidenceReview: {
      applicableCount: 1,
      uncertainCount: 0,
      rejectedCount: 0,
    },
    requirementCount: 2,
    errorCode: null,
    requiresHumanConfirmation: false,
    semanticAnalysisEnabled: false,
    revisionCount: 0,
    dependency: { nodeIds: [], edges: [], topologicalOrder: null, cycles: null, unorderedReason: null },
    nodeTraces: [],
    usage: {
      workflowStepsUsed: 4,
      llmCallsUsed: 0,
      toolCallsUsed: 0,
      promptTokens: null,
      completionTokens: null,
      totalTokens: null,
      latencyMs: 1200,
      estimatedCost: null,
      costCurrency: null,
      costIsEstimate: false,
    },
  } as unknown as AnalysisViewModel
}

describe('buildReportPayload', () => {
  it('maps the analysis result to the backend report schema', () => {
    const payload = buildReportPayload(minimalAnalysis())
    expect(payload.analysis_id).toBe('a1b2c3d4e5f6')
    expect(payload.final_status).toBe('completed')
    expect(payload.requirement_ids).toEqual(['r1', 'r2'])
    expect(payload.relations[0].relation_type).toBe('spatial_conflict')
    expect(payload.relations[0].requirement_ids).toEqual(['r1', 'r2'])
    expect(payload.issues[0].requirement_id).toBe('r1')
    expect(payload.coordination_suggestions[0].suggested_action).toContain('补充作业坐标')
  })

  it('flattens policy evidence refs from all semantic decisions', () => {
    const payload = buildReportPayload(minimalAnalysis())
    expect(payload.policy_evidence).toHaveLength(1)
    const item = payload.policy_evidence[0]
    expect(item.evidence_id).toBe('ev-1')
    expect(item.title).toBe('济南市促进低空经济高质量发展若干规定')
    expect(item.applicability_status).toBe('applicable')
    expect(item.applicability_reasons).toEqual(['济南市行政区域'])
    expect(item.locator).toBe('第3-4页')
  })

  it('carries the evidence-review counts', () => {
    const payload = buildReportPayload(minimalAnalysis())
    expect(payload.evidence_review).toEqual({ applicable: 1, uncertain: 0, rejected: 0 })
  })
})

describe('locatorText', () => {
  it('renders a page range as 第N-M页', () => {
    expect(
      locatorText({ locatorType: 'page', pageStart: 3, pageEnd: 4 } as EvidenceReferenceViewModel['locator']),
    ).toBe('第3-4页')
  })

  it('renders a single page as 第N页', () => {
    expect(
      locatorText({ locatorType: 'page', pageStart: 2, pageEnd: 2 } as EvidenceReferenceViewModel['locator']),
    ).toBe('第2页')
  })

  it('falls back to section title when no page', () => {
    expect(
      locatorText({ locatorType: 'section', pageStart: null, pageEnd: null, sectionTitle: '适用范围' } as EvidenceReferenceViewModel['locator']),
    ).toBe('适用范围')
  })
})

describe('downloadReport', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('posts the payload and triggers a blob download', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(new Blob(['docx-bytes']), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const createUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock')
    const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    await downloadReport(minimalAnalysis(), 'docx')

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/reports/export?format=docx')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string).analysis_id).toBe('a1b2c3d4e5f6')
    expect(createUrl).toHaveBeenCalledOnce()
    expect(click).toHaveBeenCalledOnce()
    expect(revokeUrl).toHaveBeenCalledOnce()
  })

  it('throws on a non-OK response', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('err', { status: 500 })))
    await expect(downloadReport(minimalAnalysis(), 'xlsx')).rejects.toThrow('报告导出失败')
  })
})
