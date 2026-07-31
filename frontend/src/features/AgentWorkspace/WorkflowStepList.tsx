import type { FinalStatus } from '../../types/analysis'
import type { NodeTraceViewModel } from '../../types/trace'

const PIPELINE: Array<{ key: string; label: string }> = [
  { key: 'ingest_requirements', label: '接收需求' },
  { key: 'deterministic_conflict_engine', label: '确定性冲突引擎' },
  { key: 'semantic_conflict_analysis', label: '语义冲突分析' },
  { key: 'merge_and_review', label: '合并与复核' },
]

type StepState = 'done' | 'active' | 'pending' | 'error'

export function WorkflowStepList({
  traces,
  finalStatus,
  busy,
}: {
  traces: NodeTraceViewModel[]
  finalStatus: FinalStatus | null
  busy: boolean
}) {
  const traceMap = new Map(traces.map((trace) => [trace.nodeName, trace]))

  const steps = PIPELINE.map((step, index) => {
    const trace = traceMap.get(step.key)
    let state: StepState
    let detail: string
    let latency: number | null = null
    let toolCount = 0
    if (trace) {
      state = trace.status === 'error' ? 'error' : 'done'
      detail = trace.outputSummary ?? '已完成'
      latency = trace.latencyMs
      toolCount = trace.toolRecords.length
    } else if (busy) {
      state = 'active'
      detail = '进行中…'
    } else if (finalStatus === 'FAILED') {
      state = 'error'
      detail = '未完成'
    } else {
      state = 'done'
      detail = '已完成'
    }
    return { ...step, index, state, detail, latency, toolCount }
  })

  return (
    <section className="ws-pipeline" aria-label="分析工作流">
      <header className="ws-pipeline__header">
        <strong>分析工作流</strong>
        <span>确定性阶段 + 语义模型</span>
      </header>
      <ol className="ws-pipeline__steps">
        {steps.map((step) => (
          <li key={step.key} className={`ws-pipeline-step ws-pipeline-step--${step.state}`}>
            <span className="ws-pipeline-step__index">
              {step.state === 'done' ? '✓' : step.state === 'error' ? '!' : String(step.index + 1).padStart(2, '0')}
            </span>
            <div>
              <strong>{step.label}</strong>
              <small>{step.detail}</small>
              {step.latency !== null && (
                <span className="ws-pipeline-step__latency">{step.latency} 毫秒</span>
              )}
              {step.toolCount > 0 && (
                <span className="ws-pipeline-step__tools">{step.toolCount} 个工具调用</span>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}
