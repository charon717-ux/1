import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { PolicyStatusBadge } from './PolicyStatusBadge'

describe('PolicyStatusBadge', () => {
  it('renders 状态未知 when status is null', () => {
    render(<PolicyStatusBadge status={null} />)
    expect(screen.getByText('状态未知')).toBeInTheDocument()
  })

  it('renders the canonical label for a known status', () => {
    render(<PolicyStatusBadge status="effective" />)
    expect(screen.getByText('现行有效')).toBeInTheDocument()
  })

  it('renders the repealed status honestly', () => {
    render(<PolicyStatusBadge status="repealed" />)
    expect(screen.getByText('已废止')).toBeInTheDocument()
  })
})
