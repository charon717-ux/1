import type { AnalysisViewModel } from '../../../types/analysis'
import { EmptyState } from '../shared'

function nodeStatusTone(status: string): string {
  if (status === 'success') return 'status--success'
  if (status === 'error' || status === 'timeout') return 'status--danger'
  return 'status--neutral'
}

export function ExecutionRecord({ analysis }: { analysis: AnalysisViewModel }) {
  if (analysis.nodeTraces.length === 0) {
    return <EmptyState title="暂无执行记录" />
  }
  return (
    <div>
      <ul className="trace-list">
        {analysis.nodeTraces.map((node, index) => (
          <li key={`${node.nodeName}-${index}`}>
            <span className={`trace-list__dot trace-list__dot--${node.status}`} />
            <div>
              <div className="trace-list__title">
                <h3>{node.nodeName}</h3>
                <span className={`status ${nodeStatusTone(node.status)}`}>{node.status}</span>
              </div>
              {node.inputSummary && <p>输入：{node.inputSummary}</p>}
              {node.outputSummary && <p>输出：{node.outputSummary}</p>}
              {node.latencyMs !== null && <small>耗时 {node.latencyMs} 毫秒</small>}
              {node.toolRecords.length > 0 && (
                <div className="tool-list">
                  {node.toolRecords.map((tool, toolIndex) => (
                    <span key={toolIndex}>
                      {tool.toolName} · {tool.status}
                      {tool.latencyMs !== null ? ` · ${tool.latencyMs}ms` : ''}
                    </span>
                  ))}
                </div>
              )}
              <footer>
                LLM Δ{node.llmCallsDelta} · 工具 Δ{node.toolCallsDelta}
                {node.retryCount ? ` · 重试 ${node.retryCount}` : ''}
                {node.errorCode ? ` · ${node.errorCode}` : ''}
              </footer>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
