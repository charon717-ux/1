import { useEffect, useMemo, useState } from 'react'

import type { AnalysisRun, AnalysisSession, ReviewDecision, ReviewType } from '../../state/sessionTypes'
import type { ProviderStatusResponse } from '../../types/api'
import type { AnalysisViewModel, RelationViewModel } from '../../types/analysis'
import { relationTypeLabel, SEVERITY_LABELS, SEVERITY_ORDER } from '../../types/analysis'
import type { EvidenceReferenceViewModel } from '../../types/policyEvidence'
import type { AgentCitation } from '../../api/agentChat'
import { HumanReviewPanel } from './HumanReviewPanel'
import { PolicyEvidenceDrawer } from './policy/PolicyEvidenceDrawer'
import { locatorDescription, RELATION_TYPE_LABELS } from './policy/labels'
import { usePolicyEvidenceDetails } from './policy/usePolicyEvidenceDetails'
import { evidenceForRelation } from './riskEvidence'
import { ReviewStatusBanner } from './shared'
import { versionRelationDirection } from './versionRelation'
import {
  presentRequirementName,
  presentRequirementText,
  type RequirementLabelMap,
} from './requirementPresentation'

function sortRisks(risks: RelationViewModel[]): RelationViewModel[] {
  return [...risks].sort((left, right) => SEVERITY_ORDER[right.severity] - SEVERITY_ORDER[left.severity])
}

