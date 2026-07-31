import type { AnalysisViewModel } from '../../../types/analysis'
import { CardList, EvidenceCard } from '../cards'

export function PolicyEvidenceView({ analysis }: { analysis: AnalysisViewModel }) {
  const evidenceMap = new Map<string, (typeof analysis.semanticDecisions)[number]['policyEvidenceRefs'][number]>()
  for (const decision of analysis.semanticDecisions) {
    for (const evidence of decision.policyEvidenceRefs) {
      evidenceMap.set(evidence.evidenceId, evidence)
    }
  }
  const evidence = [...evidenceMap.values()]
  const review = analysis.evidenceReview

  return (
    <div className="ws-section-stack">
      {review && (
        <div className={`ws-evidence-review ws-evidence-review--${review.passed ? 'pass' : 'warn'}`}>
          <strong>证据复核：{review.passed ? '通过' : '未通过'}</strong>
          <p>
            适用 {review.applicableCount} · 不确定 {review.uncertainCount} · 驳回 {review.rejectedCount}
          </p>
          {review.findings.map((finding, index) => (
            <small key={index}>{finding}</small>
          ))}
          {review.requiresHumanReview && <span className="manual-tag">需人工复核</span>}
        </div>
      )}

      <section>
        <h3 className="ws-section-title">引用的政策证据（{evidence.length}）</h3>
        {evidence.length > 0 ? (
          <CardList>
            {evidence.map((item) => (
              <EvidenceCard key={item.evidenceId} evidence={item} />
            ))}
          </CardList>
        ) : (
          <p className="muted">
            {analysis.finalStatus === 'NEEDS_MORE_INFORMATION'
              ? '因证据不足，相关语义判断已回避，本次未引用政策证据。'
              : '本次分析未引用政策证据。'}
          </p>
        )}
      </section>
    </div>
  )
}
