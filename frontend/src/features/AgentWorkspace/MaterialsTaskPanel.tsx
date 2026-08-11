import { useEffect, useMemo, useState } from 'react'

import {
  getIndexedKnowledgeDocuments,
  type IndexedKnowledgeDocument,
} from '../../api/knowledgeDocuments'
import type { AnalysisSession } from '../../state/sessionTypes'

function formatSessionDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? ''
    : date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' })
}

export function MaterialsTaskPanel({
  sessions,
  currentSessionId,
  onCreate,
  onSelect,
  onOpenFiles,
  currentJurisdiction,
  referencedDocumentIds,
}: {
  sessions: AnalysisSession[]
  currentSessionId: string
  onCreate: () => void
  onSelect: (sessionId: string) => void
  onOpenFiles?: () => void
  currentJurisdiction?: string | null
  referencedDocumentIds: string[]
}) {
  const [knowledgeDocuments, setKnowledgeDocuments] = useState<IndexedKnowledgeDocument[]>([])
  const [knowledgeTotal, setKnowledgeTotal] = useState(0)
  const [knowledgeError, setKnowledgeError] = useState(false)
  const [showAllKnowledge, setShowAllKnowledge] = useState(false)

  useEffect(() => {
    let active = true
    void getIndexedKnowledgeDocuments()
      .then((result) => {
        if (!active) return
        setKnowledgeDocuments(result.items)
        setKnowledgeTotal(result.total)
        setKnowledgeError(false)
      })
      .catch(() => {
        if (!active) return
        setKnowledgeDocuments([])
        setKnowledgeTotal(0)
        setKnowledgeError(true)
      })
    return () => { active = false }
  }, [])

  const referenced = useMemo(() => new Set(referencedDocumentIds), [referencedDocumentIds])
  const sortedKnowledge = useMemo(() => [...knowledgeDocuments].sort((left, right) => {
    const leftRank = referenced.has(left.documentId) ? 0 : left.jurisdictionId === currentJurisdiction ? 1 : 2
    const rightRank = referenced.has(right.documentId) ? 0 : right.jurisdictionId === currentJurisdiction ? 1 : 2
    if (leftRank !== rightRank) return leftRank - rightRank
    return left.title.localeCompare(right.title, 'zh-CN')
  }), [currentJurisdiction, knowledgeDocuments, referenced])
  const visibleKnowledge = showAllKnowledge ? sortedKnowledge : sortedKnowledge.slice(0, 6)
  return (
    <aside className="materials-panel" aria-label="材料与任务">
      <div className="workspace-rail-title">
        <h2>材料与任务</h2>
        <button type="button" onClick={onCreate}>新建任务</button>
      </div>

      <section className="materials-panel__files" aria-labelledby="selected-files-title">
        <header>
          <strong id="selected-files-title">已选文件</strong>
          <button type="button" onClick={onOpenFiles}>＋ 添加</button>
        </header>
        <div className="materials-panel__empty">
          <span aria-hidden="true">□</span>
          <p>当前任务尚未选择文件</p>
        </div>
        <button type="button" className="materials-panel__all" onClick={onOpenFiles}>查看全部文件</button>
      </section>

      <section className="materials-panel__knowledge" aria-labelledby="knowledge-library-title">
        <header>
          <strong id="knowledge-library-title">政策知识库</strong>
          <span>{knowledgeTotal} 份</span>
        </header>
        {knowledgeError ? <p className="materials-panel__knowledge-muted">暂时无法读取已索引政策文件。</p>
          : visibleKnowledge.length === 0 ? <p className="materials-panel__knowledge-muted">当前未读取到已索引政策文件。</p>
          : <ul>
            {visibleKnowledge.map((document) => (
              <li key={document.documentId} data-testid={`knowledge-document-${document.documentId}`}>
                <span className="materials-panel__knowledge-mark" aria-hidden="true">政</span>
                <div>
                  <strong>{document.title}</strong>
                  <small>{jurisdictionLabel(document.jurisdictionId)} · {document.version}</small>
                  <em>{document.documentType === 'policy_interpretation' ? '政策解读' : '政策文件'} · 已索引</em>
                </div>
                {referenced.has(document.documentId) && <b>本轮引用</b>}
              </li>
            ))}
          </ul>}
        {knowledgeTotal > 6 && <button type="button" className="materials-panel__all" onClick={() => setShowAllKnowledge((value) => !value)}>{showAllKnowledge ? '收起政策文件' : '查看全部政策文件'}</button>}
      </section>

      <section className="materials-panel__history" aria-labelledby="history-title">
        <header>
          <strong id="history-title">历史任务</strong>
          <span>{sessions.length}</span>
        </header>
        <div className="materials-panel__history-list">
          {sessions.map((candidate) => (
            <button
              type="button"
              key={candidate.sessionId}
              className={candidate.sessionId === currentSessionId ? 'is-active' : undefined}
              aria-current={candidate.sessionId === currentSessionId ? 'page' : undefined}
              onClick={() => onSelect(candidate.sessionId)}
            >
              <strong>{candidate.title}</strong>
              <span>{formatSessionDate(candidate.updatedAt)}</span>
            </button>
          ))}
        </div>
      </section>
    </aside>
  )
}

function jurisdictionLabel(value: string): string {
  return ({ jinan: '济南', shandong: '山东', national: '国家' } as Record<string, string>)[value] ?? value
}
