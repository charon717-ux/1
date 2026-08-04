import type {
  AnalysisRequestViewModel,
  AnalysisUsageViewModel,
  AnalysisViewModel,
  CoordinationSuggestionDTO,
  CoordinationSuggestionViewModel,
  DependencyGraphDTO,
  DependencyViewModel,
  EvidenceReviewResultDTO,
  EvidenceReviewViewModel,
  HybridAnalysisRequestDTO,
  HybridConflictAnalysisResponseDTO,
  IssueViewModel,
  RelationViewModel,
  RequirementIssueDTO,
  RequirementRelationDTO,
  SemanticConflictDecisionDTO,
  SemanticDecisionViewModel,
  UsageDTO,
} from '../types/analysis'
import type {
  EvidenceReviewFindingViewModel,
} from '../types/policyEvidence'
import { adaptEvidenceReference, adaptReviewFindings, adaptReviewResult } from './policyEvidenceAdapter'
import { adaptNodeTrace } from './traceAdapter'

// --- Normalization helpers ---------------------------------------------------
// The real backend returns `evidence_values` as an object (field -> value) and
// `evidence_refs` / `evidence_review.findings` as object lists, while the mock
// returns string arrays. These helpers collapse both shapes into the safe
// `string[]` / `Array<Record<string, unknown>>` ViewModels the UI consumes.

type EvidenceValues = Record<string, unknown> | string[] | null | undefined

function formatEvidenceScalar(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'string') return value
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (Array.isArray(value)) return value.map((v) => formatEvidenceScalar(v)).join('、')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

export function normalizeEvidenceValues(value: EvidenceValues): string[] | null {
  if (value === null || value === undefined) return null
  if (Array.isArray(value)) return value.map((v) => formatEvidenceScalar(v))
  if (typeof value === 'object') {
    return Object.entries(value).map(([key, val]) => `${key}: ${formatEvidenceScalar(val)}`)
  }
  return [formatEvidenceScalar(value)]
}

type EvidenceRefs = Array<Record<string, unknown>> | string[] | null | undefined

export function normalizeEvidenceRefs(refs: EvidenceRefs): Array<Record<string, unknown>> {
  if (!Array.isArray(refs)) return []
  return refs.map((ref) => (typeof ref === 'string' ? { evidence_id: ref } : ref))
}

type Finding = { code?: unknown; detail?: unknown; message?: unknown } | string

export function normalizeFindings(findings: Finding[] | null | undefined): string[] {
  if (!Array.isArray(findings)) return []
  return findings.map((finding) => {
    if (typeof finding === 'string') return finding
    const detail = finding.detail ?? finding.message
    const detailText = typeof detail === 'string' ? detail : formatEvidenceScalar(detail)
    const code = typeof finding.code === 'string' ? finding.code : null
    return code ? `[${code}] ${detailText}` : detailText
  })
}

export function adaptRelation(dto: RequirementRelationDTO): RelationViewModel {
  return {
    relationId: dto.relation_id,
    relationType: dto.relation_type,
    requirementIds: dto.requirement_ids,
    conflictingFields: dto.conflicting_fields,
    explanation: dto.explanation,
    severity: dto.severity,
    confidence: dto.confidence,
    judgmentSource: dto.judgment_source,
    ruleId: dto.rule_id,
    evidenceValues: normalizeEvidenceValues(dto.evidence_values),
    requiresHumanReview: dto.requires_human_review,
  }
}

export function adaptIssue(dto: RequirementIssueDTO): IssueViewModel {
  return {
    issueId: dto.issue_id,
    relationType: dto.relation_type,
    requirementId: dto.requirement_id,
    affectedFields: dto.affected_fields,
    explanation: dto.explanation,
    severity: dto.severity,
    confidence: dto.confidence,
    judgmentSource: dto.judgment_source,
    ruleId: dto.rule_id,
    evidenceValues: normalizeEvidenceValues(dto.evidence_values),
    requiresHumanReview: dto.requires_human_review,
  }
}

export function adaptDependency(dto: DependencyGraphDTO): DependencyViewModel {
  return {
    nodeIds: dto.node_ids ?? [],
    edges: (dto.edges ?? []).map((edge) => ({
      prerequisiteId: edge.prerequisite_id,
      dependentId: edge.dependent_id,
      reason: edge.reason,
      ruleId: edge.rule_id,
    })),
    topologicalOrder: dto.topological_order,
    cycles: dto.cycles,
    unorderedReason: dto.unordered_reason,
  }
}

export function adaptCoordination(dto: CoordinationSuggestionDTO): CoordinationSuggestionViewModel {
  return {
    suggestionId: dto.suggestion_id,
    suggestionType: dto.suggestion_type,
    relatedRelationIds: dto.related_relation_ids ?? [],
    suggestedAction: dto.suggested_action,
    responsibleParties: dto.responsible_parties,
    evidenceRefs: normalizeEvidenceRefs(dto.evidence_refs),
    requiresHumanConfirmation: dto.requires_human_confirmation,
    generationSource: dto.generation_source,
  }
}

export function adaptSemanticDecision(
  dto: SemanticConflictDecisionDTO,
): SemanticDecisionViewModel {
  return {
    leftRequirementId: dto.left_requirement_id,
    rightRequirementId: dto.right_requirement_id,
    relationType: dto.relation_type,
    explanation: dto.explanation,
    conflictingFields: dto.conflicting_fields,
    confidence: dto.confidence,
    evidenceRefs: normalizeEvidenceRefs(dto.evidence_refs),
    evidenceSufficient: dto.evidence_sufficient,
    policyEvidenceRefs: (dto.policy_evidence_refs ?? []).map((ref) => adaptEvidenceReference(ref)),
    abstained: dto.abstained,
    abstentionReason: dto.abstention_reason,
    requiresHumanReview: dto.requires_human_review,
    coordinationSuggestions: (dto.coordination_suggestions ?? []).map(adaptCoordination),
    modelName: dto.model_name,
    promptVersion: dto.prompt_version,
  }
}

