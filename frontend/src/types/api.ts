export type DataClassification = 'public' | 'synthetic'

export interface ProviderComponentStatus {
  provider: string
  model: string | null
  configured: boolean
  dimensions: number | null
  profile: string | null
}

export interface ProviderStatusResponse {
  runtime_mode: 'offline' | 'real'
  llm: ProviderComponentStatus
  embedding: ProviderComponentStatus
  reranker: ProviderComponentStatus
}

export interface TraceableValue<T> {
  value: T
  provenance: string
  source_ref: string | null
  confidence: number | null
  confirmed: boolean
}

export interface EvidenceReference {
  document_id: string
  chunk_id: string
  title: string
  source_url: string | null
  quoted_summary: string
  supports_claim: string
  effective_at: string | null
  jurisdiction_id: string
}

export interface RequirementDraft {
  id: string
  title: TraceableValue<string>
  department_alias: TraceableValue<string>
  jurisdiction_id: TraceableValue<string>
  scenario_type: TraceableValue<string>
  business_problem: TraceableValue<string>
  objectives: Array<TraceableValue<string>>
  task_objects: Array<TraceableValue<string>>
  area_description: TraceableValue<string> | null
  frequency: TraceableValue<string> | null
  timeliness_requirement: TraceableValue<string> | null
  expected_outputs: Array<TraceableValue<string>>
  required_capabilities: Array<TraceableValue<string>>
  required_data: Array<TraceableValue<string>>
  required_integrations: Array<TraceableValue<string>>
  stakeholders: Array<TraceableValue<string>>
  constraints: Array<TraceableValue<string>>
  assumptions: Array<TraceableValue<string>>
  missing_information: string[]
  deferred_information: string[]
  clarification_questions: string[]
  data_classification: DataClassification
  processing_status: string
  human_review_status: string
}

export interface InterviewMessage {
  message_id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
}

export interface InterviewSession {
  session_id: string
  draft: RequirementDraft
  status: 'waiting_for_user' | 'ready_for_review' | 'question_limit_reached' | 'completed'
  question_round: number
  max_question_rounds: number
  messages: InterviewMessage[]
}

export interface SecurityReport {
  decision: 'accept' | 'quarantine' | 'reject'
  reason_codes: string[]
  malware_status: 'clean' | 'detected' | 'not_configured' | 'error'
}

export interface DocumentResponse {
  document_id: string
  filename: string
  status: 'parsed' | 'quarantined' | 'rejected' | 'parse_failed'
  text_preview: string | null
  security_report: SecurityReport
}

export interface ExcelImportReport {
  document_id: string
  total_rows: number
  accepted_rows: number
  needs_clarification_rows: number
  failed_rows: number
  requirements_created: number
}

export interface CapabilityMatch {
  capability_id: string
  provider_alias: string
  matched_fields: string[]
  uncovered_fields: string[]
  conflicts: string[]
  evidence: EvidenceReference[]
  score_components: Record<string, number>
  match_confidence: number
  requires_manual_verification: boolean
  explanation: string
}

export interface PocDraft {
  scenario_background: string
  business_problem: string
  goals: string[]
  non_goals: string[]
  users_and_stakeholders: string[]
  required_data: string[]
  required_capabilities: string[]
  business_process: string[]
  integration_points: string[]
  validation_plan: string
  observable_metrics: string[]
  risks_and_dependencies: string[]
  assumptions: string[]
  missing_information: string[]
  evidence_refs: EvidenceReference[]
  capability_candidates: string[]
  human_confirmation_items: string[]
}

export interface ToolObservation {
  tool_name: string
  status: 'success' | 'warning' | 'error'
  summary: string
  next_actions: string[]
  artifacts: string[]
}

export interface AgentTraceStep {
  step_id: string
  step_name: string
  agent_name: string | null
  status: string
  tool_calls: ToolObservation[]
  input_summary: string | null
  output_summary: string | null
  latency_ms: number | null
  retry_count: number
  error_code: string | null
}

export interface AgentWorkflowRun {
  run_id: string
  requirement_id: string
  status:
    | 'pending'
    | 'running'
    | 'waiting_for_user'
    | 'waiting_for_human'
    | 'manual_intervention_required'
    | 'completed'
    | 'failed'
  current_node: string
  revision_count: number
  max_revision_count: number
  pending_questions: string[]
  capability_matches: CapabilityMatch[]
  poc_draft: PocDraft | null
  review: { decision: 'approved' | 'revise'; issues: Array<{ code: string; message: string }> } | null
  steps: AgentTraceStep[]
  human_review_status: string
  error_code: string | null
}

export interface KnowledgeIndexResponse {
  document_id: string
  chunk_count: number
  checksum: string
  embedding_model: string
}

export interface EvaluationMetric {
  key: string
  label: string
  value: number | null
  numerator: number | null
  denominator: number | null
  unit: 'ratio' | 'milliseconds' | 'tokens'
  status: 'pass' | 'fail' | 'informational' | 'unavailable'
  threshold: number | null
  notes: string | null
}

export interface EvaluationReport {
  run_id: string
  dataset_version: string
  evaluator_version: string
  started_at: string
  completed_at: string
  total_cases: number
  passed_cases: number
  failed_cases: number
  readiness: 'ready' | 'needs_review'
  metrics: EvaluationMetric[]
  limitations: string[]
}
