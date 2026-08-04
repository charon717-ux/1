import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { PolicyEvidenceCard } from './PolicyEvidenceCard'
import { makeEvidence } from './testFixtures'

describe('PolicyEvidenceCard', () => {
  it('renders the title, applicability and support badges', () => {
    render(<PolicyEvidenceCard evidence={makeEvidence({ policyStatus: 'effective', evidenceSupportStatus: 'supported', applicability: { status: 'applicable' } as never })} onOpen={vi.fn()} />)
    expect(screen.getByText('民用无人驾驶航空器运行安全管理规则')).toBeInTheDocument()
    expect(screen.getByText('适用')).toBeInTheDocument()
    expect(screen.getByText('支持')).toBeInTheDocument()
  })

  it('renders an honest unavailable-locator note', () => {
    render(<PolicyEvidenceCard evidence={makeEvidence({ locator: { locatorType: 'unavailable' } as never })} onOpen={vi.fn()} />)
    expect(screen.getByText(/无法定位/)).toBeInTheDocument()
  })

  it('flags evidence that requires human review', () => {
    render(<PolicyEvidenceCard evidence={makeEvidence({ requiresHumanReview: true })} onOpen={vi.fn()} />)
    expect(screen.getByText('需人工复核')).toBeInTheDocument()
  })

  it('invokes onOpen when the detail button is clicked', async () => {
    const user = userEvent.setup()
    const onOpen = vi.fn()
    render(<PolicyEvidenceCard evidence={makeEvidence()} onOpen={onOpen} />)
    await user.click(screen.getByRole('button', { name: '查看证据详情' }))
    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ evidenceId: 'EVID-1' }))
  })

  it('renders without depending on a version fetch (resilient base card)', () => {
    render(<PolicyEvidenceCard evidence={makeEvidence({ versionId: null, applicability: null })} onOpen={vi.fn()} />)
    expect(screen.getByRole('button', { name: '查看证据详情' })).toBeInTheDocument()
  })
})