export function adaptEvidenceReview(
  dto: EvidenceReviewResultDTO | null,
): EvidenceReviewViewModel | null {
  if (!dto) return null
  const per = dto.policy_evidence_review
  return {
    passed: dto.passed,
    findings: normalizeFindings(dto.findings),
    reviewedAt: dto.reviewed_at,
    policyConflictWithoutEvidence: dto.policy_conflict_without_evidence,
    forbiddenClaimDetected: dto.forbidden_claim_detected,
    injectionDetected: dto.injection_detected,
    requiresHumanReview: dto.requires_human_review,
    applicableCount: per?.applicable_count ?? 0,
    uncertainCount: per?.uncertain_count ?? 0,
    rejectedCount: per?.rejected_count ?? 0,
    policyEvidenceReview: per ? adaptReviewResult(per) : null,
    forceAbstention: per?.force_abstention ?? false,
    rejectionReasons: per?.rejection_reasons ?? [],
    supportStatus: per?.support_status ?? null,
    aggregatedFindings: per ? adaptReviewFindings(per.findings) : [],
  }
}

export function adaptUsage(dto: UsageDTO): AnalysisUsageViewModel {
  return {
    workflowStepsUsed: dto.workflow_steps_used,
    llmCallsUsed: dto.llm_calls_used,
    toolCallsUsed: dto.tool_calls_used,
    promptTokens: dto.prompt_tokens,
    completionTokens: dto.completion_tokens,
    totalTokens: dto.total_tokens,
    latencyMs: dto.latency_ms,
    estimatedCost: dto.estimated_cost,
    costCurrency: dto.cost_currency,
    costIsEstimate: dto.cost_is_estimate,
  }
}

function extractNodeTraces(dto: HybridConflictAnalysisResponseDTO) {
  if (Array.isArray(dto.node_traces) && dto.node_traces.length > 0) return dto.node_traces
  const agentTrace = dto.agent_trace as { node_traces?: unknown } | null
  if (agentTrace && Array.isArray(agentTrace.node_traces)) {
    return agentTrace.node_traces as HybridConflictAnalysisResponseDTO['node_traces']
  }
  return []
}

export function adaptAnalysisResponse(
  dto: HybridConflictAnalysisResponseDTO,
): AnalysisViewModel {
  const semanticDecisions = (dto.semantic_decisions ?? []).map(adaptSemanticDecision)

  // Attach the analysis-level policy-evidence review findings to their related
  // evidence references (backend findings carry `evidence_id`). The aggregate
  // review result is surfaced on every evidence for convenience, but is never
  // used to *rewrite* the original system verdict.
  const reviewResult = dto.evidence_review?.policy_evidence_review
    ? adaptReviewResult(dto.evidence_review.policy_evidence_review)
    : null
  const findingsByEvidence = new Map<string, EvidenceReviewFindingViewModel[]>()
  if (reviewResult) {
    for (const finding of reviewResult.findings) {
      if (!finding.evidenceId) continue
      const arr = findingsByEvidence.get(finding.evidenceId) ?? []
      arr.push(finding)
      findingsByEvidence.set(finding.evidenceId, arr)
    }
  }
  for (const decision of semanticDecisions) {
    for (const evidence of decision.policyEvidenceRefs) {
      evidence.reviewFindings = findingsByEvidence.get(evidence.evidenceId) ?? []
      evidence.reviewResult = reviewResult
    }
  }

  return {
    analysisId: dto.analysis_id,
    analyzedAt: dto.analyzed_at,
    requirementIds: dto.requirement_ids ?? [],
    requirementCount: dto.requirement_count,
    finalStatus: dto.final_status,
    errorCode: dto.error_code,
    requiresHumanConfirmation: dto.requires_human_confirmation,
    semanticAnalysisEnabled: dto.semantic_analysis_enabled,
    revisionCount: dto.revision_count,
    relations: (dto.merged_relations ?? []).map(adaptRelation),
    issues: (dto.issues ?? []).map(adaptIssue),
    dependency: adaptDependency(dto.dependency_graph),
    coordinationSuggestions: (dto.coordination_suggestions ?? []).map(adaptCoordination),
    semanticDecisions,
    evidenceReview: adaptEvidenceReview(dto.evidence_review),
    nodeTraces: extractNodeTraces(dto).map(adaptNodeTrace),
    usage: adaptUsage(dto.usage),
    notes: dto.notes,
    engineVersions: dto.engine_versions,
    promptVersion: dto.prompt_version,
  }
}

export function adaptAnalysisRequest(
  vm: AnalysisRequestViewModel,
): HybridAnalysisRequestDTO {
  return {
    requirement_ids: vm.requirementIds,
    enable_semantic_analysis: vm.enableSemanticAnalysis,
    enable_policy_evidence: vm.enablePolicyEvidence,
    require_human_confirmation: vm.requireHumanConfirmation,
    max_llm_calls: vm.maxLlmCalls,
    max_tool_calls: vm.maxToolCalls,
    max_workflow_steps: vm.maxWorkflowSteps,
    include_information_gaps: vm.includeInformationGaps,
  }
}
