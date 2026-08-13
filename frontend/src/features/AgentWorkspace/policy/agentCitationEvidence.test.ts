import { describe, expect, it } from 'vitest'

import type { AgentCitation } from '../../../api/agentChat'
import { aggregateAgentPolicyCitations } from './agentCitationEvidence'

const citation = (title: string, sourceUrl: string, documentId?: string): AgentCitation => ({
  sourceKind: 'policy_library',
  title,
  excerpt: `${title}的真实检索摘要`,
  sourceUrl,
  jurisdictionId: 'jinan',
  documentId: documentId ?? null,
  policyId: null,
  issuer: null,
  documentNumber: null,
  locator: null,
  supportStatus: 'unverifiable',
})

describe('final recording policy citation consistency', () => {
  it('shows adopted Turn-5 citations even when the latest turn has no pipeline', () => {
    const evidence = aggregateAgentPolicyCitations([
      citation('济南市低空经济发展促进办法', 'https://jinan.gov.cn/a', 'doc-a'),
      citation('济南市低空经济发展促进办法', 'https://jinan.gov.cn/a?chunk=2', 'doc-a'),
    ])

    expect(evidence).toHaveLength(1)
    expect(evidence[0].title).toBe('济南市低空经济发展促进办法')
  })

  it('does not containment-merge a policy and its interpretation', () => {
    const evidence = aggregateAgentPolicyCitations([
      citation('济南市低空经济高质量发展实施方案', 'https://jinan.gov.cn/plan'),
      citation('济南市低空经济高质量发展实施方案政策解读', 'https://jinan.gov.cn/interpretation'),
    ])

    expect(evidence).toHaveLength(2)
  })
})
