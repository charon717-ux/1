import type {
  FinalStatus,
  HybridConflictAnalysisResponseDTO,
} from '../../types/analysis'
import type {
  EvidenceReferenceV2DTO,
  PolicyEvidenceOutputDTO,
  SearchPolicyEvidenceArgsDTO,
} from '../../types/policyEvidence'

function isoNow(): string {
  return new Date().toISOString()
}

const DEFAULT_REQUIREMENT_IDS = ['REQ-2026-001', 'REQ-2026-002']

// A realistic policy-evidence fragment referencing China's UAV operation rules.
const MOCK_EVIDENCE: EvidenceReferenceV2DTO = {
  evidence_id: 'EVD-MOCK-0001',
  document_id: 'DOC-MOCK-URSAR',
  policy_id: 'POL-CAAC-URSAR',
  version_id: 'VER-URSAR-2024',
  title: '民用无人驾驶航空器运行安全管理规则',
  document_number: 'CCAR-92',
  issuing_authorities: ['中国民用航空局'],
  locator: {
    locator_type: 'section',
    page_start: 41,
    page_end: 42,
    section_title: '第四章 飞行空域与管制',
    paragraph_start: 3,
    paragraph_end: 4,
    chunk_id: 'chunk-ursar-041',
    character_start: null,
    character_end: null,
    source_document_hash: 'mock-sha-9f2c',
    parser_version: '1.0.0',
    locator_confidence: 0.91,
  },
  excerpt:
    '在管制空域、机场净空保护区、重点敏感目标上空从事无人驾驶航空器飞行活动，应当依法取得许可，并与相关空域管理单位协调。',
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
  publication_date: '2024-01-01',
  effective_from: '2024-01-01',
  effective_to: null,
  policy_status: 'effective',
  applicability: {
    status: 'applicable',
    date_applicability: 'applicable',
    jurisdiction_applicability: 'applicable',
    version_applicability: 'applicable',
    reasons: ['管制空域相关条款在有效期内', '任务区域涉及重点敏感目标上空'],
    confidence: 0.88,
    requires_human_review: false,
  },
  retrieval_score: 0.82,
  rerank_score: 0.79,
  source_url: null,
  source_document_hash: 'mock-sha-9f2c',
  evidence_support_status: 'supported',
  requires_human_review: false,
}

export interface MockAnalysisOptions {
  finalStatus?: FinalStatus
  requirementIds?: string[]
}

