import { useEffect, useId, useMemo, useRef, useState } from 'react'

import { useAnalysisSessions } from '../../../state/AnalysisSessionContext'
import type { AnalysisRun, AnalysisSession, ReviewDecision, ReviewType } from '../../../state/sessionTypes'
import type { EvidenceReferenceViewModel } from '../../../types/policyEvidence'
import type { PolicyVersionViewModel } from '../../../types/policyVersions'
import { buildCitation } from './labels'
import { copyText } from './clipboard'
import { PolicyIdentitySection } from './PolicyIdentitySection'
import { EvidenceLocatorSection } from './EvidenceLocatorSection'
import { EvidenceExcerptSection } from './EvidenceExcerptSection'
import { ApplicabilityExplanation } from './ApplicabilityExplanation'
import { EvidenceReviewFindings } from './EvidenceReviewFindings'
import { PolicyVersionTimeline } from './PolicyVersionTimeline'
import { LocalEvidenceReviewPanel } from './LocalEvidenceReviewPanel'
import { usePolicyEvidenceDetails } from './usePolicyEvidenceDetails'
import { ErrorState, LoadingState } from '../shared'

function todayISO(): string {
  return new Date().toISOString().slice(0, 10)
}

interface DrawerProps {
  evidence: EvidenceReferenceViewModel
  session: AnalysisSession
  run: AnalysisRun
  onClose: () => void
}

