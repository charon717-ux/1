import { describe, expect, it } from 'vitest'

import type { PolicyVersionRelationViewModel } from '../../types/policyVersions'
import { versionRelationDirection } from './versionRelation'

function relation(relationType: PolicyVersionRelationViewModel['relationType']): PolicyVersionRelationViewModel {
  return {
    relationId: 'REL-1',
    sourceVersionId: '2024',
    targetVersionId: '2019',
    relationType,
    evidenceReference: null,
    confidence: 1,
    confirmedByHuman: true,
    isCandidate: false,
  }
}

describe('versionRelationDirection', () => {
  it('presents a superseding source as old version to new version', () => {
    expect(versionRelationDirection(relation('supersedes'))).toEqual({
      fromVersionId: '2019',
      toVersionId: '2024',
    })
  })

  it('keeps an explicit superseded-by relation in source-to-target order', () => {
    expect(versionRelationDirection(relation('superseded_by'))).toEqual({
      fromVersionId: '2024',
      toVersionId: '2019',
    })
  })
})
