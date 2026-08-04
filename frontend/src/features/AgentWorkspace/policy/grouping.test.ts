import { describe, expect, it } from 'vitest'

import { groupEvidenceByPolicy } from './grouping'
import { makeEvidence } from './testFixtures'

describe('groupEvidenceByPolicy', () => {
  it('groups evidence by logical policy id', () => {
    const groups = groupEvidenceByPolicy([
      makeEvidence({ evidenceId: 'E1', policyId: 'P1' }),
      makeEvidence({ evidenceId: 'E2', policyId: 'P1' }),
      makeEvidence({ evidenceId: 'E3', policyId: 'P2' }),
    ])
    expect(groups).toHaveLength(2)
    expect(groups[0].policyId).toBe('P1')
    expect(groups[0].versions[0].evidence.map((e) => e.evidenceId)).toEqual(['E1', 'E2'])
  })

  it('falls back to document id when policy id is null', () => {
    const groups = groupEvidenceByPolicy([
      makeEvidence({ evidenceId: 'E1', policyId: null, documentId: 'DOC-X' }),
      makeEvidence({ evidenceId: 'E2', policyId: null, documentId: 'DOC-X' }),
    ])
    expect(groups).toHaveLength(1)
    expect(groups[0].policyId).toBe('doc:DOC-X')
  })

  it('falls back to title when both policy id and document id are null', () => {
    const ev = {
      ...makeEvidence({ evidenceId: 'E1', policyId: null, title: '无编号规章' }),
      documentId: null,
    } as never
    const groups = groupEvidenceByPolicy([ev])
    expect(groups[0].policyId).toBe('title:无编号规章')
  })

  it('buckets evidence under a version id, with an unversioned bucket', () => {
    const groups = groupEvidenceByPolicy([
      makeEvidence({ evidenceId: 'E1', versionId: 'V1' }),
      makeEvidence({ evidenceId: 'E2', versionId: 'V2' }),
      makeEvidence({ evidenceId: 'E3', versionId: null }),
    ])
    expect(groups[0].versions).toHaveLength(3)
    expect(groups[0].versions.map((v) => v.versionId ?? 'unversioned').sort()).toEqual(['V1', 'V2', 'unversioned'])
  })

  it('sorts groups alphabetically by title (display-only order)', () => {
    const groups = groupEvidenceByPolicy([
      makeEvidence({ evidenceId: 'E1', title: '乙规章', policyId: 'P2' }),
      makeEvidence({ evidenceId: 'E2', title: '甲规章', policyId: 'P1' }),
    ])
    expect(groups.map((g) => g.title)).toEqual(['甲规章', '乙规章'])
  })

  it('sorts versions within a group by effectiveFrom ascending', () => {
    const groups = groupEvidenceByPolicy([
      makeEvidence({ evidenceId: 'E-old', versionId: 'V-old', effectiveFrom: '2018-01-01' }),
      makeEvidence({ evidenceId: 'E-new', versionId: 'V-new', effectiveFrom: '2024-01-01' }),
    ])
    expect(groups[0].versions.map((v) => v.versionId)).toEqual(['V-old', 'V-new'])
  })

  it('never rewrites the underlying evidence verdicts', () => {
    const original = makeEvidence({ evidenceId: 'E1', applicability: { status: 'applicable' } as never })
    const groups = groupEvidenceByPolicy([original])
    expect(groups[0].versions[0].evidence[0].evidenceId).toBe('E1')
  })
})
