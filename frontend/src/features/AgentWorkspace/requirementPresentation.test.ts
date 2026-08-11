import { describe, expect, it } from 'vitest'

import {
  buildRequirementLabels,
  presentRequirementText,
} from './requirementPresentation'

const LOGISTICS_ID = '11111111-aaaa-0000-0000-0000000000aa'
const INSPECTION_ID = '22222222-bbbb-0000-0000-0000000000bb'

describe('requirement presentation', () => {
  it('maps pipeline draft ids to extracted requirement titles', () => {
    const labels = buildRequirementLabels({
      draftIds: [LOGISTICS_ID, INSPECTION_ID],
      requirements: ['起步区物流航线评估', '公安巡检方案评估'],
      sessions: [
        { sessionId: 's-1', status: 'completed', draft: { id: LOGISTICS_ID, title: '起步区物流航线评估', departmentAlias: '交通部门', jurisdictionId: 'jinan', scenarioType: 'logistics', missingInformation: [] } },
        { sessionId: 's-2', status: 'completed', draft: { id: INSPECTION_ID, title: '公安巡检方案评估', departmentAlias: '公安部门', jurisdictionId: 'jinan', scenarioType: 'inspection', missingInformation: [] } },
      ],
    })

    expect(labels).toEqual({
      [LOGISTICS_ID]: '起步区物流航线评估',
      [INSPECTION_ID]: '公安巡检方案评估',
    })
  })

  it('uses the source name mapping before applying the UUID safety guard', () => {
    const text = presentRequirementText(
      `需求 ${LOGISTICS_ID} 与需求 ${INSPECTION_ID} 的时间窗口仍需核验。`,
      { [LOGISTICS_ID]: '起步区物流航线评估', [INSPECTION_ID]: '公安巡检方案评估' },
    )

    expect(text).toBe('起步区物流航线评估与公安巡检方案评估的时间窗口仍需核验。')
    expect(text).not.toMatch(/[0-9a-f]{8}-[0-9a-f-]{27,}/i)
  })
})
