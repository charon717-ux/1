import { describe, expect, it } from 'vitest'

import { adaptAnalysisResponse } from './hybridAnalysisAdapter'
import { buildMockAnalysisResponse } from '../api/mock/hybridAnalysisMock'

describe('hybridAnalysisAdapter', () => {
  const dto = buildMockAnalysisResponse({ finalStatus: 'COMPLETED' })
  const vm = adaptAnalysisResponse(dto)

  it('maps top-level snake_case fields to camelCase', () => {
    expect(vm.analysisId).toBe(dto.analysis_id)
    expect(vm.finalStatus).toBe(dto.final_status)
    expect(vm.requiresHumanConfirmation).toBe(dto.requires_human_confirmation)
    expect(vm.semanticAnalysisEnabled).toBe(dto.semantic_analysis_enabled)
    expect(vm.requirementCount).toBe(dto.requirement_count)
  })

  it('maps merged relations with nested judgment source and human review', () => {
    const relation = vm.relations[0]
    expect(relation.relationId).toBe(dto.merged_relations[0].relation_id)
    expect(relation.requirementIds).toEqual(dto.merged_relations[0].requirement_ids)
    expect(relation.judgmentSource).toBe('rule_and_llm')
    expect(relation.requiresHumanReview).toBe(false)
  })

  it('maps node traces and their tool records', () => {
    expect(vm.nodeTraces.length).toBe(dto.node_traces.length)
    // The first node (ingest) has no tool records; the deterministic node does.
    const deterministic = vm.nodeTraces[1]
    expect(deterministic.toolRecords[0].toolName).toBe(
      dto.node_traces[1].tool_records[0].tool_name,
    )
    expect(vm.nodeTraces[0].llmCallsDelta).toBe(dto.node_traces[0].llm_calls_delta)
  })

  it('maps usage cost flag and totals', () => {
    expect(vm.usage.costIsEstimate).toBe(dto.usage.cost_is_estimate)
    expect(vm.usage.totalTokens).toBe(dto.usage.total_tokens)
  })

  it('maps evidence reference locator and applicability', () => {
    const evidence = vm.semanticDecisions[0].policyEvidenceRefs[0]
    expect(evidence.locator?.sectionTitle).toBe(
      dto.semantic_decisions[0].policy_evidence_refs[0].locator?.section_title,
    )
    expect(evidence.applicability?.status).toBe('applicable')
    expect(evidence.requiresHumanReview).toBe(false)
  })

  it('maps evidence review counts', () => {
    expect(vm.evidenceReview?.applicableCount).toBe(1)
    expect(vm.evidenceReview?.rejectedCount).toBe(0)
  })
})
