import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { EvidenceReviewFindings } from './EvidenceReviewFindings'
import type { EvidenceReviewFindingViewModel } from '../../../types/policyEvidence'

const finding: EvidenceReviewFindingViewModel = {
  code: 'EVID-UNCERTAIN',
  severity: 'warning',
  message: '证据来源置信度偏低',
  evidenceId: 'EVID-1',
}

describe('EvidenceReviewFindings', () => {
  it('renders the support status label and description', () => {
    render(<EvidenceReviewFindings findings={[]} supportStatus="supported" />)
    expect(screen.getByText('证据支持状态')).toBeInTheDocument()
    expect(screen.getByText('支持')).toBeInTheDocument()
    expect(screen.getByText(/该证据支持对应判断/)).toBeInTheDocument()
  })

  it('states the system did NOT auto-pick a correct evidence for contradictory', () => {
    render(<EvidenceReviewFindings findings={[]} supportStatus="contradictory" />)
    expect(screen.getByText(/系统未自动判定哪条证据正确/)).toBeInTheDocument()
  })

  it('shows an abstention note (not a confirmed conflict) for forceAbstention', () => {
    render(<EvidenceReviewFindings findings={[]} forceAbstention />)
    expect(screen.getByText(/回避确定性判断（abstention）/)).toBeInTheDocument()
  })

  it('lists findings with severity, code, message and evidence id', () => {
    render(<EvidenceReviewFindings findings={[finding]} />)
    expect(screen.getByText('注意')).toBeInTheDocument()
    expect(screen.getByText('EVID-UNCERTAIN')).toBeInTheDocument()
    expect(screen.getByText('证据来源置信度偏低')).toBeInTheDocument()
    expect(screen.getByText(/证据 EVID-1/)).toBeInTheDocument()
  })

  it('shows a muted placeholder when there is nothing to show', () => {
    render(<EvidenceReviewFindings findings={[]} />)
    expect(screen.getByText(/未附带支持状态或复核发现/)).toBeInTheDocument()
  })
})
