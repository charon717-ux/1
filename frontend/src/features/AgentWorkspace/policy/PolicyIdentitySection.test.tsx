import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { PolicyIdentitySection } from './PolicyIdentitySection'
import { makeDocument, makeEvidence } from './testFixtures'

describe('PolicyIdentitySection', () => {
  it('prefers the fetched policy identity when available', () => {
    render(<PolicyIdentitySection evidence={makeEvidence()} policy={makeDocument({ title: '权威标题', documentNumber: 'CCAR-92' })} />)
    expect(screen.getByText('权威标题')).toBeInTheDocument()
    expect(screen.getByText('CCAR-92')).toBeInTheDocument()
  })

  it('falls back to per-evidence fields when policy is null (resilient card)', () => {
    render(<PolicyIdentitySection evidence={makeEvidence({ title: '证据自带标题', policyStatus: 'effective' })} policy={null} />)
    expect(screen.getByText('证据自带标题')).toBeInTheDocument()
    expect(screen.getByText('现行有效')).toBeInTheDocument()
  })

  it('shows the honest status note for a published (not effective) status', () => {
    render(<PolicyIdentitySection evidence={makeEvidence({ policyStatus: 'published' })} policy={null} />)
    expect(screen.getByText(/已公开发布，但尚未进入施行状态/)).toBeInTheDocument()
  })

  it('renders the jurisdiction scope label when present', () => {
    render(
      <PolicyIdentitySection
        evidence={makeEvidence({ jurisdictionScope: { countryCode: 'CN', provinceCodes: ['31'], cityCodes: [], districtCodes: [], namedRegions: [], organizationScope: null, scopeDescription: null, extractionSource: null, confidence: null, requiresHumanReview: false } })}
        policy={null}
      />,
    )
    expect(screen.getByText('CN 31')).toBeInTheDocument()
  })
})
