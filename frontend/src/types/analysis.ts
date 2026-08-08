// Hybrid conflict-analysis contract (mirrors `app/schemas/hybrid_api.py`,
// `requirement_relations.py`, `semantic_conflict.py`).
//
// DTO shapes are snake_case (raw backend payloads). Components must only
// consume the `*ViewModel` shapes produced by `src/adapters/hybridAnalysisAdapter`.
//
// NOTE on real-backend alignment (F2.1): the response carries raw `dict` /
// `list[dict]` for `merged_relations`, `issues`, `dependency_graph` and
// `agent_trace`; `evidence_values` is an object (not a string array);
// `evidence_review.findings` are objects (not strings); coordination /
// semantic `evidence_refs` are evidence objects; and usage token counters are
// `null` under the fake provider. The adapters normalize all of these into the
// safe `*ViewModel` shapes below.

import type {
  EvidenceReferenceV2DTO,
  EvidenceReferenceViewModel,
  EvidenceReviewFindingViewModel,
  EvidenceReviewResultViewModel,
  EvidenceSupportStatus,
} from './policyEvidence'
import type { NodeTraceDTO, NodeTraceViewModel } from './trace'

// ---- Enums (shared by DTO + ViewModel; values stay backend-aligned) ----

// Backend enum `FinalStatus` serializes to LOWERCASE values (Pydantic StrEnum).
// Never reuse the F1 uppercase vocabulary here — a casing mismatch would make
// runtime contract validation reject every real response.
export type FinalStatus =
  | 'completed'
  | 'waiting_for_human'
  | 'needs_more_information'
  | 'manual_intervention_required'
  | 'failed'

// Covers both deterministic relation types (from `relation_merge` /
// `RequirementRelation`) and semantic relation types (from
// `SemanticRelationType`). Unknown values are tolerated by the UI via a
// fallback label so a new backend enum can never blank out the page.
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
  | 'semantic_duplicate'
  | 'implicit_dependency'
  | 'responsibility_ambiguity'
  | 'potential_policy_conflict'
  | 'no_relation'
  | 'insufficient_information'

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
  // Server-capped and optional: client may only *shrink* the budget, so we
  // send `null` (use server default) to avoid the backend's 422 cap check.
  max_llm_calls: number | null
  max_tool_calls: number | null
  max_workflow_steps: number | null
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
  // Real backend returns an object (field -> value); the mock returns a string
  // array. The adapter normalizes both into `string[]`.
  evidence_values: Record<string, unknown> | string[] | null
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
  evidence_values: Record<string, unknown> | string[] | null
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
  suggestion_id: string | null
  suggestion_type: CoordinationSuggestionType
  related_relation_ids: string[]
  suggested_action: string
  responsible_parties: string[] | null
  // Real backend returns evidence objects; the mock returns a string array.
  // Adapter passes objects through; the UI only shows a count.
  evidence_refs: Array<Record<string, unknown>> | string[]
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
  evidence_refs: Array<Record<string, unknown>> | string[]
  evidence_sufficient: boolean
  policy_evidence_refs: EvidenceReferenceV2DTO[]
  abstained: boolean
  abstention_reason: string | null
  requires_human_review: boolean
  coordination_suggestions: CoordinationSuggestionDTO[]
  model_name: string | null
  prompt_version: string | null
}

export interface EvidenceReviewFindingDTO {
  code: string
  severity: 'info' | 'warning' | 'error'
  message: string
  evidence_id: string | null
}

export interface EvidenceReviewResultDTO {
  passed: boolean
  findings: Array<EvidenceReviewFindingDTO | string>
  reviewed_at: string | null
  policy_conflict_without_evidence: boolean
  forbidden_claim_detected: boolean
  injection_detected: boolean
  requires_human_review: boolean
  policy_evidence_review: {
    approved: boolean
    support_status: EvidenceSupportStatus | null
    findings: Array<EvidenceReviewFindingDTO | string>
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
  prompt_tokens: number | null
  completion_tokens: number | null
  total_tokens: number | null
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
  deterministic_result: Record<string, unknown>
  semantic_candidates: Array<{ left_id: string; right_id: string }>
  semantic_decisions: SemanticConflictDecisionDTO[]
  merged_relations: RequirementRelationDTO[]
  issues: RequirementIssueDTO[]
  dependency_graph: DependencyGraphDTO
  coordination_suggestions: CoordinationSuggestionDTO[]
  evidence_review: EvidenceReviewResultDTO | null
  node_traces: NodeTraceDTO[]
  agent_trace: Array<Record<string, unknown>> | null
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
  maxLlmCalls: number | null
  maxToolCalls: number | null
  maxWorkflowSteps: number | null
  includeInformationGaps: boolean
  /** Marks a run that originated from the natural-language one-shot pipeline
   *  so the UI never offers "重新执行" against the wrong (hybrid-only)
   *  endpoint. The adapter ignores it when building the request DTO. */
  pipelineSource?: boolean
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
  suggestionId: string | null
  suggestionType: CoordinationSuggestionType
  relatedRelationIds: string[]
  suggestedAction: string
  responsibleParties: string[] | null
  evidenceRefs: Array<Record<string, unknown>>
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
  evidenceRefs: Array<Record<string, unknown>>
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
  // Rich aggregate policy-evidence review (when present).
  policyEvidenceReview: EvidenceReviewResultViewModel | null
  forceAbstention: boolean
  rejectionReasons: string[]
  supportStatus: EvidenceSupportStatus | null
  aggregatedFindings: EvidenceReviewFindingViewModel[]
}

export interface AnalysisUsageViewModel {
  workflowStepsUsed: number
  llmCallsUsed: number
  toolCallsUsed: number
  promptTokens: number | null
  completionTokens: number | null
  totalTokens: number | null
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
  semantic_duplicate: '语义重复',
  implicit_dependency: '隐含依赖',
  responsibility_ambiguity: '职责歧义',
  potential_policy_conflict: '潜在政策冲突',
  no_relation: '无关系',
  insufficient_information: '信息不足',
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
  completed: '分析完成',
  waiting_for_human: '待人工确认',
  needs_more_information: '信息不足',
  manual_intervention_required: '需人工介入',
  failed: '分析失败',
}

// Safe label accessor: a backend that adds a new status enum must never blank
// out the page — fall back to the raw value rather than `undefined`.
export function finalStatusLabel(status: FinalStatus): string {
  return FINAL_STATUS_LABELS[status] ?? status
}

// Stable set used by runtime validation to detect a real (backend) status.
export const FINAL_STATUS_VALUES: ReadonlySet<string> = new Set<FinalStatus>([
  'completed',
  'waiting_for_human',
  'needs_more_information',
  'manual_intervention_required',
  'failed',
])

// Safe label accessor for relation types (see finalStatusLabel note above).
export function relationTypeLabel(type: RelationType): string {
  return RELATION_TYPE_LABELS[type] ?? type
}
