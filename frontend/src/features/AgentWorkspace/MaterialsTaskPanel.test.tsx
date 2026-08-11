import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { getIndexedKnowledgeDocuments } from '../../api/knowledgeDocuments'
import { MaterialsTaskPanel } from './MaterialsTaskPanel'

vi.mock('../../api/knowledgeDocuments')

describe('MaterialsTaskPanel', () => {
  it('shows real indexed metadata with exact current-turn document references first', async () => {
    vi.mocked(getIndexedKnowledgeDocuments).mockResolvedValue({
      total: 2,
      items: [
        { documentId: 'DOC-JINAN', title: '济南低空经济实施方案', documentType: 'official_policy_release', jurisdictionId: 'jinan', version: '2024版', sourceUrl: null, effectiveFrom: null, effectiveTo: null, indexedChunkCount: 8, indexedAt: '2026-08-10T00:00:00Z' },
        { documentId: 'DOC-REFERENCED', title: '民用无人驾驶航空器运行安全管理规则', documentType: 'official_policy_release', jurisdictionId: 'national', version: '2024版', sourceUrl: null, effectiveFrom: null, effectiveTo: null, indexedChunkCount: 12, indexedAt: '2026-08-09T00:00:00Z' },
      ],
    })

    render(<MaterialsTaskPanel sessions={[]} currentSessionId="current" onCreate={() => undefined} onSelect={() => undefined} currentJurisdiction="jinan" referencedDocumentIds={['DOC-REFERENCED']} />)

    const library = await screen.findByRole('region', { name: '政策知识库' })
    expect(within(library).getByText('2 份')).toBeInTheDocument()
    expect(within(library).getByText('本轮引用')).toBeInTheDocument()
    const cards = within(library).getAllByTestId(/knowledge-document-/)
    expect(cards[0]).toHaveAttribute('data-testid', 'knowledge-document-DOC-REFERENCED')
    expect(cards[1]).toHaveAttribute('data-testid', 'knowledge-document-DOC-JINAN')
    expect(within(library).queryByText('checksum')).not.toBeInTheDocument()
  })
})
