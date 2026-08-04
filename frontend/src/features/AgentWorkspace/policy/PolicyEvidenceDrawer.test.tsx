import { render as baseRender, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useEffect, useRef, useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { AnalysisSessionProvider, useAnalysisSessions } from '../../../state/AnalysisSessionContext'
import { InMemorySessionRepository } from '../../../persistence/inMemorySessionRepository'
import { PolicyEvidenceDrawer } from './PolicyEvidenceDrawer'
import * as policyApi from '../../../api/policyEvidence'
import { copyText } from './clipboard'
import { makeApplicability, makeDocument, makeEvidence, makeVersion } from './testFixtures'
import type { EvidenceReferenceViewModel } from '../../../types/policyEvidence'
import type { AnalysisRequestViewModel } from '../../../types/analysis'

vi.mock('../../../api/policyEvidence')
vi.mock('./clipboard', () => ({ copyText: vi.fn().mockResolvedValue(true) }))

// Builds a real provider session + run so the drawer's recordReview wiring is
// exercised end-to-end (the panel re-renders from the provider's session).
function DrawerHarness({ evidence, onClose }: { evidence: EvidenceReferenceViewModel; onClose: () => void }) {
  const ctx = useAnalysisSessions()
  const [runId, setRunId] = useState<string | null>(null)
  const init = useRef(false)
  useEffect(() => {
    if (init.current) return
    init.current = true
    const session = ctx.createSession('F2.4 drawer test')
    const request: AnalysisRequestViewModel = {
      requirementIds: [],
      enableSemanticAnalysis: false,
      enablePolicyEvidence: false,
      requireHumanConfirmation: false,
      maxLlmCalls: null,
      maxToolCalls: null,
      maxWorkflowSteps: null,
      includeInformationGaps: false,
    }
    const rid = ctx.startRun(session.sessionId, request)
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (rid) setRunId(rid)
  }, [ctx])
  if (!runId) return null
  const session = ctx.currentSession
  const run = session?.runs.find((r) => r.runId === runId)
  if (!session || !run) return null
  return <PolicyEvidenceDrawer evidence={evidence} session={session} run={run} onClose={onClose} />
}

function renderDrawer(evidence: EvidenceReferenceViewModel) {
  const onClose = vi.fn()
  const utils = baseRender(
    <AnalysisSessionProvider repository={new InMemorySessionRepository()}>
      <DrawerHarness evidence={evidence} onClose={onClose} />
    </AnalysisSessionProvider>,
  )
  return { onClose, ...utils }
}

beforeEach(() => {
  vi.mocked(policyApi.getPolicyVersions).mockResolvedValue({ policy: makeDocument(), versions: [makeVersion()] })
  vi.mocked(policyApi.getPolicyVersion).mockResolvedValue(makeVersion())
  vi.mocked(policyApi.evaluateVersionApplicability).mockResolvedValue(makeApplicability())
  // resetAllMocks (afterEach) clears the clipboard factory impl; restore it.
  vi.mocked(copyText).mockResolvedValue(true)
})

afterEach(() => vi.resetAllMocks())

describe('PolicyEvidenceDrawer — accessibility & structure', () => {
  it('renders as a modal dialog labelled by the evidence title', () => {
    renderDrawer(makeEvidence())
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog).toHaveAttribute('aria-labelledby')
    // The drawer title is the h3 (the identity block also repeats the title as h4).
    expect(screen.getByRole('heading', { name: '民用无人驾驶航空器运行安全管理规则', level: 3 })).toBeInTheDocument()
  })

  it('moves focus to the close button on open', () => {
    renderDrawer(makeEvidence())
    expect(document.activeElement).toBe(screen.getByRole('button', { name: '关闭详情' }))
  })

  it('closes on Escape', async () => {
    const user = userEvent.setup()
    const { onClose } = renderDrawer(makeEvidence())
    await user.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalled()
  })

  it('copies the citation and shows feedback', async () => {
    const user = userEvent.setup()
    renderDrawer(makeEvidence())
    // Two "复制引用" buttons exist (header + excerpt); the header one is first.
    const [copyBtn] = screen.getAllByRole('button', { name: '复制引用' })
    await user.click(copyBtn)
    expect(copyText).toHaveBeenCalled()
    expect(await screen.findByRole('button', { name: '已复制引用' })).toBeInTheDocument()
  })
})

describe('PolicyEvidenceDrawer — versions & applicability', () => {
  it('loads the version timeline and shows the version label', async () => {
    const user = userEvent.setup()
    renderDrawer(makeEvidence())
    await user.click(screen.getByRole('button', { name: '查看版本关系' }))
    expect(await screen.findByText('2024年版')).toBeInTheDocument()
    expect(policyApi.getPolicyVersions).toHaveBeenCalledWith('POL-CAAC-URSAR')
  })

  it('evaluates applicability for the selected version', async () => {
    const user = userEvent.setup()
    renderDrawer(makeEvidence())
    await user.click(screen.getByRole('button', { name: '查看版本关系' }))
    await screen.findByText('2024年版')
    await user.click(screen.getByRole('button', { name: /2024年版/ }))
    await user.click(screen.getByRole('button', { name: '评估适用性' }))
    // The evidence自带判定 block and the evaluated block both render a composite;
    // assert at least one composite appears.
    expect((await screen.findAllByText('综合适用性')).length).toBeGreaterThanOrEqual(1)
    expect(policyApi.evaluateVersionApplicability).toHaveBeenCalledWith(
      'VER-URSAR-2024',
      expect.objectContaining({ query_date: expect.any(String), jurisdiction_id: 'CN' }),
    )
  })
})

describe('PolicyEvidenceDrawer — local human review', () => {
  it('records a review and shows it in the local history (never written back)', async () => {
    const user = userEvent.setup()
    renderDrawer(makeEvidence())
    await user.click(screen.getByRole('button', { name: '确认' }))
    // The local-only badge is always present.
    expect(await screen.findByText('本地复核记录，尚未写回后端。')).toBeInTheDocument()
    // The recorded decision now appears in the local history.
    expect(await screen.findByText('本地审核历史')).toBeInTheDocument()
    expect(screen.getByText('confirmed')).toBeInTheDocument()
  })
})
