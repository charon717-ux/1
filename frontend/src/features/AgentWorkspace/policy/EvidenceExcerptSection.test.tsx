import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { EvidenceExcerptSection } from './EvidenceExcerptSection'
import { copyText } from './clipboard'

vi.mock('./clipboard', () => ({ copyText: vi.fn().mockResolvedValue(true) }))

describe('EvidenceExcerptSection', () => {
  it('renders the excerpt as a blockquote', () => {
    render(<EvidenceExcerptSection excerpt="无人机操控员应当具备相应资质。" />)
    expect(screen.getByText('无人机操控员应当具备相应资质。')).toBeInTheDocument()
  })

  it('provides a copy button that invokes copyText and shows feedback', async () => {
    const user = userEvent.setup()
    render(<EvidenceExcerptSection excerpt="引用内容" />)
    await user.click(screen.getByRole('button', { name: '复制引用' }))
    expect(copyText).toHaveBeenCalledWith('引用内容')
    expect(await screen.findByRole('button', { name: '已复制' })).toBeInTheDocument()
  })

  it('renders nothing when excerpt is null', () => {
    const { container } = render(<EvidenceExcerptSection excerpt={null} />)
    expect(container).toBeEmptyDOMElement()
  })
})