// Builds a deterministic, realistic hybrid-analysis payload. The `finalStatus`
// override lets tests exercise every page state without a backend.
//
// NOTE: `finalStatus` uses the LOWERCASE backend vocabulary
// (completed/failed/waiting_for_human/needs_more_information/
// manual_intervention_required) so the mock stays contract-valid — the runtime
// validator (real path only) would otherwise reject an uppercase value.
export function buildMockAnalysisResponse(options: MockAnalysisOptions = {}): HybridConflictAnalysisResponseDTO {
  const finalStatus: FinalStatus = options.finalStatus ?? 'completed'
  const requirementIds = options.requirementIds?.length
    ? options.requirementIds
    : DEFAULT_REQUIREMENT_IDS

  const isCompleted = finalStatus === 'completed'
  const needsMore = finalStatus === 'needs_more_information'

  return {
    analysis_id: 'ANL-MOCK-2026-0731',
    analyzed_at: isoNow(),
    requirement_ids: requirementIds,
    requirement_count: requirementIds.length,
    final_status: finalStatus,
    error_code: finalStatus === 'failed' ? 'ENGINE_TIMEOUT' : null,
    requires_human_confirmation: finalStatus === 'waiting_for_human',
    semantic_analysis_enabled: true,
    deterministic_result: {
      rule_engine: 'rule-engine@1.4.0',
      spatial_overlap_detected: true,
      matched_rules: ['R-SPATIAL-OVERLAP', 'R-RESPONSIBILITY-GAP'],
    },
    semantic_candidates: [],
    semantic_decisions: isCompleted
      ? [
          {
            left_requirement_id: requirementIds[0],
            right_requirement_id: requirementIds[1],
            relation_type: 'spatial_conflict',
            explanation:
              '两项需求作业空域在市中心医院上空 500 米半径范围内重叠，且均未明确避让该院直升机急救航线，存在空间冲突风险。',
            conflicting_fields: ['area_description', 'jurisdiction_id'],
            confidence: 0.74,
            evidence_refs: [MOCK_EVIDENCE.evidence_id],
            evidence_sufficient: true,
            policy_evidence_refs: [MOCK_EVIDENCE],
            abstained: false,
            abstention_reason: null,
            requires_human_review: false,
            coordination_suggestions: [],
            model_name: 'mock-semantic-model',
            prompt_version: 'v3',
          },
        ]
      : needsMore
        ? [
            {
              left_requirement_id: requirementIds[0],
              right_requirement_id: requirementIds[1],
              relation_type: 'spatial_conflict',
              explanation:
                '初步判断两项需求可能存在空间重叠，但缺少精确的作业坐标与起降点信息，证据不足，无法得出确定性结论。',
              conflicting_fields: ['area_description'],
              confidence: 0.32,
              evidence_refs: [],
              evidence_sufficient: false,
              policy_evidence_refs: [],
              abstained: true,
              abstention_reason: '作业坐标与起降点信息缺失，证据不足以判定空间冲突',
              requires_human_review: true,
              coordination_suggestions: [],
              model_name: 'mock-semantic-model',
              prompt_version: 'v3',
            },
          ]
        : [],
    merged_relations: isCompleted
      ? [
          {
            relation_id: 'REL-MOCK-0001',
            relation_type: 'spatial_conflict',
            requirement_ids: [requirementIds[0], requirementIds[1]],
            conflicting_fields: ['area_description'],
            explanation:
              '两项需求的作业空域在市中心医院上空 500 米半径内重叠，可能相互干扰。',
            severity: 'high',
            confidence: 0.78,
            judgment_source: 'rule_and_llm',
            rule_id: 'R-SPATIAL-OVERLAP',
            evidence_values: ['市中心医院坐标 31.23N,121.47E', '半径 500m'],
            requires_human_review: false,
          },
        ]
      : [],
    issues: isCompleted
      ? [
          {
            issue_id: 'ISS-MOCK-0001',
            relation_type: 'responsibility_conflict',
            requirement_id: requirementIds[1],
            affected_fields: ['department_alias'],
            explanation: '配送需求未指定牵头部门，与巡检需求的责任主体存在交叉，需澄清。',
            severity: 'medium',
            confidence: 0.61,
            judgment_source: 'rule',
            rule_id: 'R-RESPONSIBILITY-GAP',
            evidence_values: null,
            requires_human_review: true,
          },
        ]
      : [],
    dependency_graph: {
      node_ids: requirementIds,
      edges: isCompleted
        ? [
            {
              prerequisite_id: requirementIds[0],
              dependent_id: requirementIds[1],
              reason: '巡检航线划设应先于配送航线，避免空域占用冲突',
              rule_id: 'R-PREREQ-AIRSPACE',
            },
          ]
        : [],
      topological_order: isCompleted ? requirementIds : null,
      cycles: null,
      unordered_reason: isCompleted ? null : '关系未确定，暂无法排序',
    },
    coordination_suggestions: isCompleted
      ? [
          {
            suggestion_id: 'SUG-MOCK-0001',
            suggestion_type: 'clarify_responsibility',
            related_relation_ids: ['REL-MOCK-0001'],
            suggested_action: '请明确两项需求的牵头部门与协同机制，避免责任交叉。',
            responsible_parties: ['区低空协同办', '卫健部门'],
            evidence_refs: [],
            requires_human_confirmation: true,
            generation_source: 'rule',
          },
          {
            suggestion_id: 'SUG-MOCK-0002',
            suggestion_type: 'adjust_spatial_scope',
            related_relation_ids: ['REL-MOCK-0001'],
            suggested_action: '建议将配送航线在医院上空 1 公里范围外绕飞，或错峰作业。',
            responsible_parties: ['空域管理单位'],
            evidence_refs: [MOCK_EVIDENCE.evidence_id],
            requires_human_confirmation: true,
            generation_source: 'llm',
          },
        ]
      : [],
    evidence_review: isCompleted
      ? {
          passed: true,
          findings: ['政策证据引用均带有可追溯定位与适用状态'],
          reviewed_at: isoNow(),
          policy_conflict_without_evidence: false,
          forbidden_claim_detected: false,
          injection_detected: false,
          requires_human_review: false,
          policy_evidence_review: {
            approved: true,
            support_status: 'supported',
            findings: [
              {
                code: 'EVD-ALIGNED',
                severity: 'info',
                message: '引用条款与冲突判断一致',
                evidence_id: 'EVD-MOCK-0001',
              },
            ],
            applicable_count: 1,
            uncertain_count: 0,
            rejected_count: 0,
            rejection_reasons: [],
            requires_human_review: false,
            force_abstention: false,
          },
        }
      : needsMore
        ? {
            passed: false,
            findings: ['存在证据不足的语义判断，已触发回避机制'],
            reviewed_at: isoNow(),
            policy_conflict_without_evidence: false,
            forbidden_claim_detected: false,
            injection_detected: false,
            requires_human_review: true,
            policy_evidence_review: null,
          }
        : null,
    node_traces: [
      {
        node_name: 'ingest_requirements',
        started_at: isoNow(),
        finished_at: isoNow(),
        latency_ms: 38,
        status: 'success',
        input_summary: `接收 ${requirementIds.length} 条需求`,
        output_summary: '需求已规范化',
        tool_records: [],
        llm_calls_delta: 0,
        tool_calls_delta: 0,
        error_code: null,
        retry_count: 0,
      },
      {
        node_name: 'deterministic_conflict_engine',
        started_at: isoNow(),
        finished_at: isoNow(),
        latency_ms: 121,
        status: isCompleted ? 'success' : finalStatus === 'failed' ? 'error' : 'success',
        input_summary: '运行空间/职责/依赖规则',
        output_summary: isCompleted ? '检出 1 项空间冲突、1 项待澄清问题' : '规则校验完成',
        tool_records: [
          {
            tool_name: 'spatial_overlap_check',
            status: 'success',
            input_summary: 'area_description, jurisdiction_id',
            output_summary: 'overlap=true',
            latency_ms: 47,
            error_code: null,
            token_usage: null,
            retry_count: 0,
            started_at: isoNow(),
          },
        ],
        llm_calls_delta: 0,
        tool_calls_delta: 1,
        error_code: finalStatus === 'failed' ? 'ENGINE_TIMEOUT' : null,
        retry_count: finalStatus === 'failed' ? 2 : 0,
      },
      {
        node_name: 'semantic_conflict_analysis',
        started_at: isoNow(),
        finished_at: isoNow(),
        latency_ms: 540,
        status: needsMore ? 'success' : isCompleted ? 'success' : finalStatus === 'failed' ? 'error' : 'success',
        input_summary: '候选冲突对 + 政策证据检索',
        output_summary: isCompleted
          ? '完成 1 项语义判定，附政策证据'
          : needsMore
            ? '证据不足，已回避并标记需人工补充'
            : '等待后续阶段',
        tool_records: [
          {
            tool_name: 'policy_evidence_search',
            status: 'success',
            input_summary: 'spatial_conflict, national',
            output_summary: '命中 1 条适用政策证据',
            latency_ms: 196,
            error_code: null,
            token_usage: {
              prompt_tokens: 312,
              completion_tokens: 88,
              total_tokens: 400,
              call_count: 1,
              model_name: 'mock-semantic-model',
              est_cost_usd: 0.0008,
            },
            retry_count: 0,
            started_at: isoNow(),
          },
        ],
        llm_calls_delta: 1,
        tool_calls_delta: 1,
        error_code: null,
        retry_count: 0,
      },
      {
        node_name: 'merge_and_review',
        started_at: isoNow(),
        finished_at: isoNow(),
        latency_ms: 64,
        status: 'success',
        input_summary: '合并确定性结果与语义结果',
        output_summary: '生成最终结论与人工复核建议',
        tool_records: [],
        llm_calls_delta: 0,
        tool_calls_delta: 0,
        error_code: null,
        retry_count: 0,
      },
    ],
    agent_trace: null,
    revision_count: 0,
    usage: {
      workflow_steps_used: 4,
      llm_calls_used: 1,
      tool_calls_used: 2,
      prompt_tokens: 312,
      completion_tokens: 88,
      total_tokens: 400,
      latency_ms: 763,
      estimated_cost: 0.0008,
      cost_currency: 'CNY',
      cost_is_estimate: true,
    },
    engine_versions: {
      rule_engine: '1.4.0',
      semantic_engine: 'mock-semantic-model',
      policy_evidence: '1.2.0',
    },
    prompt_version: 'v3',
    notes: isCompleted
      ? ['本结果为离线合成数据，仅用于演示工程流程，不代表真实空域判断。']
      : needsMore
        ? ['信息不足，已按诚实边界回避，需补充作业坐标与起降点后重新分析。']
        : null,
  }
}

export function buildMockPolicyEvidence(
  args: SearchPolicyEvidenceArgsDTO,
): PolicyEvidenceOutputDTO {
  return {
    query: args.query,
    evidence: null,
    scores: null,
    has_sufficient_evidence: true,
    status: 'found',
    top_score: 0.82,
    retrieval_mode: 'hybrid',
    policy_evidence: [MOCK_EVIDENCE],
    has_applicable_evidence: true,
    applicability_summary: { applicable: 1, uncertain: 0, rejected: 0 },
  }
}
