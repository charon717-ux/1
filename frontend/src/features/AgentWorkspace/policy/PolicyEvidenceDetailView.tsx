import { useMemo, useState } from 'react'

import { useAnalysisSessions } from '../../../state/AnalysisSessionContext'
import { currentRun } from '../../../state/sessionTypes'
import type { AnalysisViewModel } from '../../../types/analysis'
import type { EvidenceReferenceViewModel } from '../../../types/policyEvidence'
import { groupEvidenceByPolicy } from './grouping'
import { PolicyEvidenceCard } from './PolicyEvidenceCard'
import { PolicyEvidenceDrawer } from './PolicyEvidenceDrawer'

// Layered, grouped evidence view: logical policy identity -> version -> evidence
// references. Grouping/sort order is display-only; the underlying verdicts are
// never rewritten. Opening a card mounts the detail drawer.
export function PolicyEvidenceDetailView({ analysis }: { analysis: AnalysisViewModel }) {
  const { currentSession } = useAnalysisSessions()
  const session = currentSession
  const run = session ? currentRun(session) : null
  const [openEvidenceId, setOpenEvidenceId] = useState<string | null>(null)

  const evidence = useMemo<EvidenceReferenceViewModel[]>(() => {
    const map = new Map<string, EvidenceReferenceViewModel>()
    for (const decision of analysis.semanticDecisions) {
      for (const ref of decision.policyEvidenceRefs) map.set(ref.evidenceId, ref)
    }
    return [...map.values()]
  }, [analysis])

  const groups = useMemo(() => groupEvidenceByPolicy(evidence), [evidence])

  const openEvidence = openEvidenceId ? evidence.find((e) => e.evidenceId === openEvidenceId) ?? null : null

  return (
    <div className="pe-detail">
      {groups.map((group) => (
        <section key={group.policyId} className="pe-group">
          <h4 className="pe-group__title">
            {group.title}
            {group.documentNumber && <span className="pe-group__docnum">{group.documentNumber}</span>}
          </h4>
          {group.versions.map((bucket) => (
            <div key={bucket.versionId ?? 'unversioned'} className="pe-group__version">
              {bucket.versionLabel && <span className="pe-group__version-label">{bucket.versionLabel}</span>}
              <div className="card-list">
                {bucket.evidence.map((item) => (
                  <PolicyEvidenceCard
                    key={item.evidenceId}
                    evidence={item}
                    versionLabel={bucket.versionLabel}
                    onOpen={(e) => setOpenEvidenceId(e.evidenceId)}
                  />
                ))}
              </div>
            </div>
          ))}
        </section>
      ))}

      {openEvidence && session && run && (
        <PolicyEvidenceDrawer
          evidence={openEvidence}
          session={session}
          run={run}
          onClose={() => setOpenEvidenceId(null)}
        />
      )}
    </div>
  )
}
