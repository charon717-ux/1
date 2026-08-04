import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { LocalEvidenceReviewPanel } from './LocalEvidenceReviewPanel'
import { makeRun, makeSession } from './testFixtures'
import type { HumanReviewRecord } from '../../../state/sessionTypes'

function record(overrides: Partial<HumanReviewRecord>): HumanReviewRecord {
  return {
    reviewId: `R-${Math.random()}`,
    sessionId: 'SESSION-1',
    runId: 'RUN-1',
    createdAt: '2024-01-01T00:00:00Z',
    updatedAt: '2024-01-01T00:00:00Z',
    reviewType: 'evidence_review',
    decision: 'confirmed',
    comment: '',
    supplementalInformation: null,
    relatedRelationIds: [],
    relatedEvidenceIds: [],
    persistenceScope: 'local_browser',
    backendWriteStatus: 'not_supported',
    backendReference: null,
    reviewerLabel: '当前浏览器用户',
    ...overrides,
  }
}

describe('LocalEvidenceReviewPanel', () => {
  const run = makeRun()

  it('shows the local-only badge and never claims a backend write', () => {
    render(
      <LocalEvidenceReviewPanel
        session={makeSession()}
        run={run}
        reviewType="evidence_review"
        relatedEvidenceIds={['EVID-1']}
        relatedRelationIds={[]}
        onRecord={vi.fn()}
      />,
    )
    expect(screen.getByText('本地复核记录，尚未写回后端。')).toBeInTheDocument()
    expect(screen.getByText('证据复核')).toBeInTheDocument()
  })

  it('filters history to the matching review type and related evidence id', () => {
    const session = makeSession({
      reviewRecords: [
        record({ relatedEvidenceIds: ['EVID-1'], comment: '匹配证据', createdAt: '2024-02-01T00:00:00Z' }),
        record({ relatedEvidenceIds: ['EVID-2'], comment: '其他证据应隐藏', createdAt: '2024-02-02T00:00:00Z' }),
        record({ reviewType: 'relation_review', relatedEvidenceIds: ['EVID-1'], comment: '关系记录应隐藏', createdAt: '2024-02-03T00:00:00Z' }),
      ],
    })
    render(
      <LocalEvidenceReviewPanel
        session={session}
        run={run}
        reviewType="evidence_review"
        relatedEvidenceIds={['EVID-1']}
        relatedRelationIds={[]}
        onRecord={vi.fn()}
      />,
    )
    expect(screen.getByText('匹配证据')).toBeInTheDocument()
    expect(screen.queryByText('其他证据应隐藏')).not.toBeInTheDocument()
    expect(screen.queryByText('关系记录应隐藏')).not.toBeInTheDocument()
  })

  it('records via onRecord with reviewType, decision and comment', async () => {
    const user = userEvent.setup()
    const onRecord = vi.fn()
    render(
      <LocalEvidenceReviewPanel
        session={makeSession()}
        run={run}
        reviewType="evidence_review"
        relatedEvidenceIds={['EVID-1']}
        relatedRelationIds={['REL-1']}
        onRecord={onRecord}
      />,
    )
    await user.click(screen.getByRole('button', { name: '确认' }))
    // The panel emits the core decision; the parent drawer attaches related ids.
    expect(onRecord).toHaveBeenCalledWith({ reviewType: 'evidence_review', decision: 'confirmed', comment: '' })
  })

  it('offers relation-specific decisions for relation_review', () => {
    render(
      <LocalEvidenceReviewPanel
        session={makeSession()}
        run={run}
        reviewType="relation_review"
        relatedEvidenceIds={[]}
        relatedRelationIds={['REL-1']}
        onRecord={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: '退回补充' })).toBeInTheDocument()
  })
})
