// Hybrid conflict-analysis contract (mirrors `app/schemas/hybrid_api.py`,
// `requirement_relations.py`, `semantic_conflict.py`).
//
// DTO shapes are snake_case (raw backend payloads). Components must only
// consume the `*ViewModel` shapes produced by `src/adapters/hybridAnalysisAdapter`.

import type {
  EvidenceReferenceV2DTO,
  EvidenceReferenceViewModel,
} from './policyEvidence'
import type { NodeTraceDTO, NodeTraceViewModel } from './trace'

// ---- Enums (shared by DTO + ViewModel; values stay backend-aligned) ----

export type FinalStatus =
  | 'COMPLETED'
  | 'WAITING_FOR_HUMAN'
  | 'NEEDS_MORE_INFORMATION'
  | 'MANUAL_INTERVENTION_REQUIRED'
  | 'FAILED'

export type RelationType =
  | 'duplicate'
  | 'spatial_conflict'
  | 'temporal_conflict'
  | 'resource_conflict'
  | 'responsibility_conflict'
  | 'policy_conflict'
  | 'dependency'
  | 'information_gap'
  | 'objective_conflict'

export type RelationSeverity = 'low' | 'medium' | 'high' | 'critical'

export type JudgmentSource = 'rule' | 'llm' | 'rule_and_llm' | 'human'

export type CoordinationSuggestionType =
  | 'supplement_information'
  | 'clarify_responsibility'
  | 'adjust_time_window'
  | 'adjust_spatial_scope'
  | 'clarify_resource_allocation'
  | 'add_prerequisites'
  | 'organize_cross_department_review'
  | 'request_professional_approval'

// ---- Request DTO ----

export interface HybridAnalysisRequestDTO {
  requirement_ids: string[]
  enable_semantic_analysis: boolean
  enable_policy_evidence: boolean
  require_human_confirmation: boolean
  max_llm_calls: number
  max_tool_calls: number
  max_workflow_steps: number
  include_information_gaps: boolean
}

// ---- Response DTO (snake_case) ----

export interface RequirementRelationDTO {
  relation_id: string
  relation_type: RelationType
  requirement_ids: [string, string]
  conflicting_fields: string[] | null
  explanation: string
  severity: RelationSeverity
  confidence: number | null
  judgment_source: JudgmentSource
  rule_id: string | null
  evidence_values: string[] | null
  requires_human_review: boolean
}

export interface RequirementIssueDTO {
  issue_id: string
  relation_type: RelationType
  requirement_id: string
  affected_fields: string[] | null
  explanation: string
  severity: RelationSeverity
  confidence: number | null
  judgment_source: JudgmentSource
  rule_id: string | null
  evidence_values: string[] | null
  requires_human_review: boolean
}

export interface DependencyEdgeDTO {
  prerequisite_id: string
  dependent_id: string
  reason: string | null
  rule_id: string | null
}

export interface DependencyGraphDTO {
  node_ids: string[]
  edges: DependencyEdgeDTO[]
  topological_order: string[] | null
  cycles: string[][] | null
  unordered_reason: string | null
}

export interface CoordinationSuggestionDTO {
  suggestion_id: string
  suggestion_type: CoordinationSuggestionType
  related_relation_ids: string[]
  suggested_action: string
  responsible_parties: string[] | null
  evidence_refs: string[]
  requires_human_confirmation: boolean
  generation_source: string | null
}

export interface SemanticConflictDecisionDTO {
  left_requirement_id: string
  right_requirement_id: string
  relation_type: RelationType
  explanation: string
  conflicting_fields: string[] | null
  confidence: number | null
  evidence_refs: string[]
  evidence_sufficient: boolean
  policy_evidence_refs: EvidenceReferenceV2DTO[]
  abstained: boolean
  abstention_reason: string | null
  requires_human_review: boolean
  coordination_suggestions: CoordinationSuggestionDTO[]
  model_name: string | null
  prompt_version: string | null
}

export interface EvidenceReviewResultDTO {
  passed: boolean
  findings: string[]
  reviewed_at: string | null
  policy_conflict_without_evidence: boolean
  forbidden_claim_detected: boolean
  injection_detected: boolean
  requires_human_review: boolean
  policy_evidence_review: {
    approved: boolean
    support_status: string | null
    findings: string[]
    applicable_count: number
    uncertain_count: number
    rejected_count: number
    rejection_reasons: string[]
    requires_human_review: boolean
    force_abstention: boolean
  } | null
}

export interface UsageDTO {
  workflow_steps_used: number
  llm_calls_used: number
  tool_calls_used: number
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  latency_ms: number
  estimated_cost: number | null
  cost_currency: string | null
  cost_is_estimate: boolean
}

export interface HybridConflictAnalysisResponseDTO {
  analysis_id: string
  analyzed_at: string
  requirement_ids: string[]
  requirement_count: number
  final_status: FinalStatus
  error_code: string | null
  requires_human_confirmation: boolean
  semantic_analysis_enabled: boolean
  deterministic_result: Record<string, unknown> | null
  semantic_candidates: Array<Record<string, unknown>>
  semantic_decisions: SemanticConflictDecisionDTO[]
  merged_relations: RequirementRelationDTO[]
  issues: RequirementIssueDTO[]
  dependency_graph: DependencyGraphDTO
  coordination_suggestions: CoordinationSuggestionDTO[]
  evidence_review: EvidenceReviewResultDTO | null
  node_traces: NodeTraceDTO[]
  agent_trace: Record<string, unknown> | null
  revision_count: number
  usage: UsageDTO
  engine_versions: Record<string, string> | null
  prompt_version: string | null
  notes: string[] | null
}

