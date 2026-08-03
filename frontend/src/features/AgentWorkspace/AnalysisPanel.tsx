import type { AnalysisViewModel } from '../../types/analysis'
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
}: {
  analysis: AnalysisViewModel
  activeTab: TabId
  onActiveTabChange: (tab: TabId) => void
}) {
  const active = activeTab
  const setActive = onActiveTabChange
  return (
    <section className="ws-results" aria-label="分析结果">
      <ReviewStatusBanner analysis={analysis} />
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
