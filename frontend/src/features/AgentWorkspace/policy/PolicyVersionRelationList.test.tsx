import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { PolicyVersionRelationList } from './PolicyVersionRelationList'
import { makeRelation } from './testFixtures'

describe('PolicyVersionRelationList', () => {
  it('renders relation type and the resolved target label', () => {
    render(<PolicyVersionRelationList relations={[makeRelation()]} labelOf={(id) => `版本-${id.slice(-4)}`} />)
    expect(screen.getByText('替代')).toBeInTheDocument()
    expect(screen.getByText('版本-2018')).toBeInTheDocument()
    expect(screen.getByText(/置信度 90%/)).toBeInTheDocument()
  })

  it('labels a candidate relation as 待确认', () => {
    render(
      <PolicyVersionRelationList
        relations={[makeRelation({ isCandidate: true })]}
        labelOf={(id) => id}
      />,
    )
    expect(screen.getByText('待确认')).toBeInTheDocument()
  })

  it('labels a human-confirmed relation as 人工已确认', () => {
    render(
      <PolicyVersionRelationList
        relations={[makeRelation({ confirmedByHuman: true })]}
        labelOf={(id) => id}
      />,
    )
    expect(screen.getByText('人工已确认')).toBeInTheDocument()
  })

  it('renders nothing when there are no relations', () => {
    const { container } = render(<PolicyVersionRelationList relations={[]} labelOf={(id) => id} />)
    expect(container).toBeEmptyDOMElement()
  })
})
