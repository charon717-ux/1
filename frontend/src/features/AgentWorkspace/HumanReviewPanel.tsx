import { useMemo, useState } from 'react'

import type { AnalysisRun, AnalysisSession, ReviewDecision, ReviewType } from '../../state/sessionTypes'
import type { AnalysisViewModel } from '../../types/analysis'

const REVIEW_CONFIG: Record<ReviewType, { title: string; prompt: string; scopeNote?: string; decisions: Array<{ value: ReviewDecision; label: string }> }> = {
  confirmation: { title: '人工复核', prompt: '请记录确认、驳回、退回补充或暂缓处理的意见。', decisions: [{ value: 'confirmed', label: '确认' }, { value: 'rejected', label: '驳回' }, { value: 'returned_for_revision', label: '退回补充' }, { value: 'deferred', label: '暂缓处理' }] },
  information_supplement: {
    title: '补充信息',
    prompt: '补充内容仅保存于当前浏览器；当前 Hybrid 请求 Schema 不接收自由文本补充。',
    scopeNote: '重新分析将仅发送原始结构化请求（需求标识与语义/政策/确认开关）；补充字段名、补充内容、处理意见仅保存在本地，不会写回后端需求库。',
    decisions: [{ value: 'information_added', label: '保存补充' }, { value: 'deferred', label: '稍后补充' }],
  },
  manual_intervention: {
    title: '人工处理记录',
    prompt: '请记录安全阻断、工具失败、契约问题或其他人工处理情况。',
    scopeNote: '“重新执行分析”会创建新运行，原运行保持 manual_intervention_required；本地处理记录仅作审计，不解除后端安全阻断。',
    decisions: [{ value: 'confirmed', label: '已检查' }, { value: 'deferred', label: '待外部处理' }, { value: 'information_added', label: '问题已解除' }, { value: 'unresolved', label: '无法处理' }],
  },
  evidence_review: { title: '证据复核', prompt: '复核记录不会改写原始证据适用性或系统结论。', decisions: [{ value: 'confirmed', label: '确认' }, { value: 'rejected', label: '驳回' }, { value: 'deferred', label: '暂缓' }] },
  relation_review: { title: '关系复核', prompt: '复核记录是本地附加层，不会修改原关系类型。', decisions: [{ value: 'confirmed', label: '确认' }, { value: 'rejected', label: '驳回' }, { value: 'returned_for_revision', label: '退回补充' }] },
}

function reviewType(run: AnalysisRun, analysis: AnalysisViewModel | null): ReviewType | null {
  if (run.status === 'waiting_for_human' || analysis?.requiresHumanConfirmation) return 'confirmation'
  if (run.status === 'needs_more_information') return 'information_supplement'
  if (run.status === 'manual_intervention_required') return 'manual_intervention'
  return null
}

export function HumanReviewPanel({ session, run, analysis, onRecord }: { session: AnalysisSession; run: AnalysisRun; analysis: AnalysisViewModel | null; onRecord: (input: { reviewType: ReviewType; decision: ReviewDecision; comment: string; supplementalInformation?: { requirementId: string | null; fieldName: string; value: string; note: string } }) => void }) {
  const type = reviewType(run, analysis)
  const config = type ? REVIEW_CONFIG[type] : null
  const [comment, setComment] = useState('')
  const [fieldName, setFieldName] = useState('')
  const [value, setValue] = useState('')
  const history = useMemo(() => session.reviewRecords.filter((record) => record.runId === run.runId).sort((a, b) => b.createdAt.localeCompare(a.createdAt)), [session.reviewRecords, run.runId])
  if (!type || !config) return null
  const save = (decision: ReviewDecision) => {
    onRecord({ reviewType: type, decision, comment, supplementalInformation: type === 'information_supplement' ? { requirementId: analysis?.requirementIds[0] ?? null, fieldName: fieldName.trim(), value: value.trim(), note: comment.trim() } : undefined })
    setComment('')
    setFieldName('')
    setValue('')
  }
  return <section className="ws-human-review" aria-label={config.title}>
    <div className="ws-local-review-badge">本地复核记录，尚未写回后端。</div>
    <h2>{config.title}</h2><p>{config.prompt}</p>
    {config.scopeNote && <p className="ws-review-scope">{config.scopeNote}</p>}
    {type === 'information_supplement' && <><label>缺失字段<input value={fieldName} onChange={(event) => setFieldName(event.target.value)} placeholder="例如：area_description" /></label><label>补充说明<textarea value={value} onChange={(event) => setValue(event.target.value)} maxLength={2000} /></label></>}
    <label>处理意见<textarea value={comment} onChange={(event) => setComment(event.target.value)} maxLength={2000} /></label>
    <div className="ws-human-review__actions">{config.decisions.map((option) => <button key={option.value} type="button" onClick={() => save(option.value)}>{option.label}</button>)}</div>
    {history.length > 0 && <div className="ws-review-history"><h3>本地审核历史</h3>{history.map((record) => record.corrupted
      ? <article key={record.reviewId} className="ws-review-corrupted">该复核记录数据已损坏，已隔离，不影响其他记录。</article>
      : <article key={record.reviewId}><strong>{record.decision}</strong><span>{new Date(record.createdAt).toLocaleString()}</span>{record.comment && <p>{record.comment}</p>}{record.supplementalInformation?.value && <p>补充：{record.supplementalInformation.value}</p>}</article>)}</div>}
  </section>
}
