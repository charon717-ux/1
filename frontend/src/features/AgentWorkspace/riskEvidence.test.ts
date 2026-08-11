import { describe, expect, it } from 'vitest'

import type { RelationViewModel, SemanticDecisionViewModel } from '../../types/analysis'
import type { EvidenceReferenceViewModel } from '../../types/policyEvidence'
import { evidenceForRelation } from './riskEvidence'

const relation = {
  relationId: 'REL-1',
  relationType: 'spatial_conflict',
  requirementIds: ['REQ-1', 'REQ-2'],
} as RelationViewModel

const linked = { evidenceId: 'EV-LINKED', title: '关联政策' } as EvidenceReferenceViewModel
const unrelated = { evidenceId: 'EV-OTHER', title: '无关政策' } as EvidenceReferenceViewModel

describe('evidenceForRelation', () => {
  it('returns only evidence attached to the selected relation requirements and type', () => {
    const decisions = [
      {
        leftRequirementId: 'REQ-2',
        rightRequirementId: 'REQ-1',
        relationType: 'spatial_conflict',
        policyEvidenceRefs: [linked],
      },
      {
        leftRequirementId: 'REQ-9',
        rightRequirementId: 'REQ-10',
        relationType: 'spatial_conflict',
        policyEvidenceRefs: [unrelated],
      },
    ] as SemanticDecisionViewModel[]

    expect(evidenceForRelation(relation, decisions)).toEqual([linked])
  })

  it('does not fall back to unrelated evidence when no direct association exists', () => {
    const decisions = [{
      leftRequirementId: 'REQ-9',
      rightRequirementId: 'REQ-10',
      relationType: 'spatial_conflict',
      policyEvidenceRefs: [unrelated],
    }] as SemanticDecisionViewModel[]

    expect(evidenceForRelation(relation, decisions)).toEqual([])
  })
})
