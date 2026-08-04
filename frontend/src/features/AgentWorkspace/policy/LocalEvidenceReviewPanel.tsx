import { useMemo, useState } from 'react'

import type { AnalysisRun, AnalysisSession, ReviewDecision, ReviewType } from '../../../state/sessionTypes'

// Local-only human review layered on top of system results. It reuses the
// F2.3 `HumanReviewRecord` (persistenceScope: 'local_browser',
// backendWriteStatus: 'not_supported') — it NEVER writes back to the backend
// and is restored from IndexedDB on refresh.
const LOCAL_CONFIG: Record<ReviewType, { title: string; prompt: string; decisions: Array<{ value: ReviewDecision; label: string }> }> = {
  evidence_review: {
    title: '证据复核',
    prompt: '复核记录不会改写原始证据适用性或系统结论，仅作为本地附加层保存。',
    decisions: [
      { value: 'confirmed', label: '确认' },
      { value: 'rejected', label: '驳回' },
      { value: 'deferred', label: '暂缓' },
    ],
  },
  relation_review: {
    title: '关系复核',
    prompt: '复核记录是本地附加层，不会修改原版本关系类型。',
    decisions: [
      { value: 'confirmed', label: '确认' },
      { value: 'rejected', label: '驳回' },
      { value: 'returned_for_revision', label: '退回补充' },
    ],
  },
  // Unused here but required for the Record type.
  confirmation: { title: '人工复核', prompt: '', decisions: [] },
  information_supplement: { title: '补充信息', prompt: '', decisions: [] },
  manual_intervention: { title: '人工处理', prompt: '', decisions: [] },
}

export function LocalEvidenceReviewPanel({
  session,
  run,
  reviewType,
  relatedEvidenceIds,
  relatedRelationIds,
  onRecord,
}: {
  session: AnalysisSession
  run: AnalysisRun
  reviewType: 'evidence_review' | 'relation_review'
  relatedEvidenceIds: string[]
  relatedRelationIds: string[]
  onRecord: (input: { reviewType: ReviewType; decision: ReviewDecision; comment: string }) => void
}) {
  const config = LOCAL_CONFIG[reviewType]
  const [comment, setComment] = useState('')

  const history = useMemo(
    () =>
      session.reviewRecords
        .filter((record) => record.runId === run.runId && record.reviewType === reviewType)
        .filter((record) => {
          if (relatedEvidenceIds.length === 0 && relatedRelationIds.length === 0) return true
          const evMatch = relatedEvidenceIds.some((id) => record.relatedEvidenceIds.includes(id))
          const relMatch = relatedRelationIds.some((id) => record.relatedRelationIds.includes(id))
          return evMatch || relMatch
        })
        .sort((a, b) => b.createdAt.localeCompare(a.createdAt)),
    [session.reviewRecords, run.runId, reviewType, relatedEvidenceIds, relatedRelationIds],
  )

  const save = (decision: ReviewDecision) => {
    onRecord({ reviewType, decision, comment })
    setComment('')
  }

  return (
    <section className="ws-human-review pe-local-review" aria-label={config.title}>
      <div className="ws-local-review-badge">本地复核记录，尚未写回后端。</div>
      <h4>{config.title}</h4>
      <p className="pe-local-review__prompt">{config.prompt}</p>
      <label>
        处理意见
        <textarea value={comment} onChange={(event) => setComment(event.target.value)} maxLength={2000} />
      </label>
      <div className="ws-human-review__actions">
        {config.decisions.map((option) => (
          <button key={option.value} type="button" onClick={() => save(option.value)}>
            {option.label}
          </button>
        ))}
      </div>
      {history.length > 0 && (
        <div className="ws-review-history">
          <h5>本地审核历史</h5>
          {history.map((record) =>
            record.corrupted ? (
              <article key={record.reviewId} className="ws-review-corrupted">
                该复核记录数据已损坏，已隔离，不影响其他记录。
              </article>
            ) : (
              <article key={record.reviewId}>
                <strong>{record.decision}</strong>
                <span>{new Date(record.createdAt).toLocaleString()}</span>
                {record.comment && <p>{record.comment}</p>}
              </article>
            ),
          )}
        </div>
      )}
    </section>
  )
}