// ---- ViewModels (camelCase) ----

export interface AnalysisRequestViewModel {
  requirementIds: string[]
  enableSemanticAnalysis: boolean
  enablePolicyEvidence: boolean
  requireHumanConfirmation: boolean
  maxLlmCalls: number
  maxToolCalls: number
  maxWorkflowSteps: number
  includeInformationGaps: boolean
}

export interface RelationViewModel {
  relationId: string
  relationType: RelationType
  requirementIds: [string, string]
  conflictingFields: string[] | null
  explanation: string
  severity: RelationSeverity
  confidence: number | null
  judgmentSource: JudgmentSource
  ruleId: string | null
  evidenceValues: string[] | null
  requiresHumanReview: boolean
}

export interface IssueViewModel {
  issueId: string
  relationType: RelationType
  requirementId: string
  affectedFields: string[] | null
  explanation: string
  severity: RelationSeverity
  confidence: number | null
  judgmentSource: JudgmentSource
  ruleId: string | null
  evidenceValues: string[] | null
  requiresHumanReview: boolean
}

export interface DependencyEdgeViewModel {
  prerequisiteId: string
  dependentId: string
  reason: string | null
  ruleId: string | null
}

export interface DependencyViewModel {
  nodeIds: string[]
  edges: DependencyEdgeViewModel[]
  topologicalOrder: string[] | null
  cycles: string[][] | null
  unorderedReason: string | null
}

export interface CoordinationSuggestionViewModel {
  suggestionId: string
  suggestionType: CoordinationSuggestionType
  relatedRelationIds: string[]
  suggestedAction: string
  responsibleParties: string[] | null
  evidenceRefs: string[]
  requiresHumanConfirmation: boolean
  generationSource: string | null
}

export interface SemanticDecisionViewModel {
  leftRequirementId: string
  rightRequirementId: string
  relationType: RelationType
  explanation: string
  conflictingFields: string[] | null
  confidence: number | null
  evidenceRefs: string[]
  evidenceSufficient: boolean
  policyEvidenceRefs: EvidenceReferenceViewModel[]
  abstained: boolean
  abstentionReason: string | null
  requiresHumanReview: boolean
  coordinationSuggestions: CoordinationSuggestionViewModel[]
  modelName: string | null
  promptVersion: string | null
}

export interface EvidenceReviewViewModel {
  passed: boolean
  findings: string[]
  reviewedAt: string | null
  policyConflictWithoutEvidence: boolean
  forbiddenClaimDetected: boolean
  injectionDetected: boolean
  requiresHumanReview: boolean
  applicableCount: number
  uncertainCount: number
  rejectedCount: number
}

export interface AnalysisUsageViewModel {
  workflowStepsUsed: number
  llmCallsUsed: number
  toolCallsUsed: number
  promptTokens: number
  completionTokens: number
  totalTokens: number
  latencyMs: number
  estimatedCost: number | null
  costCurrency: string | null
  costIsEstimate: boolean
}

export interface AnalysisViewModel {
  analysisId: string
  analyzedAt: string
  requirementIds: string[]
  requirementCount: number
  finalStatus: FinalStatus
  errorCode: string | null
  requiresHumanConfirmation: boolean
  semanticAnalysisEnabled: boolean
  revisionCount: number
  relations: RelationViewModel[]
  issues: IssueViewModel[]
  dependency: DependencyViewModel
  coordinationSuggestions: CoordinationSuggestionViewModel[]
  semanticDecisions: SemanticDecisionViewModel[]
  evidenceReview: EvidenceReviewViewModel | null
  nodeTraces: NodeTraceViewModel[]
  usage: AnalysisUsageViewModel
  notes: string[] | null
  engineVersions: Record<string, string> | null
  promptVersion: string | null
}

// Human-readable label maps (UI-only, kept here so adapters stay pure).
export const RELATION_TYPE_LABELS: Record<RelationType, string> = {
  duplicate: '重复需求',
  spatial_conflict: '空间冲突',
  temporal_conflict: '时间冲突',
  resource_conflict: '资源冲突',
  responsibility_conflict: '职责冲突',
  policy_conflict: '政策冲突',
  dependency: '依赖关系',
  information_gap: '信息缺失',
  objective_conflict: '目标冲突',
}

export const SEVERITY_LABELS: Record<RelationSeverity, string> = {
  low: '低',
  medium: '中',
  high: '高',
  critical: '严重',
}

export const SEVERITY_ORDER: Record<RelationSeverity, number> = {
  low: 0,
  medium: 1,
  high: 2,
  critical: 3,
}

export const JUDGMENT_SOURCE_LABELS: Record<JudgmentSource, string> = {
  rule: '确定性规则',
  llm: '语义模型',
  rule_and_llm: '规则 + 语义',
  human: '人工',
}

export const SUGGESTION_TYPE_LABELS: Record<CoordinationSuggestionType, string> = {
  supplement_information: '补充信息',
  clarify_responsibility: '澄清职责',
  adjust_time_window: '调整时间窗',
  adjust_spatial_scope: '调整空间范围',
  clarify_resource_allocation: '澄清资源分配',
  add_prerequisites: '增加前置条件',
  organize_cross_department_review: '组织跨部门评审',
  request_professional_approval: '提请专业审批',
}

export const FINAL_STATUS_LABELS: Record<FinalStatus, string> = {
  COMPLETED: '分析完成',
  WAITING_FOR_HUMAN: '待人工确认',
  NEEDS_MORE_INFORMATION: '信息不足',
  MANUAL_INTERVENTION_REQUIRED: '需人工介入',
  FAILED: '分析失败',
}
