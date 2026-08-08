import { useState } from 'react'

import { apiMode } from '../../api/client'
import {
  PIPELINE_MAX_REQUIREMENTS,
  PIPELINE_MAX_REQUIREMENT_CHARS,
  splitRequirementBlocks,
} from '../../api/pipeline'
import { REAL_API_SCENARIOS } from '../../fixtures/realApiScenarios'

export interface ComposerInput {
  mode: 'analyze' | 'pipeline'
  scenario: string
  scenarioId: string | null
  requirementIds: string[]
  /** Natural-language requirement blocks for the one-shot pipeline mode. */
  requirements: string[]
  enableSemantic: boolean
  enablePolicy: boolean
  requireHuman: boolean
}

const STARTER_PROMPTS = [
  '汛期河道巡查与医疗物资配送两项无人机任务，作业空域均在市中心医院附近，请核查是否存在空域冲突。',
  '城市治理巡查与桥梁巡检两项需求，作业时段与责任部门存在交叉，请分析依赖与职责冲突。',
]

const REAL_STARTER_PROMPTS = [
  '我们拟开展城市河道无人机巡查。牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。\n\n我们拟开展空气污染无人机巡查。牵头部门是生态环境部门，区域为B区，范围是B区河道沿线，每天1次，交付巡查报告，由生态环境部门处置。',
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
  // Real-mode: scenario selector vs natural-language dialogue.
  const [mode, setMode] = useState<'scenario' | 'dialogue'>('scenario')
  const [selectedScenarioId, setSelectedScenarioId] = useState<string>(
    REAL_API_SCENARIOS[0]?.id ?? '',
  )

  const isReal = apiMode === 'real'
  const dialogueBlocks = splitRequirementBlocks(scenario)
  const overlongBlocks = dialogueBlocks.filter(
    (block) => block.length > PIPELINE_MAX_REQUIREMENT_CHARS,
  )
  const tooManyBlocks = dialogueBlocks.length > PIPELINE_MAX_REQUIREMENTS
  const pipelineBlockInvalid = overlongBlocks.length > 0 || tooManyBlocks

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    if (disabled) return

    if (isReal) {
      if (mode === 'dialogue') {
        if (dialogueBlocks.length === 0) return
        onSubmit({
          mode: 'pipeline',
          scenario: scenario.trim(),
          scenarioId: null,
          requirementIds: [],
          requirements: dialogueBlocks,
          enableSemantic,
          enablePolicy,
          requireHuman,
        })
        return
      }
      const scenarioDef = REAL_API_SCENARIOS.find((s) => s.id === selectedScenarioId)
      if (!scenarioDef) return
      onSubmit({
        mode: 'analyze',
        scenario: scenarioDef.label,
        scenarioId: scenarioDef.id,
        requirementIds: scenarioDef.requirementIds,
        requirements: [],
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
      mode: 'analyze',
      scenario: scenario.trim(),
      scenarioId: null,
      requirementIds: ids,
      requirements: [],
      enableSemantic,
      enablePolicy,
      requireHuman,
    })
  }

  // In real mode the request MUST be a legal structured payload — no free-text
  // ids (which would 400/404) and no free-text disguised as a structured field.
  // The default entry is the scenario selector (kept for the Real E2E flow);
  // the "自然语言对话" tab drives the one-shot pipeline instead.
  if (isReal) {
    const scenarioDef = REAL_API_SCENARIOS.find((s) => s.id === selectedScenarioId)
    return (
      <form className="chat-composer ws-composer" onSubmit={submit}>
        <div className="ws-composer__tabs" role="tablist" aria-label="分析入口">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'scenario'}
            className={mode === 'scenario' ? 'ws-composer__tab is-active' : 'ws-composer__tab'}
            onClick={() => setMode('scenario')}
            disabled={disabled}
          >
            联调场景
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'dialogue'}
            className={mode === 'dialogue' ? 'ws-composer__tab is-active' : 'ws-composer__tab'}
            onClick={() => setMode('dialogue')}
            disabled={disabled}
          >
            自然语言对话
          </button>
        </div>

        {mode === 'scenario' ? (
          <>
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
          </>
        ) : (
          <>
            <label htmlFor="ws-pipeline-text">用自然语言描述需求（一条龙）</label>
            <textarea
              id="ws-pipeline-text"
              value={scenario}
              maxLength={PIPELINE_MAX_REQUIREMENTS * PIPELINE_MAX_REQUIREMENT_CHARS + 40}
              rows={5}
              placeholder="用自然语言描述一个或多个部门的需求，多个需求用空行分隔。系统将自动：抽取结构化需求 → 混合冲突分析 → 检索政策证据 → 可导出 Word/Excel 报告。"
              onChange={(event) => setScenario(event.target.value)}
            />
            <p className="ws-composer__hint">
              已识别需求块：<strong>{dialogueBlocks.length}</strong> 条
              {dialogueBlocks.length < 2 ? '（两条及以上才会执行跨部门冲突与政策证据检索）' : ''}
              {tooManyBlocks && `（最多 ${PIPELINE_MAX_REQUIREMENTS} 条）`}
              {overlongBlocks.length > 0 &&
                `（单条需求超过 ${PIPELINE_MAX_REQUIREMENT_CHARS} 字符：第 ${overlongBlocks
                  .map((block) => dialogueBlocks.indexOf(block) + 1)
                  .join('、')} 条）`}
            </p>
            {!scenario.trim() && (
              <div className="starter-prompts" aria-label="对话示例">
                <span>可以从这些需求开始</span>
                <div>
                  {REAL_STARTER_PROMPTS.map((prompt) => (
                    <button
                      type="button"
                      key={prompt.slice(0, 24)}
                      onClick={() => setScenario(prompt)}
                      disabled={disabled}
                    >
                      水务 + 环保 双部门巡查
                    </button>
                  ))}
                </div>
              </div>
            )}

            <fieldset className="ws-composer__options">
              <legend>分析选项</legend>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={enableSemantic}
                  onChange={(event) => setEnableSemantic(event.target.checked)}
                />
                语义冲突分析
              </label>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={enablePolicy}
                  onChange={(event) => setEnablePolicy(event.target.checked)}
                />
                政策证据检索
              </label>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={requireHuman}
                  onChange={(event) => setRequireHuman(event.target.checked)}
                />
                要求人工确认
              </label>
            </fieldset>

            <footer>
              <small>真实后端 · 单轮抽取 · 缺省字段标记待人工确认 · 请勿填写真实敏感信息</small>
              <button
                type="submit"
                className="button button--primary"
                disabled={disabled || dialogueBlocks.length === 0 || pipelineBlockInvalid}
              >
                开始一条龙分析 <span aria-hidden="true">↗</span>
              </button>
            </footer>
          </>
        )}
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
