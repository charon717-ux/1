import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { EvidenceSupportBadge } from './EvidenceSupportBadge'

describe('EvidenceSupportBadge', () => {
  it('renders 未判定 when status is null', () => {
    render(<EvidenceSupportBadge status={null} />)
    expect(screen.getByText('未判定')).toBeInTheDocument()
  })

  it('renders the supported label', () => {
    render(<EvidenceSupportBadge status="supported" />)
    expect(screen.getByText('支持')).toBeInTheDocument()
  })

  it('renders the contradictory label (no auto-correct claim)', () => {
    render(<EvidenceSupportBadge status="contradictory" />)
    expect(screen.getByText('相矛盾')).toBeInTheDocument()
  })
})
