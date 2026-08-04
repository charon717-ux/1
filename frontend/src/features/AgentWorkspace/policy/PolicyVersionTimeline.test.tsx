import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { PolicyVersionTimeline } from './PolicyVersionTimeline'
import { makeDocument, makeRelation, makeVersion } from './testFixtures'

describe('PolicyVersionTimeline', () => {
  const basePolicy = makeDocument()
  const onSelect = vi.fn()

  it('sorts versions by effectiveFrom ascending', () => {
    render(
      <PolicyVersionTimeline
        policy={basePolicy}
        versions={[
          makeVersion({ versionId: 'V-new', versionLabel: '2024年版', effectiveFrom: '2024-01-01' }),
          makeVersion({ versionId: 'V-old', versionLabel: '2018年版', effectiveFrom: '2018-01-01' }),
        ]}
        selectedVersionId={null}
        onSelectVersion={onSelect}
      />,
    )
    const buttons = screen.getAllByRole('button', { name: /年版/ })
    expect(buttons[0]).toHaveTextContent('2018年版')
    expect(buttons[1]).toHaveTextContent('2024年版')
  })

  it('warns against assuming the latest upload is the valid version (multi-valid)', () => {
    render(
      <PolicyVersionTimeline
        policy={basePolicy}
        versions={[
          makeVersion({ versionId: 'V1', status: 'effective' }),
          makeVersion({ versionId: 'V2', status: 'amended' }),
        ]}
        selectedVersionId={null}
        onSelectVersion={onSelect}
      />,
    )
    expect(screen.getByText(/请勿默认/)).toBeInTheDocument()
  })

  it('warns when a relation points outside the current version list', () => {
    render(
      <PolicyVersionTimeline
        policy={basePolicy}
        versions={[makeVersion({ relations: [makeRelation({ targetVersionId: 'VER-OUTSIDE' })] })]}
        selectedVersionId={null}
        onSelectVersion={onSelect}
      />,
    )
    expect(screen.getByText(/指向当前列表之外/)).toBeInTheDocument()
  })

  it('warns on a high-confidence relation with no evidence reference', () => {
    render(
      <PolicyVersionTimeline
        policy={basePolicy}
        versions={[makeVersion({ relations: [makeRelation({ confidence: 0.95, evidenceReference: null })] })]}
        selectedVersionId={null}
        onSelectVersion={onSelect}
      />,
    )
    expect(screen.getByText(/置信度较高但未附证据/)).toBeInTheDocument()
  })

  it('selects a version via the callback', async () => {
    const user = (await import('@testing-library/user-event')).default.setup()
    render(
      <PolicyVersionTimeline
        policy={basePolicy}
        versions={[makeVersion({ versionId: 'V1', versionLabel: '2024年版' })]}
        selectedVersionId={null}
        onSelectVersion={onSelect}
      />,
    )
    await user.click(screen.getByRole('button', { name: /2024年版/ }))
    expect(onSelect).toHaveBeenCalledWith('V1')
  })

  it('shows no warnings for a single clean effective version', () => {
    render(
      <PolicyVersionTimeline
        policy={basePolicy}
        versions={[makeVersion({ versionId: 'V1', status: 'effective', relations: [] })]}
        selectedVersionId={null}
        onSelectVersion={onSelect}
      />,
    )
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
