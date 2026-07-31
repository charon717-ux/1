import type { AnalysisViewModel } from '../../../types/analysis'
import { CardList, DependencyView, IssueCard, RelationCard } from '../cards'

export function ConflictDependencyView({ analysis }: { analysis: AnalysisViewModel }) {
  return (
    <div className="ws-section-stack">
      <section>
        <h3 className="ws-section-title">冲突关系（{analysis.relations.length}）</h3>
        {analysis.relations.length > 0 ? (
          <CardList>
            {analysis.relations.map((relation) => (
              <RelationCard key={relation.relationId} relation={relation} />
            ))}
          </CardList>
        ) : (
          <p className="muted">未检出合并后的冲突关系（可能由于信息不足，或确实无冲突）。</p>
        )}
      </section>

      <section>
        <h3 className="ws-section-title">待澄清问题（{analysis.issues.length}）</h3>
        {analysis.issues.length > 0 ? (
          <CardList>
            {analysis.issues.map((issue) => (
              <IssueCard key={issue.issueId} issue={issue} />
            ))}
          </CardList>
        ) : (
          <p className="muted">未检出待澄清问题。</p>
        )}
      </section>

      <section>
        <h3 className="ws-section-title">依赖关系</h3>
        <DependencyView dependency={analysis.dependency} />
      </section>
    </div>
  )
}
