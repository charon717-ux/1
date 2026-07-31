import type { AnalysisViewModel } from '../../../types/analysis'
import { finalStatusLabel } from '../../../types/analysis'
import { CardList } from '../cards'
import { EmptyState, StatusPill } from '../shared'

function formatLatency(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} 秒` : `${ms} 毫秒`
}

function formatCost(analysis: AnalysisViewModel): string | null {
  const { usage } = analysis
  if (usage.estimatedCost === null) return null
  const currency = usage.costCurrency ?? 'CNY'
  const symbol = currency === 'CNY' ? '¥' : currency === 'USD' ? '$' : ''
  return `${usage.costIsEstimate ? '约 ' : ''}${symbol}${usage.estimatedCost.toFixed(4)}（估算）`
}

export function AnalysisSummary({ analysis }: { analysis: AnalysisViewModel }) {
  if (!analysis) return <EmptyState title="暂无概览" />

  const stats: Array<{ label: string; value: string | number }> = [
    { label: '需求数量', value: analysis.requirementCount },
    { label: '冲突关系', value: analysis.relations.length },
    { label: '待澄清问题', value: analysis.issues.length },
    { label: '协调建议', value: analysis.coordinationSuggestions.length },
    { label: '语义判定', value: analysis.semanticDecisions.length },
    { label: '修订次数', value: analysis.revisionCount },
  ]

  const cost = formatCost(analysis)

  return (
    <div className="ws-summary">
      <div className="ws-summary__status">
        <StatusPill
          label={finalStatusLabel(analysis.finalStatus)}
          tone={analysis.finalStatus === 'completed' ? 'success' : analysis.finalStatus === 'failed' || analysis.finalStatus === 'manual_intervention_required' ? 'danger' : 'warning'}
        />
        <span className="muted">分析编号 {analysis.analysisId}</span>
      </div>

      <dl className="summary-grid">
        {stats.map((item) => (
          <div key={item.label}>
            <dt>{item.label}</dt>
            <dd>{item.value}</dd>
          </div>
        ))}
      </dl>

      <h3 className="ws-section-title">资源消耗</h3>
      <dl className="summary-grid">
        <div>
          <dt>总耗时</dt>
          <dd>{formatLatency(analysis.usage.latencyMs)}</dd>
        </div>
        <div>
          <dt>工作流步数</dt>
          <dd>{analysis.usage.workflowStepsUsed}</dd>
        </div>
        <div>
          <dt>LLM 调用</dt>
          <dd>{analysis.usage.llmCallsUsed}</dd>
        </div>
        <div>
          <dt>工具调用</dt>
          <dd>{analysis.usage.toolCallsUsed}</dd>
        </div>
        <div>
          <dt>Token 总量</dt>
          <dd>{analysis.usage.totalTokens !== null ? analysis.usage.totalTokens.toLocaleString() : '—'}</dd>
        </div>
        <div>
          <dt>预估成本</dt>
          <dd>{cost ?? '—'}</dd>
        </div>
      </dl>

      {analysis.engineVersions && (
        <>
          <h3 className="ws-section-title">引擎版本</h3>
          <dl className="summary-grid">
            {Object.entries(analysis.engineVersions).map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </>
      )}

      {analysis.notes && analysis.notes.length > 0 && (
        <>
          <h3 className="ws-section-title">说明</h3>
          <CardList>
            {analysis.notes.map((note, index) => (
              <div key={index} className="ws-note">
                {note}
              </div>
            ))}
          </CardList>
        </>
      )}
    </div>
  )
}
