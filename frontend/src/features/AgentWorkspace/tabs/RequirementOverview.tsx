import type { AnalysisViewModel, RelationSeverity } from '../../../types/analysis'
import { SEVERITY_ORDER } from '../../../types/analysis'
import { CardList, type RequirementSummary, RequirementCard } from '../cards'
import { EmptyState } from '../shared'

function buildSummaries(analysis: AnalysisViewModel): RequirementSummary[] {
  const map = new Map<string, RequirementSummary>()
  const names = new Map(analysis.requirementIds.map((id, index) => [id, `任务${index + 1}`]))
  const ensure = (id: string): RequirementSummary => {
    let summary = map.get(id)
    if (!summary) {
      summary = {
        requirementId: id,
        displayName: names.get(id) ?? '相关任务',
        relationCount: 0,
        issueCount: 0,
        maxSeverity: null,
        requiresHumanReview: false,
      }
      map.set(id, summary)
    }
    return summary
  }
  const bumpSeverity = (current: RelationSeverity | null, next: RelationSeverity): RelationSeverity =>
    current === null || SEVERITY_ORDER[next] > SEVERITY_ORDER[current] ? next : current

  for (const relation of analysis.relations) {
    for (const id of relation.requirementIds) {
      const summary = ensure(id)
      summary.relationCount += 1
      summary.maxSeverity = bumpSeverity(summary.maxSeverity, relation.severity)
      if (relation.requiresHumanReview) summary.requiresHumanReview = true
    }
  }
  for (const issue of analysis.issues) {
    const summary = ensure(issue.requirementId)
    summary.issueCount += 1
    summary.maxSeverity = bumpSeverity(summary.maxSeverity, issue.severity)
    if (issue.requiresHumanReview) summary.requiresHumanReview = true
  }
  return [...map.values()]
}

export function RequirementOverview({ analysis }: { analysis: AnalysisViewModel }) {
  const summaries = buildSummaries(analysis)
  if (summaries.length === 0) {
    return <EmptyState title="暂无需求信息" hint="分析未返回需求标识。" />
  }
  return (
    <div>
      <p className="muted">以下需求参与本次混合冲突分析，冲突关系与待澄清问题按需求聚合展示。</p>
      <CardList>
        {summaries.map((summary) => (
          <RequirementCard key={summary.requirementId} summary={summary} />
        ))}
      </CardList>
    </div>
  )
}
