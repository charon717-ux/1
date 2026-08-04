import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { EvidenceLocatorSection } from './EvidenceLocatorSection'

describe('EvidenceLocatorSection', () => {
  it('renders locator type, value and confidence', () => {
    render(
      <EvidenceLocatorSection
        locator={{
          locatorType: 'page',
          pageStart: 12,
          locatorConfidence: 0.9,
        } as never}
      />,
    )
    expect(screen.getByText('page')).toBeInTheDocument()
    expect(screen.getByText(/第 12 页/)).toBeInTheDocument()
    expect(screen.getByText(/定位置信度 90%/)).toBeInTheDocument()
  })

  it('shows an honest note and never a page for unavailable', () => {
    render(<EvidenceLocatorSection locator={{ locatorType: 'unavailable' } as never} />)
    expect(screen.getByText(/引用时请注明/)).toBeInTheDocument()
    expect(screen.queryByText(/第\s*\d+\s*页/)).not.toBeInTheDocument()
  })

  it('renders nothing when locator is null', () => {
    const { container } = render(<EvidenceLocatorSection locator={null} />)
    expect(container).toBeEmptyDOMElement()
  })
})
