// Legal integration scenarios for the REAL backend (VITE_API_MODE=real).
//
// These are *local-integration samples*: each defines a fully-structured
// `POST /api/requirement-relations/analyze-hybrid` request (valid UUID
// requirement ids + analysis flags). They contain NO free-text disguised as a
// structured payload — the requirement ids and flags are explicit and stable.
//
// The UUIDs here MUST match the requirements seeded by
// `scripts/run_e2e_backend.py` (and any manual local backend used for testing),
// otherwise the backend returns 404 (unknown id) or 400 (malformed id).
//
// They are intentionally NOT used in mock mode; in mock mode the Composer keeps
// the F1 free-text behaviour.

export interface RealApiScenario {
  id: string
  label: string
  description: string
  requirementIds: [string, string]
  enableSemanticAnalysis: boolean
  enablePolicyEvidence: boolean
  requireHumanConfirmation: boolean
}

// Stable UUIDs shared with the E2E backend harness seeder.
export const REAL_API_SCENARIOS: RealApiScenario[] = [
  {
    id: 'deterministic-conflict',
    label: '确定性冲突（基线）',
    description:
      '两条高度相似的河道巡查需求，确定性规则应能检出重复/空间冲突，并返回可追溯的证据值。',
    requirementIds: [
      '00000000-0000-0000-0000-000000008001',
      '00000000-0000-0000-0000-000000008002',
    ],
    enableSemanticAnalysis: false,
    enablePolicyEvidence: false,
    requireHumanConfirmation: true,
  },
  {
    id: 'no-conflict',
    label: '无冲突（差异需求）',
    description: '两条差异明显、职责不交叉的需求，用于验证“无关系/信息不足”类的诚实结论。',
    requirementIds: [
      '00000000-0000-0000-0000-000000008003',
      '00000000-0000-0000-0000-000000008004',
    ],
    enableSemanticAnalysis: false,
    enablePolicyEvidence: false,
    requireHumanConfirmation: true,
  },
  {
    id: 'info-insufficient',
    label: '信息不足（语义层）',
    description:
      '启用语义层（Fake Provider），用于验证证据不足时系统按诚实边界回避并标记需人工补充。',
    requirementIds: [
      '00000000-0000-0000-0000-000000008005',
      '00000000-0000-0000-0000-000000008006',
    ],
    enableSemanticAnalysis: true,
    enablePolicyEvidence: false,
    requireHumanConfirmation: true,
  },
  {
    id: 'needs-human-review',
    label: '需人工复核',
    description:
      '要求人工确认，验证工作流在存在复核项时返回 waiting_for_human 类状态与复核建议。',
    requirementIds: [
      '00000000-0000-0000-0000-000000008007',
      '00000000-0000-0000-0000-000000008008',
    ],
    enableSemanticAnalysis: true,
    enablePolicyEvidence: false,
    requireHumanConfirmation: true,
  },
  {
    id: 'policy-evidence-real',
    label: '政策证据（真实后端）',
    description:
      '开启政策证据检索，验证真实 FastAPI 政策端点（版本列表/单版本/适用性）经 Vite 代理被真实调用，且未使用 page.route 伪造。',
    requirementIds: [
      '00000000-0000-0000-0000-000000008001',
      '00000000-0000-0000-0000-000000008002',
    ],
    enableSemanticAnalysis: false,
    enablePolicyEvidence: true,
    requireHumanConfirmation: true,
  },
]

export function findRealApiScenario(id: string): RealApiScenario | undefined {
  return REAL_API_SCENARIOS.find((scenario) => scenario.id === id)
}