export function PolicyEvidenceDrawer({ evidence, session, run, onClose }: DrawerProps) {
  const { recordReview } = useAnalysisSessions()
  const titleId = useId()
  const panelRef = useRef<HTMLDivElement>(null)
  const closeRef = useRef<HTMLButtonElement>(null)
  const previouslyFocused = useRef<HTMLElement | null>(null)

  const [copied, setCopied] = useState(false)
  const [versionsOpen, setVersionsOpen] = useState(false)
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null)
  const [queryDate, setQueryDate] = useState(todayISO())
  const [jurisdictionId, setJurisdictionId] = useState('CN')

  const details = usePolicyEvidenceDetails()

  // Focus management: capture trigger, focus close button on open, restore on close.
  useEffect(() => {
    previouslyFocused.current = document.activeElement as HTMLElement | null
    closeRef.current?.focus()
    return () => {
      previouslyFocused.current?.focus?.()
    }
  }, [])

  // Esc to close + simple focus trap.
  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.stopPropagation()
      onClose()
      return
    }
    if (event.key === 'Tab' && panelRef.current) {
      const focusables = panelRef.current.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input, textarea, select, [tabindex]:not([tabindex="-1"])',
      )
      if (focusables.length === 0) return
      const first = focusables[0]
      const last = focusables[focusables.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }
  }

  const onCopyCitation = async () => {
    const ok = await copyText(buildCitation(evidence))
    if (ok) {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    }
  }

  const openVersions = () => {
    setVersionsOpen(true)
    if (evidence.policyId) details.loadVersions(evidence.policyId)
    else if (evidence.versionId) details.loadVersion(evidence.versionId)
  }

  const evaluateApplicability = () => {
    if (!selectedVersionId) return
    details.loadApplicability(selectedVersionId, { query_date: queryDate, jurisdiction_id: jurisdictionId })
  }

  const versionState = useMemo(() => {
    if (evidence.policyId && details.versionsByPolicy[`policy:${evidence.policyId}`]) {
      return details.versionsByPolicy[`policy:${evidence.policyId}`]
    }
    if (evidence.versionId && details.versionById[`version:${evidence.versionId}`]) {
      return details.versionById[`version:${evidence.versionId}`]
    }
    return null
  }, [evidence.policyId, evidence.versionId, details.versionsByPolicy, details.versionById])

  const selectedVersion: PolicyVersionViewModel | null = useMemo(() => {
    if (!selectedVersionId || !versionState?.data) return null
    if ('versions' in versionState.data) {
      return versionState.data.versions.find((v) => v.versionId === selectedVersionId) ?? null
    }
    return versionState.data.versionId === selectedVersionId ? versionState.data : null
  }, [selectedVersionId, versionState])

  const applicabilityKey = selectedVersionId ? `${selectedVersionId}|${queryDate}|${jurisdictionId}` : ''
  const applicabilityState = applicabilityKey ? details.applicability[applicabilityKey] : null

  const onRecord = (input: { reviewType: ReviewType; decision: ReviewDecision; comment: string }) => {
    recordReview(session.sessionId, run.runId, {
      ...input,
      relatedEvidenceIds: [evidence.evidenceId],
      relatedRelationIds: selectedVersion ? selectedVersion.relations.map((r) => r.relationId) : [],
    })
  }

  return (
    <div className="pe-drawer-overlay" onClick={onClose}>
      <div
        className="pe-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        ref={panelRef}
        onKeyDown={onKeyDown}
        onClick={(event) => event.stopPropagation()}
      >
        <header className="pe-drawer__header">
          <h3 id={titleId} className="pe-drawer__title">{evidence.title}</h3>
          <div className="pe-drawer__header-actions">
            <button type="button" className="pe-copy-button" onClick={onCopyCitation}>
              {copied ? '已复制引用' : '复制引用'}
            </button>
            <button type="button" className="pe-drawer__close" aria-label="关闭详情" ref={closeRef} onClick={onClose}>
              ✕
            </button>
          </div>
        </header>

        <div className="pe-drawer__body">
          <PolicyIdentitySection evidence={evidence} policy={null} />
          <EvidenceLocatorSection locator={evidence.locator} />
          <EvidenceExcerptSection excerpt={evidence.excerpt} />

          {evidence.applicability && (
            <section className="pe-section">
              <h4 className="pe-section__title">适用性解释（证据自带判定）</h4>
              <ApplicabilityExplanation applicability={evidence.applicability} />
            </section>
          )}

          {(evidence.reviewFindings.length > 0 || evidence.reviewResult) && (
            <section className="pe-section">
              <h4 className="pe-section__title">证据支持与复核结论</h4>
              <EvidenceReviewFindings
                findings={evidence.reviewFindings}
                supportStatus={evidence.reviewResult?.supportStatus ?? null}
                forceAbstention={evidence.reviewResult?.forceAbstention ?? false}
              />
            </section>
          )}

          <section className="pe-section">
            <h4 className="pe-section__title">版本关系与适用性</h4>
            {!versionsOpen && (
              <button type="button" className="pe-card__open" onClick={openVersions}>
                查看版本关系
              </button>
            )}
            {versionsOpen && versionState?.status === 'loading' && <LoadingState label="正在加载版本关系…" />}
            {versionsOpen && versionState?.status === 'error' && (
              <ErrorState
                title={versionState.error === 'policy_not_found' ? '未找到对应政策' : versionState.error === 'version_not_found' ? '未找到对应版本' : '版本关系加载失败'}
                detail={versionState.errorDetail}
              />
            )}
            {versionsOpen && versionState?.status === 'success' && versionState.data && (
              <>
                {'versions' in versionState.data ? (
                  <PolicyVersionTimeline
                    policy={versionState.data.policy}
                    versions={versionState.data.versions}
                    selectedVersionId={selectedVersionId}
                    onSelectVersion={setSelectedVersionId}
                  />
                ) : (
                  <PolicyVersionTimeline
                    policy={{
                      policyId: versionState.data.policyId,
                      policyFamilyId: versionState.data.policyId,
                      title: versionState.data.versionLabel,
                      normalizedTitle: null,
                      documentNumber: versionState.data.documentNumber,
                      issuingAuthorities: versionState.data.issuingAuthorities,
                      policyLevel: null,
                      jurisdictionScope: versionState.data.jurisdictionScope,
                      sourceUrl: null,
                      sourceType: null,
                      originalFileName: null,
                    }}
                    versions={[versionState.data]}
                    selectedVersionId={selectedVersionId}
                    onSelectVersion={setSelectedVersionId}
                  />
                )}

                {selectedVersion && (
                  <div className="pe-applicability-form">
                    <h5>评估该版本在指定查询条件下的适用性</h5>
                    <div className="pe-applicability-form__row">
                      <label>
                        查询日期
                        <input type="date" value={queryDate} onChange={(e) => setQueryDate(e.target.value)} />
                      </label>
                      <label>
                        查询地区
                        <input
                          type="text"
                          value={jurisdictionId}
                          placeholder="如 CN 或 CN-31"
                          onChange={(e) => setJurisdictionId(e.target.value)}
                        />
                      </label>
                      <button type="button" className="pe-card__open" onClick={evaluateApplicability}>
                        评估适用性
                      </button>
                    </div>
                    {applicabilityState?.status === 'loading' && <LoadingState label="正在评估适用性…" />}
                    {applicabilityState?.status === 'error' && (
                      <ErrorState title="适用性评估失败" detail={applicabilityState.errorDetail} />
                    )}
                    {applicabilityState?.status === 'success' && applicabilityState.data && (
                      <ApplicabilityExplanation applicability={applicabilityState.data} version={selectedVersion} />
                    )}
                  </div>
                )}
              </>
            )}
          </section>

          <section className="pe-section">
            <LocalEvidenceReviewPanel
              session={session}
              run={run}
              reviewType="evidence_review"
              relatedEvidenceIds={[evidence.evidenceId]}
              relatedRelationIds={selectedVersion ? selectedVersion.relations.map((r) => r.relationId) : []}
              onRecord={onRecord}
            />
          </section>
        </div>
      </div>
    </div>
  )
}
