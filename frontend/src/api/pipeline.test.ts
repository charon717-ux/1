import { afterEach, describe, expect, it, vi } from 'vitest'

import { buildMockAnalysisResponse } from './mock/hybridAnalysisMock'
import { runPipeline } from './pipeline'

function pipelineDTO() {
  return {
    pipeline_id: 'pip-abc123',
    created_at: '2026-08-08T00:00:00Z',
    requirements: ['需求一', '需求二'],
    draft_ids: ['d1', 'd2'],
    sessions: [
      {
        session_id: 's1',
        status: 'completed',
        draft: {
          id: 'd1',
          title: { value: '河道巡查' },
          department_alias: { value: '水务部门' },
          jurisdiction_id: { value: 'A区' },
          scenario_type: { value: 'urban_governance_inspection' },
          missing_information: ['business_problem'],
        },
      },
      {
        session_id: 's2',
        status: 'completed',
        draft: {
          id: 'd2',
          title: { value: '空气巡查' },
          department_alias: { value: '生态环境部门' },
          jurisdiction_id: { value: 'B区' },
          scenario_type: { value: 'urban_governance_inspection' },
          missing_information: [],
        },
      },
    ],
    analysis: buildMockAnalysisResponse({ requirementIds: ['d1', 'd2'] }),
    notes: [],
  }
}

describe('runPipeline', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('posts to /api/pipeline/run and adapts sessions + analysis', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(pipelineDTO()), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await runPipeline({
      requirements: ['需求一', '需求二'],
      enableSemanticAnalysis: false,
      enablePolicyEvidence: true,
      requireHumanConfirmation: true,
    })

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/pipeline/run')
    expect(init.method).toBe('POST')
    const body = JSON.parse(init.body as string)
    expect(body.requirements).toEqual(['需求一', '需求二'])
    expect(body.enable_policy_evidence).toBe(true)
    expect(body.enable_semantic_analysis).toBe(false)
    expect(body.require_human_confirmation).toBe(true)

    expect(result.pipelineId).toBe('pip-abc123')
    expect(result.draftIds).toEqual(['d1', 'd2'])
    expect(result.requirements).toEqual(['需求一', '需求二'])
    expect(result.sessions).toHaveLength(2)
    expect(result.sessions[0].draft.title).toBe('河道巡查')
    expect(result.sessions[0].draft.departmentAlias).toBe('水务部门')
    expect(result.sessions[0].draft.jurisdictionId).toBe('A区')
    expect(result.sessions[0].draft.missingInformation).toEqual(['business_problem'])
    expect(result.analysis.analysisId).toBe('ANL-MOCK-2026-0731')
    expect(result.notes).toEqual([])
  })

  it('falls back to placeholders for unknown or missing traceable values', async () => {
    const dto = pipelineDTO()
    dto.sessions[0].draft.title = { value: 'unknown' } as never
    dto.sessions[0].draft.department_alias = null as never
    dto.sessions[0].draft.missing_information = null as never
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(dto), { status: 200 })))

    const result = await runPipeline({
      requirements: ['x'],
      enableSemanticAnalysis: false,
      enablePolicyEvidence: false,
      requireHumanConfirmation: true,
    })
    expect(result.sessions[0].draft.title).toBe('未命名需求')
    expect(result.sessions[0].draft.departmentAlias).toBe('部门未提取')
    expect(result.sessions[0].draft.missingInformation).toEqual([])
  })

  it('throws on a non-OK response', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(
          new Response(JSON.stringify({ error: { code: 'X', message: 'boom' } }), { status: 500 }),
        ),
    )
    await expect(
      runPipeline({
        requirements: ['x'],
        enableSemanticAnalysis: false,
        enablePolicyEvidence: false,
        requireHumanConfirmation: true,
      }),
    ).rejects.toThrow('boom')
  })

  it('fails closed on contract drift in the embedded analysis', async () => {
    const dto = pipelineDTO()
    dto.analysis = { ...dto.analysis, final_status: 'made_up_status' } as never
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(dto), { status: 200 })))
    await expect(
      runPipeline({
        requirements: ['x'],
        enableSemanticAnalysis: false,
        enablePolicyEvidence: false,
        requireHumanConfirmation: true,
      }),
    ).rejects.toThrow('final_status')
  })
})
