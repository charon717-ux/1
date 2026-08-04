import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'

import { ContractMismatchError } from './errors'
import { validateAnalysisContract } from './contract'
import { adaptAnalysisResponse } from '../adapters/hybridAnalysisAdapter'
import { adaptAnalysisRequest } from '../adapters/hybridAnalysisAdapter'
import type { HybridConflictAnalysisResponseDTO } from '../types/analysis'
import { relationTypeLabel, finalStatusLabel } from '../types/analysis'

// A realistic REAL-backend-shaped payload (deterministic path, fake provider).
// evidence_values is an object, token counters are null, jurisdiction_scope is
// an object, evidence_review findings are objects.
function realShapedResponse(): HybridConflictAnalysisResponseDTO {
  return {
    analysis_id: 'hyb-test',
    analyzed_at: '2026-01-01T00:00:00Z',
    requirement_ids: ['00000000-0000-0000-0000-000000008001', '00000000-0000-0000-0000-000000008002'],
    requirement_count: 2,
    final_status: 'completed',
    error_code: null,
    requires_human_confirmation: true,
    semantic_analysis_enabled: false,
    deterministic_result: {},
    semantic_candidates: [],
    semantic_decisions: [
      {
        left_requirement_id: '00000000-0000-0000-0000-000000008001',
        right_requirement_id: '00000000-0000-0000-0000-000000008002',
        relation_type: 'semantic_duplicate',
        explanation: '两项需求语义重复',
        conflicting_fields: [],
        confidence: 0.8,
        evidence_refs: [
          {
            evidence_id: 'EVD-1',
            document_id: '00000000-0000-0000-0000-00000000aaaa',
            policy_id: 'POL-1',
            version_id: null,
            title: '示例政策',
            document_number: null,
            issuing_authorities: ['中国民用航空局'],
            locator: {
              locator_type: 'section',
              page_start: 1,
              page_end: 2,
              section_title: '第四章',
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
            // Real backend returns a JurisdictionScope OBJECT, not a string.
            jurisdiction_scope: {
              country_code: 'national',
              province_codes: ['31'],
              city_codes: [],
              district_codes: [],
              named_regions: [],
              organization_scope: null,
              scope_description: null,
            },
            publication_date: null,
            effective_from: null,
            effective_to: null,
            policy_status: 'effective',
            applicability: {
              status: 'applicable',
              date_applicability: null,
              jurisdiction_applicability: null,
              version_applicability: null,
              reasons: [],
              confidence: null,
              requires_human_review: false,
            },
            retrieval_score: null,
            rerank_score: null,
            source_url: null,
            source_document_hash: null,
            evidence_support_status: 'supported',
            requires_human_review: false,
          },
        ],
        evidence_sufficient: true,
        policy_evidence_refs: [],
        abstained: false,
        abstention_reason: null,
        requires_human_review: false,
        coordination_suggestions: [],
        model_name: 'fake',
        prompt_version: 'v1',
      },
    ],
    merged_relations: [
      {
        relation_id: 'rel-1',
        relation_type: 'duplicate',
        requirement_ids: ['00000000-0000-0000-0000-000000008001', '00000000-0000-0000-0000-000000008002'],
        conflicting_fields: ['action'],
        explanation: '重复需求',
        severity: 'medium',
        confidence: 0.95,
        judgment_source: 'rule',
        rule_id: 'DUPLICATE',
        // object evidence, not a string array
        evidence_values: { action: 'operate', object_name_left: '河道', normalized_areas: ['A区'] },
        requires_human_review: false,
      },
    ],
    issues: [
      {
        issue_id: 'iss-1',
        relation_type: 'information_gap',
        requirement_id: '00000000-0000-0000-0000-000000008001',
        affected_fields: ['time_window'],
        explanation: '缺少时间窗口',
        severity: 'low',
        confidence: 1,
        judgment_source: 'rule',
        rule_id: 'GAP',
        evidence_values: { has_window: false },
        requires_human_review: true,
      },
    ],
    dependency_graph: {
      node_ids: ['00000000-0000-0000-0000-000000008001', '00000000-0000-0000-0000-000000008002'],
      edges: [],
      topological_order: ['00000000-0000-0000-0000-000000008001', '00000000-0000-0000-0000-000000008002'],
      cycles: [],
      unordered_reason: null,
    },
    coordination_suggestions: [],
    evidence_review: {
      passed: true,
      // object findings, not strings
      findings: [{ code: 'NO_POLICY_CONFLICT', severity: 'info', message: '未发现政策冲突', evidence_id: null }],
      reviewed_at: '2026-01-01T00:00:00Z',
      policy_conflict_without_evidence: false,
      forbidden_claim_detected: false,
      injection_detected: false,
      requires_human_review: false,
      policy_evidence_review: {
        approved: true,
        support_status: 'supported',
        findings: [{ code: 'EVIDENCE_SUPPORTED', severity: 'info', message: '证据支持', evidence_id: 'ev-1' }],
        applicable_count: 1,
        uncertain_count: 0,
        rejected_count: 0,
        rejection_reasons: [],
        requires_human_review: false,
        force_abstention: false,
      },
    },
    node_traces: [
      {
        node_name: 'ingest_requirements',
        started_at: '2026-01-01T00:00:00Z',
        finished_at: '2026-01-01T00:00:01Z',
        latency_ms: 10,
        status: 'success',
        input_summary: '接收需求',
        output_summary: '需求已规范化',
        tool_records: [],
        llm_calls_delta: 0,
        tool_calls_delta: 0,
        error_code: null,
        retry_count: 0,
      },
    ],
    agent_trace: [],
    revision_count: 0,
    usage: {
      workflow_steps_used: 4,
      llm_calls_used: 0,
      tool_calls_used: 3,
      prompt_tokens: null,
      completion_tokens: null,
      total_tokens: null,
      latency_ms: 31,
      estimated_cost: null,
      cost_currency: null,
      cost_is_estimate: false,
    },
    engine_versions: {},
    prompt_version: null,
    notes: [],
  }
}

describe('validateAnalysisContract', () => {
  it('accepts a well-formed real response', () => {
    expect(() => validateAnalysisContract(realShapedResponse())).not.toThrow()
  })

  it('throws when the payload is not an object', () => {
    expect(() => validateAnalysisContract(null)).toThrow(ContractMismatchError)
    expect(() => validateAnalysisContract('{}')).toThrow(ContractMismatchError)
  })

  it('throws on a missing or invalid final_status', () => {
    const r = realShapedResponse() as unknown as Record<string, unknown>
    delete r.final_status
    expect(() => validateAnalysisContract(r)).toThrow(/final_status/)
    expect(() => validateAnalysisContract({ ...realShapedResponse(), final_status: 'WEIRD' })).toThrow(
      ContractMismatchError,
    )
  })

  it('throws when a collection is not an array', () => {
    const r = { ...realShapedResponse(), merged_relations: 'nope' } as unknown as HybridConflictAnalysisResponseDTO
    expect(() => validateAnalysisContract(r)).toThrow(/merged_relations/)
  })

  it('allows a null agent_trace but rejects a non-array one', () => {
    expect(() =>
      validateAnalysisContract({ ...realShapedResponse(), agent_trace: null } as unknown as HybridConflictAnalysisResponseDTO),
    ).not.toThrow()
    expect(() =>
      validateAnalysisContract({ ...realShapedResponse(), agent_trace: 'x' } as unknown as HybridConflictAnalysisResponseDTO),
    ).toThrow(/agent_trace/)
  })
})

describe('hybridAnalysisAdapter normalization (real shapes)', () => {
  const vm = adaptAnalysisResponse(realShapedResponse())

  it('normalizes object evidence_values into string[]', () => {
    expect(Array.isArray(vm.relations[0].evidenceValues)).toBe(true)
    expect(vm.relations[0].evidenceValues).toContain('action: operate')
    expect(vm.relations[0].evidenceValues).toContain('object_name_left: 河道')
  })

  it('normalizes object policy-evidence findings into strings', () => {
    expect(vm.evidenceReview?.findings).toEqual(['[NO_POLICY_CONFLICT] 未发现政策冲突'])
  })

  it('preserves object evidence_refs (jurisdiction_scope object) without loss', () => {
    const ref = vm.semanticDecisions[0].evidenceRefs[0] as Record<string, unknown>
    expect(typeof ref).toBe('object')
    expect(ref).not.toBeNull()
    const scope = ref.jurisdiction_scope as Record<string, unknown> | undefined
    expect(scope?.country_code).toBe('national')
    expect(scope?.province_codes).toEqual(['31'])
  })

  it('keeps token counters null-safe (fake provider)', () => {
    expect(vm.usage.totalTokens).toBeNull()
  })

  it('maps a skipped/redacted trace entry without leaking prompt text', () => {
    const trace = { ...realShapedResponse().node_traces[0], status: 'skipped' as const }
    const vm2 = adaptAnalysisResponse({ ...realShapedResponse(), node_traces: [trace] })
    expect(vm2.nodeTraces[0].status).toBe('skipped')
    // No raw input/output that would contain a system prompt survives adaptation.
    expect(JSON.stringify(vm2.nodeTraces[0])).not.toMatch(/SYSTEM_PROMPT|sk-/)
  })
})

describe('adaptAnalysisRequest sends null budgets (server default)', () => {
  it('sends null for all budget fields', () => {
    const dto = adaptAnalysisRequest({
      requirementIds: ['a', 'b'],
      enableSemanticAnalysis: true,
      enablePolicyEvidence: true,
      requireHumanConfirmation: true,
      maxLlmCalls: null,
      maxToolCalls: null,
      maxWorkflowSteps: null,
      includeInformationGaps: true,
    })
    expect(dto.max_llm_calls).toBeNull()
    expect(dto.max_tool_calls).toBeNull()
    expect(dto.max_workflow_steps).toBeNull()
  })
})

describe('safe label fallbacks for unknown enums', () => {
  it('falls back to the raw value for an unknown relation type', () => {
    expect(relationTypeLabel('some_future_type' as never)).toBe('some_future_type')
  })
  it('falls back to the raw value for an unknown final status', () => {
    expect(finalStatusLabel('some_future_status' as never)).toBe('some_future_status')
  })
})

describe('all five final statuses map through the adapter', () => {
  const statuses = [
    'completed',
    'waiting_for_human',
    'needs_more_information',
    'manual_intervention_required',
    'failed',
  ] as const
  for (const status of statuses) {
    it(`preserves ${status}`, () => {
      const vm = adaptAnalysisResponse({ ...realShapedResponse(), final_status: status, error_code: status === 'failed' ? 'ENGINE_TIMEOUT' : null })
      expect(vm.finalStatus).toBe(status)
    })
  }
})

// Real-mode integration: exercise analyzeHybrid with a stubbed fetch under
// VITE_API_MODE=real. This proves the real path does NOT silently fall back to
// the mock and that contract drift is surfaced as ContractMismatchError.
describe('analyzeHybrid real path (no silent mock fallback)', () => {
  let originalFetch: typeof globalThis.fetch

  beforeEach(() => {
    originalFetch = globalThis.fetch
    vi.stubEnv('VITE_API_MODE', 'real')
    vi.resetModules()
  })

  afterEach(() => {
    globalThis.fetch = originalFetch
    vi.unstubAllEnvs()
    vi.resetModules()
  })

  async function loadReal() {
    const { analyzeHybrid } = await import('./hybridAnalysis')
    const { ApiClientError } = await import('./errors')
    const { ContractMismatchError } = await import('./errors')
    return { analyzeHybrid, ApiClientError, ContractMismatchError }
  }

  it('adapts a valid real response end-to-end', async () => {
    const { analyzeHybrid } = await loadReal()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => realShapedResponse(),
      })) as unknown as typeof fetch,
    )
    const vm = await analyzeHybrid({
      requirementIds: ['00000000-0000-0000-0000-000000008001', '00000000-0000-0000-0000-000000008002'],
      enableSemanticAnalysis: false,
      enablePolicyEvidence: false,
      requireHumanConfirmation: true,
      maxLlmCalls: null,
      maxToolCalls: null,
      maxWorkflowSteps: null,
      includeInformationGaps: true,
    })
    expect(vm.finalStatus).toBe('completed')
    expect(Array.isArray(vm.relations[0].evidenceValues)).toBe(true)
  })

  it('surfaces a non-2xx as ApiClientError (never mock data)', async () => {
    const { analyzeHybrid, ApiClientError } = await loadReal()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: false,
        status: 503,
        json: async () => ({ error: { code: 'SERVICE_NOT_READY', message: '服务尚未就绪' } }),
      })) as unknown as typeof fetch,
    )
    await expect(
      analyzeHybrid({
        requirementIds: ['00000000-0000-0000-0000-000000008001', '00000000-0000-0000-0000-000000008002'],
        enableSemanticAnalysis: false,
        enablePolicyEvidence: false,
        requireHumanConfirmation: true,
        maxLlmCalls: null,
        maxToolCalls: null,
        maxWorkflowSteps: null,
        includeInformationGaps: true,
      }),
    ).rejects.toBeInstanceOf(ApiClientError)
  })

  it('throws ContractMismatchError on a drifted backend payload', async () => {
    const { analyzeHybrid, ContractMismatchError } = await loadReal()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => ({ final_status: 'completed', merged_relations: 'oops' }),
      })) as unknown as typeof fetch,
    )
    await expect(
      analyzeHybrid({
        requirementIds: ['00000000-0000-0000-0000-000000008001', '00000000-0000-0000-0000-000000008002'],
        enableSemanticAnalysis: false,
        enablePolicyEvidence: false,
        requireHumanConfirmation: true,
        maxLlmCalls: null,
        maxToolCalls: null,
        maxWorkflowSteps: null,
        includeInformationGaps: true,
      }),
    ).rejects.toBeInstanceOf(ContractMismatchError)
  })

  it('maps a network failure to a network ApiClientError', async () => {
    const { analyzeHybrid } = await loadReal()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('fetch failed')
      }) as unknown as typeof fetch,
    )
    await expect(
      analyzeHybrid({
        requirementIds: ['00000000-0000-0000-0000-000000008001', '00000000-0000-0000-0000-000000008002'],
        enableSemanticAnalysis: false,
        enablePolicyEvidence: false,
        requireHumanConfirmation: true,
        maxLlmCalls: null,
        maxToolCalls: null,
        maxWorkflowSteps: null,
        includeInformationGaps: true,
      }),
    ).rejects.toMatchObject({ isNetwork: true })
  })
})
