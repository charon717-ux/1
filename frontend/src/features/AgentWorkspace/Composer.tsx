import { useState } from 'react'

import { apiMode } from '../../api/client'
import { REAL_API_SCENARIOS } from '../../fixtures/realApiScenarios'

export interface ComposerInput {
  scenario: string
  scenarioId: string | null
  requirementIds: string[]
  enableSemantic: boolean
  enablePolicy: boolean
  requireHuman: boolean
}

const STARTER_PROMPTS = [
  '汛期河道巡查与医疗物资配送两项无人机任务，作业空域均在市中心医院附近，请核查是否存在空域冲突。',
  '城市治理巡查与桥梁巡检两项需求，作业时段与责任部门存在交叉，请分析依赖与职责冲突。',
]

export function Composer({
  onSubmit,
  disabled,
}: {
  onSubmit: (input: ComposerInput) => void
  disabled: boolean
}) {
  const [scenario, setScenario] = useState('')
  const [requirementIds, setRequirementIds] = useState('')
  const [enableSemantic, setEnableSemantic] = useState(true)
  const [enablePolicy, setEnablePolicy] = useState(true)
  const [requireHuman, setRequireHuman] = useState(true)
  // Real-mode scenario selector state.
  const [selectedScenarioId, setSelectedScenarioId] = useState<string>(
    REAL_API_SCENARIOS[0]?.id ?? '',
  )

  const isReal = apiMode === 'real'

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    if (disabled) return

    if (isReal) {
      const scenarioDef = REAL_API_SCENARIOS.find((s) => s.id === selectedScenarioId)
      if (!scenarioDef) return
      onSubmit({
        scenario: scenarioDef.label,
        scenarioId: scenarioDef.id,
        requirementIds: scenarioDef.requirementIds,
        enableSemantic: scenarioDef.enableSemanticAnalysis,
        enablePolicy: scenarioDef.enablePolicyEvidence,
        requireHuman: scenarioDef.requireHumanConfirmation,
      })
      return
    }

    const ids = requirementIds
      .split(/[\s,，、]+/)
      .map((value) => value.trim())
      .filter(Boolean)
    onSubmit({
      scenario: scenario.trim(),
      scenarioId: null,
      requirementIds: ids,
      enableSemantic,
      enablePolicy,
      requireHuman,
    })
  }

  // In real mode the request MUST be a legal structured payload — no free-text
  // ids (which would 400/404) and no free-text disguised as a structured field.
  if (isReal) {
    const scenarioDef = REAL_API_SCENARIOS.find((s) => s.id === selectedScenarioId)
    return (
      <form className="chat-composer ws-composer" onSubmit={submit}>
        <label htmlFor="ws-scenario-select">联调场景（真实后端）</label>
        <select
          id="ws-scenario-select"
          value={selectedScenarioId}
          onChange={(event) => setSelectedScenarioId(event.target.value)}
          disabled={disabled}
        >
          {REAL_API_SCENARIOS.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>
        {scenarioDef && <p className="ws-composer__hint">{scenarioDef.description}</p>}
        {scenarioDef && (
          <p className="ws-composer__hint ws-composer__ids">
            需求 ID：{scenarioDef.requirementIds[0]}、{scenarioDef.requirementIds[1]}
          </p>
        )}

        <fieldset className="ws-composer__options">
          <legend>分析选项</legend>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={scenarioDef?.enableSemanticAnalysis ?? false}
              readOnly
              disabled
            />
            语义冲突分析（由场景固定）
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={scenarioDef?.enablePolicyEvidence ?? false}
              readOnly
              disabled
            />
            政策证据检索（由场景固定）
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={scenarioDef?.requireHumanConfirmation ?? false}
              readOnly
              disabled
            />
            要求人工确认（由场景固定）
          </label>
        </fieldset>

        <footer>
          <small>真实后端 · Fake Provider · 未调用付费模型</small>
          <button type="submit" className="button button--primary" disabled={disabled}>
            开始混合冲突分析 <span aria-hidden="true">↗</span>
          </button>
        </footer>
      </form>
    )
  }

  return (
    <form className="chat-composer ws-composer" onSubmit={submit}>
      <label htmlFor="ws-scenario">需求场景描述</label>
      <textarea
        id="ws-scenario"
        value={scenario}
        maxLength={4000}
        rows={4}
        placeholder="描述需要核查的低空需求场景，例如：两项无人机任务作业空域重叠……"
        onChange={(event) => setScenario(event.target.value)}
      />

      <label htmlFor="ws-ids">需求 ID（可选，留空使用演示 ID）</label>
      <input
        id="ws-ids"
        value={requirementIds}
        placeholder="REQ-2026-001, REQ-2026-002"
        onChange={(event) => setRequirementIds(event.target.value)}
      />

      <fieldset className="ws-composer__options">
        <legend>分析选项</legend>
        <label className="checkbox-label">
          <input type="checkbox" checked={enableSemantic} onChange={(event) => setEnableSemantic(event.target.checked)} />
          语义冲突分析
        </label>
        <label className="checkbox-label">
          <input type="checkbox" checked={enablePolicy} onChange={(event) => setEnablePolicy(event.target.checked)} />
          政策证据检索
        </label>
        <label className="checkbox-label">
          <input type="checkbox" checked={requireHuman} onChange={(event) => setRequireHuman(event.target.checked)} />
          要求人工确认
        </label>
      </fieldset>

      {!scenario.trim() && (
        <div className="starter-prompts" aria-label="场景示例">
          <span>可以从这些场景开始</span>
          <div>
            {STARTER_PROMPTS.map((prompt) => (
              <button
                type="button"
                key={prompt}
                onClick={() => setScenario(prompt)}
                disabled={disabled}
              >
                {prompt.slice(0, 18)}…
              </button>
            ))}
          </div>
        </div>
      )}

      <footer>
        <small>请勿填写真实敏感信息 · 工程演示数据</small>
        <button type="submit" className="button button--primary" disabled={disabled}>
          开始混合冲突分析 <span aria-hidden="true">↗</span>
        </button>
      </footer>
    </form>
  )
}
