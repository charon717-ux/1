import { useState } from 'react'

import { apiMode } from '../../api/client'
import type { ProviderStatusResponse } from '../../types/api'
import type { AnalysisViewModel } from '../../types/analysis'
import { downloadReport } from '../../lib/exportReport'
import { AnalysisSummary } from './tabs/AnalysisSummary'
import { ConflictDependencyView } from './tabs/ConflictDependencyView'
import { ExecutionRecord } from './tabs/ExecutionRecord'
import { PolicyEvidenceView } from './tabs/PolicyEvidenceView'
import { RequirementOverview } from './tabs/RequirementOverview'
import { ReviewStatusBanner } from './shared'

const TABS = [
  { id: 'overview', label: '概览' },
  { id: 'requirements', label: '需求' },
  { id: 'conflicts', label: '冲突与依赖' },
  { id: 'evidence', label: '政策证据' },
  { id: 'execution', label: '执行记录' },
] as const

type TabId = (typeof TABS)[number]['id']

export function AnalysisPanel({
  analysis,
  activeTab,
  onActiveTabChange,
  providerStatus,
}: {
  analysis: AnalysisViewModel
  activeTab: TabId
  onActiveTabChange: (tab: TabId) => void
  providerStatus?: ProviderStatusResponse | null
}) {
  const active = activeTab
  const setActive = onActiveTabChange
  const [exportState, setExportState] = useState<'idle' | 'busy' | 'error'>('idle')
  const runExport = async (format: 'docx' | 'xlsx') => {
    if (exportState === 'busy') return
    setExportState('busy')
    try {
      await downloadReport(analysis, format)
      setExportState('idle')
    } catch {
      setExportState('error')
    }
  }
  return (
    <section className="ws-results" aria-label="分析结果">
      <ReviewStatusBanner analysis={analysis} providerStatus={providerStatus} />
      <div className="ws-export-bar" aria-label="报告导出">
        <span>导出报告</span>
        {apiMode === 'real' ? (
          <>
            <button type="button" onClick={() => void runExport('docx')} disabled={exportState === 'busy'}>
              Word 文档
            </button>
            <button type="button" onClick={() => void runExport('xlsx')} disabled={exportState === 'busy'}>
              Excel 表格
            </button>
          </>
        ) : (
          <small className="muted">演示模式不可用（需真实后端）</small>
        )}
        {exportState === 'busy' && <small className="muted">正在生成…</small>}
        {exportState === 'error' && <small className="ws-export-error" role="status">导出失败，请重试</small>}
      </div>
      <div className="result-tabs" role="tablist" aria-label="结果分类">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active === tab.id}
            className={active === tab.id ? 'active' : ''}
            onClick={() => setActive(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div className="tab-content" role="tabpanel">
        {active === 'overview' && <AnalysisSummary analysis={analysis} />}
        {active === 'requirements' && <RequirementOverview analysis={analysis} />}
        {active === 'conflicts' && <ConflictDependencyView analysis={analysis} />}
        {active === 'evidence' && <PolicyEvidenceView analysis={analysis} />}
        {active === 'execution' && <ExecutionRecord analysis={analysis} />}
      </div>
    </section>
  )
}