export function EvidenceRiskPanel({
  analysis,
  session,
  run,
  providerStatus,
  onRecord,
  requirementLabels = {},
  agentPolicyEvidence = [],
}: {
  analysis: AnalysisViewModel | null
  session: AnalysisSession
  run: AnalysisRun | null
  providerStatus?: ProviderStatusResponse | null
  requirementLabels?: RequirementLabelMap
  agentPolicyEvidence?: AgentCitation[]
  onRecord: (input: {
    reviewType: ReviewType
    decision: ReviewDecision
    comment: string
    supplementalInformation?: { requirementId: string | null; fieldName: string; value: string; note: string }
  }) => void
}) {
  const risks = useMemo(() => sortRisks(analysis?.relations ?? []), [analysis?.relations])
  const [selectedRiskId, setSelectedRiskId] = useState<string | null>(risks[0]?.relationId ?? null)
  const [drawerEvidence, setDrawerEvidence] = useState<EvidenceReferenceViewModel | null>(null)
  const selectedRisk = risks.find((risk) => risk.relationId === selectedRiskId) ?? risks[0] ?? null
  const evidence = selectedRisk && analysis
    ? evidenceForRelation(selectedRisk, analysis.semanticDecisions)
    : []
  const { versionsByPolicy, loadVersions } = usePolicyEvidenceDetails()
  const firstPolicyId = evidence.find((item) => item.policyId)?.policyId ?? null
  const versionState = firstPolicyId ? versionsByPolicy[`policy:${firstPolicyId}`] : null

  useEffect(() => {
    if (firstPolicyId && !versionState) void loadVersions(firstPolicyId)
  }, [firstPolicyId, loadVersions, versionState])

  const versions = versionState?.data?.versions ?? []
  const currentVersionId = evidence.find((item) => item.policyId === firstPolicyId)?.versionId ?? null
  const currentVersion = versions.find((version) => version.versionId === currentVersionId) ?? null
  const versionLabel = (versionId: string) => versions.find((item) => item.versionId === versionId)?.versionLabel ?? versionId

  return (
    <aside className="evidence-rail" aria-label="证据与风险">
      <header className="evidence-rail__header">
        <div>
          <h2>证据与风险</h2>
          <p>随当前任务结果动态更新</p>
        </div>
      </header>

      {!analysis ? (
        <p className="evidence-rail__empty">完成分析后将在此关联展示风险、政策依据和待确认事项。</p>
      ) : (
        <div className="evidence-rail__content">
          <ReviewStatusBanner analysis={analysis} providerStatus={providerStatus} />
          <section className="evidence-rail__section evidence-rail__section--risk">
            <header>
              <h3>当前选中风险</h3>
              {selectedRisk && risks.length > 1 && (
                <select
                  aria-label="切换当前风险"
                  value={selectedRisk.relationId}
                  onChange={(event) => setSelectedRiskId(event.target.value)}
                >
                  {risks.map((risk) => <option key={risk.relationId} value={risk.relationId}>{relationTypeLabel(risk.relationType)}</option>)}
                </select>
              )}
            </header>
            {selectedRisk ? (
              <div className="selected-risk">
                <div className="selected-risk__title">
                  <strong>{relationTypeLabel(selectedRisk.relationType)}</strong>
                  <span>{SEVERITY_LABELS[selectedRisk.severity]}风险</span>
                </div>
                <p>{presentRequirementText(selectedRisk.explanation, requirementLabels)}</p>
                <small>{selectedRisk.requirementIds.map((id) => presentRequirementName(id, requirementLabels)).join(' ↔ ')}</small>
              </div>
            ) : <p className="evidence-rail__muted">本次结果未形成可选择的冲突关系。</p>}
          </section>

          <section className="evidence-rail__section">
            <header><h3>政策依据</h3><span>{agentPolicyEvidence.length || evidence.length}</span></header>
            {agentPolicyEvidence.length > 0 ? (
              <div className="policy-basis-list">
                {agentPolicyEvidence.slice(0, 4).map((item) => (
                  <article key={item.documentId ?? item.policyId ?? item.sourceUrl ?? item.title}>
                    <strong>《{item.title}》</strong>
                    {item.issuer && <span>{item.issuer}</span>}
                    {item.locator && <small>{displayCitationLocator(item.locator)}</small>}
                    {item.sourceUrl && <a href={item.sourceUrl} target="_blank" rel="noreferrer">查看出处</a>}
                  </article>
                ))}
              </div>
            ) : evidence.length > 0 ? (
              <div className="policy-basis-list">
                {evidence.slice(0, 4).map((item) => (
                  <article key={item.evidenceId}>
                    <strong>《{item.title}》</strong>
                    {item.locator?.sectionTitle && <span>{item.locator.sectionTitle}</span>}
                    {locatorDescription(item.locator) && <small>{locatorDescription(item.locator)}</small>}
                    {run && <button type="button" onClick={() => setDrawerEvidence(item)}>查看证据详情</button>}
                  </article>
                ))}
              </div>
            ) : <p className="evidence-rail__muted">当前分析暂无已采用的政策依据。</p>}
          </section>

          <section className="evidence-rail__section">
            <header><h3>版本替代记录</h3></header>
            {versionState?.status === 'loading' && <p className="evidence-rail__muted">正在读取版本关系…</p>}
            {currentVersion && currentVersion.relations.length > 0 ? (
              <ul className="version-relation-list">
                {currentVersion.relations.map((relation) => {
                  const direction = versionRelationDirection(relation)
                  return (
                    <li key={relation.relationId}>
                      <span>{versionLabel(direction.fromVersionId)}</span>
                      <b aria-hidden="true">→</b>
                      <span>{versionLabel(direction.toVersionId)}</span>
                      <small>{RELATION_TYPE_LABELS[relation.relationType]}{relation.isCandidate ? ' · 待确认' : ''}</small>
                    </li>
                  )
                })}
              </ul>
            ) : versionState?.status !== 'loading' && <p className="evidence-rail__muted">未发现明确的版本替代记录。</p>}
          </section>

          <section className="evidence-rail__section">
            <header><h3>待人工确认</h3><span>{analysis.issues.length}</span></header>
            {analysis.issues.length > 0 ? (
              <ul className="pending-confirmation-list">
                {analysis.issues.slice(0, 5).map((issue) => <li key={issue.issueId}>{presentRequirementText(issue.explanation, requirementLabels)}</li>)}
              </ul>
            ) : <p className="evidence-rail__muted">本次没有新增待确认问题。</p>}
            {run && <HumanReviewPanel session={session} run={run} analysis={analysis} onRecord={onRecord} />}
          </section>
        </div>
      )}

      {drawerEvidence && run && (
        <PolicyEvidenceDrawer evidence={drawerEvidence} session={session} run={run} onClose={() => setDrawerEvidence(null)} />
      )}
    </aside>
  )
}

function displayCitationLocator(locator: string): string {
  return /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}:\d+$/i.test(locator)
    ? '政策原文片段'
    : locator
}
